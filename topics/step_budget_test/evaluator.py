"""Topic-local loop: variable budget, fixed-prefix extension and step diagnostics."""
from datetime import datetime
import json
import math
from pathlib import Path
import shutil
import sys

import habitat
import numpy as np
from PIL import Image
from habitat.utils.visualizations.utils import images_to_video

from src.evaluator import VLNEvaluator, get_git_commit
from src.model_turn import save_turn_audit
from topics.step_budget_test.experiment import ACTION_IDS, atomic_json, public_plan, sha256


class StepBudgetEvaluator(VLNEvaluator):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        # Only this evaluator instance changes the environment cap.
        with habitat.config.read_write(self.config):
            self.config.habitat.environment.max_episode_steps = max(
                self.config.habitat.environment.max_episode_steps, self.args.max_steps + 1)

    def _write_meta(self):
        command, hide_next = [], False
        for arg in sys.argv:
            if hide_next:
                command.append('<redacted>')
                hide_next = False
            elif arg == '--api_key':
                command.append(arg)
                hide_next = True
            else:
                command.append('--api_key=<redacted>' if arg.startswith('--api_key=') else arg)
        meta = public_plan(self.args, self.experiment)
        meta.update(timestamp=datetime.now().astimezone().isoformat(), git_commit=get_git_commit(),
                    command=command, run_id=Path(self.output_path).name,
                    policy_sha256=sha256(Path(self.topic_dir) / 'policy.py'),
                    evaluator_sha256=sha256(Path(__file__)),
                    config_sha256=sha256(self.config_path), output_tier=self.output_tier,
                    save_video=self.save_video)
        if self.experiment['source']:
            meta['source_episodes_sha256'] = self.experiment['source']['source_episodes_sha256']
        atomic_json(Path(self.output_path) / 'meta.json', meta)

    def _state(self, env):
        metric = env.get_metrics()
        return {'position': env.sim.get_agent_state().position.tolist(),
                'distance_to_goal': float(metric['distance_to_goal']),
                'oracle_success': float(metric.get('oracle_success', 0))}

    def _turn_failed(self, turn):
        if turn.parse_method == 'api_error':
            return True
        actions, _, _ = self.api_policy.parse_api_response(turn.raw_response)
        return not any(self.api_policy.normalize_action(a) for a in actions)

    def _check_source_episode(self, entry, ep):
        if entry is None or self.args.mode != 'continue':
            return
        source = entry['details']
        scene = ep.scene_id.split('/')[-2]
        if source['scene_id'] != scene or source['instruction'] != ep.instruction.instruction_text:
            raise ValueError(f'episode {ep.episode_id}的场景或指令与源跑次不同')
        for key, actual in [('start_position', ep.start_position), ('goal_position', ep.goals[0].position)]:
            if key in source and not np.allclose(source[key], actual, atol=1e-4, rtol=0):
                raise ValueError(f'episode {ep.episode_id}的{key}与源跑次不同')

    def _check_prefix(self, env, entry):
        state = self._state(env)
        source = entry['record']
        error = state['distance_to_goal'] - source['distance_to_goal']
        if not math.isfinite(error) or abs(error) > 1e-3 or state['oracle_success'] != source['oracle_success']:
            raise ValueError(f'源动作前缀回放不一致（距离误差{error}），已停止测试，不继续调用模型')
        return {'verified': True, 'distance_error_m': error,
                'distance_to_goal': state['distance_to_goal'],
                'oracle_success': state['oracle_success'],
                'min_distance_to_goal': float(env.get_metrics().get('oracle_navigation_error', state['distance_to_goal']))}

    def _checkpoint(self, records):
        output = Path(self.output_path)
        path = output / 'episodes.jsonl'
        # The directory is reserved exclusively for this invocation.
        temporary = path.with_name('.episodes.jsonl.tmp')
        temporary.write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in records.values()))
        temporary.replace(path)
        finished = [r for r in records.values() if r['execution_status'] != 'running']
        valid = [r for r in finished if r['execution_status'] == 'completed']
        n, expected = len(valid), len(self.episode_ids) * self.repeat
        summary = {'topic': self.topic_name, 'split': self.split, 'mode': self.args.mode,
                   'max_steps': self.args.max_steps, 'episodes_expected': expected,
                   'episodes_completed': n, 'episodes_finished': len(finished),
                   'episodes_pending': expected - n,
                   'episodes_with_errors': sum(r['execution_status'] == 'api_error' for r in finished),
                   'model_stop_count': sum(r['termination_source'] == 'model_stop' for r in valid),
                   'model_stop_success_count': sum(r['termination_source'] == 'model_stop' and r['success'] == 1 for r in valid),
                   'step_limit_stop_count': sum(r['termination_source'] == 'step_limit' for r in valid)}
        for name, key in [('success_rate', 'success'), ('avg_spl', 'spl'),
                          ('avg_oracle_success', 'oracle_success'), ('avg_distance_to_goal', 'distance_to_goal')]:
            summary[name] = sum(r[key] for r in valid) / n if n else 0
        atomic_json(output / 'summary.json', summary)
        comparisons = []
        for r in finished:
            entry = self.experiment['entries'].get(int(r['episode_id']))
            if entry:
                comparisons.append({'episode_id': r['episode_id'], 'repeat': r['repeat'],
                    'mode': self.args.mode, 'source_steps': entry['record']['total_steps'],
                    'source_success': entry['record']['success'],
                    'source_final_distance_m': entry['record']['distance_to_goal'],
                    'test_steps': r['total_steps'], 'test_success': r['success'],
                    'test_final_distance_m': r['distance_to_goal'],
                    'test_min_distance_m': r['min_distance_to_goal'],
                    'termination_source': r['termination_source'],
                    'source_prefix_verified': r.get('source_prefix_verified'),
                    'model_calls': r['model_calls'], 'api_failures': r['api_failures']})
        atomic_json(output / 'comparison.json', comparisons)
        return summary

    def _run_episode(self, env, ep, run, entry):
        scene_id = ep.scene_id.split('/')[-2]
        ep_id = int(ep.episode_id)
        self._check_source_episode(entry, ep)
        folder = Path(self._episode_dir(scene_id, ep_id, run))
        folder.mkdir(parents=True, exist_ok=False)
        env.current_episode = ep
        observations = env.reset()
        if self.save_steps:
            Image.fromarray(observations['rgb']).save(folder / 'init_rgb.jpg')
        prefix = entry.get('prefix_actions', []) if entry and self.args.mode == 'continue' else []
        source_steps = {s['step']: s for s in entry['details'].get('step_details', [])} if prefix else {}
        pending = list(entry.get('pending_batch', [])) if prefix else []
        history, details, frames, queue = [], [], [], []
        step, failures, calls = 0, 0, 0
        reason, queue_origin, stop_source = '', 'model', 'environment_limit'
        minimum = self._state(env)['distance_to_goal']
        first_reach, prefix_check = None, None
        if minimum < 3:
            first_reach = -1  # Already in range at the initial state.
        while not env.episode_over:
            before = self._state(env)
            info = env.get_metrics()
            turn, new_call, turn_error = None, False, False
            step_folder = folder / 'steps' / f'step_{step:03d}'
            if self.save_steps:
                step_folder.mkdir(parents=True, exist_ok=True)
            if step >= self.args.max_steps:
                action, origin, reason = 0, 'system_stop', 'max steps reached'
                stop_source = 'step_limit'
            elif step < len(prefix):
                action, origin = ACTION_IDS[prefix[step]], 'source_replay'
                old_step = source_steps.get(step, {})
                if old_step.get('reason'):
                    reason = old_step['reason']
                if self.save_steps:
                    source_turn = Path(entry['folder']) / 'steps' / f'step_{step:03d}' / 'turn'
                    if source_turn.exists():
                        shutil.copytree(source_turn, step_folder / 'source_turn')
            else:
                if step == len(prefix) and prefix:
                    prefix_check = self._check_prefix(env, entry)
                    queue, queue_origin = pending, 'source_pending_batch'
                if not queue:
                    new_call, queue_origin = True, 'model'
                    calls += 1
                    try:
                        turn = self.api_policy.predict_turn(
                            instruction=ep.instruction.instruction_text, rgb=observations['rgb'],
                            action_history=history[-self.api_history_len:], step_id=step)
                        turn_error = self._turn_failed(turn)
                        queue = list(turn.action_ids or [0])
                        reason = turn.reason or ''
                        if turn_error:
                            failures += 1
                            queue, queue_origin = [0], 'api_error'
                    except Exception as error:
                        failures += 1
                        queue, queue_origin = [0], 'api_error'
                        reason = f'{type(error).__name__}: {error}'
                    if self.save_steps and turn is not None:
                        save_turn_audit(str(step_folder / 'turn'), turn, self.id_to_action_name)
                action, origin = int(queue.pop(0)), queue_origin
                if action == 0:
                    stop_source = 'api_error' if origin == 'api_error' else 'model_stop'
            action_name = self.id_to_action_name[action]
            history.append(action_name)
            if self.save_steps:
                frame = self._build_frame(observations['rgb'], info, action_name, reason,
                                          ep_id, ep.instruction.instruction_text)
                Image.fromarray(frame).save(step_folder / 'frame.jpg')
                if self.save_video:
                    frames.append(frame)
            record = {'step': step, 'action': action_name, 'action_origin': origin,
                      'from_api_call': new_call, 'reason': reason, 'before': before}
            if new_call:
                record['actions_batch'] = list(queue)
            if origin == 'source_replay':
                record['source_from_api_call'] = source_steps.get(step, {}).get('from_api_call', False)
                record['source_step'] = step
            observations = env.step(action)
            after = self._state(env)
            displacement = float(np.linalg.norm(np.asarray(after['position']) - np.asarray(before['position'])))
            record.update(after=after, displacement_m=displacement,
                          collision=bool(env.get_metrics().get('collisions', {}).get('is_collision', False)))
            details.append(record)
            minimum = min(minimum, after['distance_to_goal'])
            if first_reach is None and after['distance_to_goal'] < 3:
                first_reach = step
            print(f'[ep {ep_id} step {step}] {origin}: {action_name}; distance={after["distance_to_goal"]:.3f}m', flush=True)
            step += 1
        if prefix and prefix_check is None:
            raise ValueError('源前缀尚未完成，环境已提前结束；没有进行模型续跑')
        metric = env.get_metrics()
        result = {'scene_id': scene_id, 'episode_id': ep_id, 'repeat': run,
                  'instruction': ep.instruction.instruction_text,
                  'success': float(metric.get('success', 0)), 'spl': float(metric.get('spl', 0)),
                  'oracle_success': float(metric.get('oracle_success', 0)),
                  'distance_to_goal': float(metric['distance_to_goal']),
                  'min_distance_to_goal': minimum, 'first_reach_after_step': first_reach,
                  'total_steps': step, 'max_steps': self.args.max_steps, 'actions': history,
                  'api_failures': failures, 'model_calls': calls, 'replayed_steps': len(prefix),
                  'source_pending_actions_executed': sum(s['action_origin'] == 'source_pending_batch' for s in details),
                  'termination_source': stop_source,
                  'execution_status': 'api_error' if failures else 'completed',
                  'source_prefix_verified': prefix_check['verified'] if prefix_check else None,
                  'prefix_metrics': prefix_check}
        atomic_json(folder / 'episode_summary.json', {
            **result, 'start_position': ep.start_position, 'goal_position': ep.goals[0].position,
            'geodesic_distance': ep.info.get('geodesic_distance'), 'step_details': details})
        if frames:
            try:
                images_to_video(frames, str(folder), 'navigation', fps=6, quality=9)
            except Exception as error:
                print(f'[video] 保存失败，逐步图像和指标已保留：{error}', flush=True)
        return result

    def eval_action(self, idx=0):
        source = self.experiment['source']
        if source and sha256(Path(source['source_run']) / 'episodes.jsonl') != source['source_episodes_sha256']:
            raise ValueError('源跑次在准备后发生变化；请重新检查后再运行')
        # Reserve before writing; an existing run is never reused or overwritten.
        Path(self.output_path).mkdir(parents=True, exist_ok=False)
        self._write_meta()
        if self.experiment['source']:
            atomic_json(Path(self.output_path) / 'source_snapshot.json', self.experiment['source'])
        records, env = {}, None
        self._checkpoint(records)
        try:
            env = self.config_env()
            selected = [ep for ep in env.episodes if int(ep.episode_id) in self.episode_ids]
            found = {int(ep.episode_id) for ep in selected}
            if found != self.episode_ids or len(selected) != len(found):
                raise ValueError(f'数据集中未找到唯一匹配的episode：期望{sorted(self.episode_ids)}，找到{sorted(found)}')
            for ep in sorted(selected, key=lambda ep: (ep.scene_id, int(ep.episode_id))):
                for run in range(1, self.repeat + 1):
                    ep_id = int(ep.episode_id)
                    key = (ep_id, run)
                    records[key] = {'scene_id': ep.scene_id.split('/')[-2], 'episode_id': ep_id,
                                    'repeat': run, 'execution_status': 'running'}
                    self._checkpoint(records)
                    records[key] = self._run_episode(env, ep, run, self.experiment['entries'].get(ep_id))
                    self._checkpoint(records)
            return self._checkpoint(records)
        except BaseException as error:
            atomic_json(Path(self.output_path) / 'failure.json', {
                'type': type(error).__name__, 'message': str(error),
                'timestamp': datetime.now().astimezone().isoformat()})
            raise
        finally:
            if env is not None:
                env.close()
            self._checkpoint(records)
