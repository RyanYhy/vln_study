"""Isolation and real topic-loop checks with no GPU, Habitat or model requests."""
import ast
from collections import Counter
import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

from topics.step_budget_test import experiment as ex
from topics.step_budget_test.run import build_parser

ROOT = Path(__file__).resolve().parents[3]


class PreparationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.source = Path(self.tmp.name) / 'source'
        self.source.mkdir()
        meta = {'topic': 'step_budget_test', 'max_steps': 2, 'repeat': 1,
                'api_model': 'fake', 'api_url': 'fake', 'api_max_actions': 2,
                'api_history_len': 10, 'split': 'val_unseen',
                'policy_sha256': ex.sha256(ex.TOPIC_DIR / 'policy.py'),
                'config_sha256': ex.sha256(ROOT / 'config/vln_r2r.yaml')}
        ex.atomic_json(self.source / 'meta.json', meta)
        self.record = {'scene_id': 'scene', 'episode_id': 7, 'repeat': 1,
                       'instruction': 'instruction 7', 'execution_status': 'completed',
                       'termination_source': 'step_limit', 'api_failures': 0,
                       'total_steps': 3, 'actions': ['MOVE_FORWARD', 'MOVE_FORWARD', 'STOP'],
                       'success': 0, 'spl': 0, 'oracle_success': 0, 'distance_to_goal': 9.5}
        (self.source / 'episodes.jsonl').write_text(json.dumps(self.record) + '\n')
        self.folder = self.source / 'episodes/scene_7'
        ex.atomic_json(self.folder / 'episode_summary.json', {**self.record, 'step_details': [
            {'step': 0, 'from_api_call': True, 'actions_batch': [1]},
            {'step': 1, 'from_api_call': False}]})

    def args(self, *extra):
        return build_parser().parse_args(['--source_run', str(self.source), '--episode_ids', '7',
                                          '--max_steps', '5', *extra])

    def test_source_immutable_and_pending_batch_consumption(self):
        before = {p: p.read_bytes() for p in self.source.rglob('*') if p.is_file()}
        args = self.args()
        result = ex.prepare(args)
        self.assertEqual(result['entries'][7]['prefix_actions'], ['MOVE_FORWARD'] * 2)
        self.assertEqual(result['entries'][7]['pending_batch'], [])
        self.assertEqual(args.api_model, 'fake')
        self.assertFalse(Path(args.output_path).exists())
        self.assertEqual(before, {p: p.read_bytes() for p in self.source.rglob('*') if p.is_file()})

    def test_cut_off_second_action_is_preserved(self):
        details = {**self.record, 'step_details': [{'step': 1, 'from_api_call': True, 'actions_batch': [3]}]}
        ex.atomic_json(self.folder / 'episode_summary.json', details)
        self.assertEqual(ex.prepare(self.args())['entries'][7]['pending_batch'], [3])

    def test_unknown_episode_and_no_selection_fail(self):
        with self.assertRaisesRegex(ValueError, '没有episode'):
            ex.prepare(self.args('--episode_ids', '99'))
        with self.assertRaisesRegex(ValueError, '明确选择'):
            ex.prepare(build_parser().parse_args(['--mode', 'fresh']))

    def test_cap_must_exceed_prefix(self):
        with self.assertRaisesRegex(ValueError, '必须大于'):
            ex.prepare(self.args('--max_steps', '2'))

    def test_rejects_model_early_stop_and_errors(self):
        for changed in [{'termination_source': 'model_stop'}, {'api_failures': 1}]:
            (self.source / 'episodes.jsonl').write_text(json.dumps({**self.record, **changed}) + '\n')
            with self.assertRaises(ValueError):
                ex.prepare(self.args())

    def test_output_must_be_new_and_in_test_topic(self):
        with self.assertRaisesRegex(ValueError, 'step_budget_test/results'):
            ex.prepare(self.args('--output_path', str(self.source)))
        with patch.object(ex, 'TOPIC_DIR', Path(self.tmp.name)):
            output = Path(self.tmp.name) / 'results/existing'
            output.mkdir(parents=True)
            # fresh bypasses source policy hashes; still checks output allocation.
            with self.assertRaisesRegex(ValueError, '已存在'):
                ex.prepare(self.args('--mode', 'fresh', '--output_path', str(output)))

    def test_continue_rejects_changed_policy_or_model(self):
        with self.assertRaisesRegex(ValueError, 'api_model'):
            ex.prepare(self.args('--api_model', 'changed'))
        meta = json.loads((self.source / 'meta.json').read_text())
        meta['policy_sha256'] = 'changed'
        ex.atomic_json(self.source / 'meta.json', meta)
        with self.assertRaisesRegex(ValueError, 'policy_sha256'):
            ex.prepare(self.args())

    def test_fresh_multiple_selection_without_source(self):
        args = build_parser().parse_args(['--mode', 'fresh', '--episode_ids', '7,10', '--max_steps', '150'])
        result = ex.prepare(args)
        self.assertEqual(result['episode_ids'], [7, 10])
        self.assertEqual(result['max_steps'], 150)
        self.assertIsNone(result['source'])


