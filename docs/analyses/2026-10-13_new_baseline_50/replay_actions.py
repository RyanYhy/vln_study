"""Replay saved actions without model calls or rendering; verify against original metrics."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'src'))
os.environ.setdefault('MAGNUM_LOG', 'quiet')
os.environ.setdefault('HABITAT_SIM_LOG', 'quiet')

import habitat
import habitat_sim
import numpy as np
from habitat import Env
from habitat.config.default_structured_configs import CollisionsMeasurementConfig
from habitat_baselines.config.default import get_config
from habitat_extensions import measures  # Register original oracle metrics.


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--episodes', default='')
    parser.add_argument('--render', action='store_true')
    parser.add_argument('--scene', default='')
    args = parser.parse_args()
    folder = Path(__file__).resolve().parent
    snapshot = json.loads((folder / 'source_snapshot.json').read_text())
    expected_config_hash = snapshot['meta']['config_sha256']
    assert hashlib.sha256((ROOT / 'config/vln_r2r.yaml').read_bytes()).hexdigest() == expected_config_hash
    selected = {int(x) for x in args.episodes.split(',') if x}
    entries = [e for e in snapshot['episodes'] if not selected or e['record']['episode_id'] in selected]
    if not args.scene:
        result = {'source_sha256': snapshot['source_sha256'], 'rendering': args.render,
                  'model_api_calls': 0, 'episodes': []}
        for scene in sorted({e['record']['scene_id'] for e in entries}):
            command = [sys.executable, str(Path(__file__).resolve()), '--scene', scene]
            if args.episodes:
                command += ['--episodes', args.episodes]
            if args.render:
                command += ['--render']
            subprocess.run(command, check=True, cwd=ROOT)
            scene_output = folder / f'replay_{scene}.json'
            result['episodes'].extend(json.loads(scene_output.read_text())['episodes'])
            scene_output.unlink()
        result['episodes'].sort(key=lambda e: e['episode_id'])
        output = folder / ('replay_probe.json' if selected else 'replay.json')
        output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
        print(f'Saved {len(result["episodes"])} verified trajectories: {output}', flush=True)
        return
    entries = [e for e in entries if e['record']['scene_id'] == args.scene]
    config = get_config(str(ROOT / 'config/vln_r2r.yaml'))
    with habitat.config.read_write(config):
        config.habitat.dataset.split = snapshot['meta']['split']
        # Motion and navmesh settings remain identical. No images or GL context needed.
        if not args.render:
            config.habitat.simulator.agents.main_agent.sim_sensors = {}
            config.habitat.simulator.habitat_sim_v0.enable_physics = True
        config.habitat.task.measurements.update({'collisions': CollisionsMeasurementConfig()})
    result = {'source_sha256': snapshot['source_sha256'], 'rendering': args.render,
              'model_api_calls': 0, 'episodes': []}
    ids = {'STOP': 0, 'MOVE_FORWARD': 1, 'TURN_LEFT': 2, 'TURN_RIGHT': 3}
    dataset = habitat.make_dataset(config.habitat.dataset.type, config=config.habitat.dataset)
    scene_ids = {e['record']['episode_id'] for e in entries}
    dataset.episodes = [e for e in dataset.episodes if int(e.episode_id) in scene_ids]
    # One process per scene avoids a Habitat-Sim 0.2.4 sensorless scene-close crash.
    env = Env(config=config, dataset=dataset)
    episodes = {int(e.episode_id): e for e in env.episodes}
    for entry in entries:
        record = entry['record']
        ep_id = record['episode_id']
        if selected and ep_id not in selected:
            continue
        env.current_episode = episodes[ep_id]
        # Sensorless Habitat-Sim skips automatic navmesh construction. Build
        # the same navigation mesh before measurement reset on scene changes.
        env.reconfigure(config.habitat)
        if not env.sim.pathfinder.is_loaded:
            nav = habitat_sim.NavMeshSettings()
            nav.set_defaults()
            agent = config.habitat.simulator.agents.main_agent
            nav.agent_radius = agent.radius
            nav.agent_height = agent.height
            assert env.sim.recompute_navmesh(env.sim.pathfinder, nav)
        env.reset()
        trajectory = []
        def state():
            metric = env.get_metrics()
            return {'position': env.sim.get_agent_state().position.tolist(),
                    'distance_to_goal': float(metric['distance_to_goal']),
                    'oracle_success': float(metric['oracle_success'])}
        initial = state()
        for index, action in enumerate(record['actions']):
            before = state()
            assert not env.episode_over, (ep_id, index)
            env.step(ids[action])
            after = state()
            displacement = float(np.linalg.norm(np.asarray(after['position']) - before['position']))
            trajectory.append({'step': index, 'action': action, 'before': before,
                               'after': after, 'displacement_m': displacement,
                               'collision': bool(env.get_metrics()['collisions']['is_collision'])})
        final = env.get_metrics()
        errors = {key: float(final[key]) - float(record[key])
                  for key in ['success', 'spl', 'oracle_success', 'distance_to_goal']}
        verified = all(abs(error) < 1e-3 for error in errors.values())
        result['episodes'].append({'episode_id': ep_id, 'initial': initial,
                                   'trajectory': trajectory, 'verified': verified,
                                   'metric_errors': errors,
                                   'final_metrics': {key: float(final[key]) for key in errors}})
        print(f"EP {ep_id}: verified={verified} metric_errors={errors}", flush=True)
        assert verified, f'Original/replayed metrics mismatch: {ep_id}: {errors}'
    output = folder / f'replay_{args.scene}.json'
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print(f'Saved {len(result["episodes"])} verified trajectories: {output}', flush=True)
    sys.stdout.flush()
    os._exit(0)


if __name__ == '__main__':
    main()