class FakeEnv:
    def __init__(self):
        self.episodes = [SimpleNamespace(episode_id=ep, scene_id='data/scene/scene.glb',
                            instruction=SimpleNamespace(instruction_text=f'instruction {ep}'),
                            start_position=[0., 0., 0.], goals=[SimpleNamespace(position=[10., 0., 0.])],
                            info={'geodesic_distance': 10.}) for ep in [7, 10, 99]]
        self.started, self.closed = [], False
        self.sim = SimpleNamespace(get_agent_state=lambda: SimpleNamespace(position=self.position.copy()))

    def reset(self):
        self.started.append(int(self.current_episode.episode_id))
        self.position = np.array([0., 0., 0.])
        self.episode_over, self.stopped = False, False
        self.oracle, self.minimum = 0, 10.
        return {'rgb': np.zeros((8, 8, 3), dtype=np.uint8)}

    def step(self, action):
        if action == 1:
            self.position[0] += .25
        if action == 0:
            self.stopped = self.episode_over = True
        self.minimum = min(self.minimum, self.get_metrics()['distance_to_goal'])
        return {'rgb': np.zeros((8, 8, 3), dtype=np.uint8)}

    def get_metrics(self):
        distance = abs(10 - self.position[0])
        self.oracle = int(self.oracle or distance < 3)
        success = int(self.stopped and distance < 3)
        return {'distance_to_goal': distance, 'oracle_success': self.oracle,
                'success': success, 'spl': success, 'oracle_navigation_error': self.minimum,
                'collisions': {'is_collision': False}}

    def close(self):
        self.closed = True


class FakePolicy:
    def __init__(self, actions=None, raw=None):
        self.calls, self.actions, self.raw = [], actions or [1, 1], raw

    def predict_turn(self, **kwargs):
        self.calls.append(kwargs)
        names = [next(k for k, v in ex.ACTION_IDS.items() if v == a) for a in self.actions]
        return SimpleNamespace(action_ids=self.actions.copy(), reason='test reason', parse_method='json',
                               raw_response={'actions': self.raw or names})

    def parse_api_response(self, raw):
        return raw['actions'], '', 'json'

    def normalize_action(self, action):
        return action if action in ex.ACTION_IDS else ''


class LoopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Run the actual evaluator class body; only Habitat setup/render imports omitted.
        path = ROOT / 'topics/step_budget_test/evaluator.py'
        tree = ast.parse(path.read_text())
        definition = next(n for n in tree.body if isinstance(n, ast.ClassDef))
        class Base:
            def _episode_dir(self, scene, ep, run):
                p = Path(self.output_path) / 'episodes' / f'{scene}_{ep}'
                return str(p / f'repeat_{run:02d}' if self.repeat > 1 else p)
        scope = {'VLNEvaluator': Base, 'np': np, 'Path': Path, 'json': json, 'math': __import__('math'),
                 'Image': Image, 'ACTION_IDS': ex.ACTION_IDS, 'atomic_json': ex.atomic_json,
                 'public_plan': ex.public_plan, 'sha256': ex.sha256, 'sys': sys,
                 'datetime': __import__('datetime').datetime, 'get_git_commit': lambda: 'test',
                 '__file__': str(path), 'shutil': __import__('shutil')}
        from src.model_turn import save_turn_audit
        scope['save_turn_audit'] = save_turn_audit
        exec(compile(ast.Module(body=[definition], type_ignores=[]), str(path), 'exec'), scope)
        cls.cls = scope['StepBudgetEvaluator']

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        silence = patch('sys.stdout', new=io.StringIO())
        silence.start()
        self.addCleanup(silence.stop)

    def evaluator(self, ids=(7,), prefix=False, pending=None, max_steps=5, policy=None):
        env = FakeEnv()
        evaluator = object.__new__(self.cls)
        args = build_parser().parse_args(['--mode', 'continue' if prefix else 'fresh',
                                          '--episode_ids', ','.join(map(str, ids)), '--max_steps', str(max_steps)])
        args.api_model, args.api_url, args.api_max_actions, args.api_history_len, args.eval_split = 'fake', 'fake', 2, 10, 'val_unseen'
        args.output_path = str(Path(self.tmp.name) / 'output')
        entries = {}
        if prefix:
            for ep in ids:
                record = {'scene_id': 'scene', 'episode_id': ep, 'instruction': f'instruction {ep}',
                          'distance_to_goal': 9.5, 'oracle_success': 0, 'total_steps': 3, 'success': 0}
                entries[ep] = {'record': record, 'details': {**record, 'step_details': []},
                               'prefix_actions': ['MOVE_FORWARD'] * 2, 'pending_batch': pending or [],
                               'folder': str(Path(self.tmp.name) / 'source')}
        experiment = {'episode_ids': list(ids), 'entries': entries, 'source': None,
                      'output_path': args.output_path}
        evaluator.__dict__.update(args=args, output_path=args.output_path, topic_name='step_budget_test',
            topic_dir=str(ROOT / 'topics/step_budget_test'), config_path=str(ROOT / 'config/vln_r2r.yaml'),
            config=None, split='val_unseen', output_tier='minimal', save_steps=False, save_video=False,
            repeat=1, episode_ids=set(ids), api_history_len=10,
            id_to_action_name={v:k for k,v in ex.ACTION_IDS.items()},
            experiment=experiment, api_policy=policy or FakePolicy(), config_env=lambda: env)
        return evaluator, env

    def test_only_selected_episodes_and_variable_cap(self):
        evaluator, env = self.evaluator(ids=(7, 10), max_steps=6)
        summary = evaluator.eval_action()
        self.assertEqual(env.started, [7, 10])
        self.assertTrue(env.closed)
        self.assertEqual(summary['episodes_completed'], 2)
        records = [json.loads(x) for x in (Path(evaluator.output_path) / 'episodes.jsonl').read_text().splitlines()]
        self.assertTrue(all(r['total_steps'] == 7 and r['termination_source'] == 'step_limit' for r in records))

    def test_prefix_uses_no_model_calls_and_then_continues(self):
        evaluator, env = self.evaluator(prefix=True)
        evaluator.eval_action()
        self.assertEqual(evaluator.api_policy.calls[0]['step_id'], 2)
        self.assertEqual(evaluator.api_policy.calls[0]['action_history'], ['MOVE_FORWARD'] * 2)
        result = json.loads((Path(evaluator.output_path) / 'episodes/scene_7/episode_summary.json').read_text())
        self.assertTrue(result['source_prefix_verified'])
        self.assertEqual(result['replayed_steps'], 2)
        self.assertEqual(result['total_steps'], 6)
        self.assertEqual(Counter(t['action_origin'] for t in result['step_details'])['source_replay'], 2)

    def test_pending_source_action_precedes_new_request(self):
        evaluator, env = self.evaluator(prefix=True, pending=[3])
        evaluator.eval_action()
        self.assertEqual(evaluator.api_policy.calls[0]['step_id'], 3)
        self.assertEqual(evaluator.api_policy.calls[0]['action_history'], ['MOVE_FORWARD', 'MOVE_FORWARD', 'TURN_RIGHT'])
        result = json.loads((Path(evaluator.output_path) / 'episodes/scene_7/episode_summary.json').read_text())
        self.assertEqual(result['source_pending_actions_executed'], 1)

    def test_prefix_mismatch_stops_before_model_request(self):
        evaluator, env = self.evaluator(prefix=True)
        evaluator.experiment['entries'][7]['record']['distance_to_goal'] = 100
        with self.assertRaisesRegex(ValueError, '回放不一致'):
            evaluator.eval_action()
        self.assertEqual(evaluator.api_policy.calls, [])
        self.assertTrue(env.closed)
        self.assertTrue((Path(evaluator.output_path) / 'failure.json').exists())

    def test_model_stop_and_invalid_action_have_distinct_sources(self):
        for policy, expected in [(FakePolicy(actions=[0]), 'model_stop'),
                                 (FakePolicy(actions=[0], raw=['TURN_LEFT!']), 'api_error')]:
            with tempfile.TemporaryDirectory() as tmp:
                evaluator, env = self.evaluator(policy=policy)
                evaluator.output_path = evaluator.args.output_path = str(Path(tmp) / 'output')
                evaluator.eval_action()
                result = json.loads((Path(evaluator.output_path) / 'episodes/scene_7/episode_summary.json').read_text())
                self.assertEqual(result['termination_source'], expected)
                self.assertEqual(result['api_failures'], int(expected == 'api_error'))

    def test_existing_output_is_never_overwritten(self):
        evaluator, env = self.evaluator()
        path = Path(evaluator.output_path)
        path.mkdir()
        marker = path / 'meta.json'
        marker.write_text('existing result')
        with self.assertRaises(FileExistsError):
            evaluator.eval_action()
        self.assertEqual(marker.read_text(), 'existing result')
        self.assertEqual(env.started, [])


if __name__ == '__main__':
    unittest.main()
