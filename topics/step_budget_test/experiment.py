"""Read-only source preparation and isolated output allocation (no Habitat/API)."""
from datetime import datetime
import hashlib
import json
import math
import os
from pathlib import Path
import tempfile

TOPIC_DIR = Path(__file__).resolve().parent
ROOT = TOPIC_DIR.parents[1]
ACTION_IDS = {'STOP': 0, 'MOVE_FORWARD': 1, 'TURN_LEFT': 2, 'TURN_RIGHT': 3}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def is_within(path, parent):
    try:
        path.relative_to(parent)
        return True
    except ValueError:
        return False


def atomic_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.budget_', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write('\n')
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def parse_ids(spec, episode_range=None):
    ids = set()
    for part in (spec or '').split(','):
        part = part.strip()
        if not part:
            continue
        bounds = part.split('-')
        if len(bounds) == 1:
            ids.add(int(part))
        elif len(bounds) == 2:
            a, b = map(int, bounds)
            ids.update(range(min(a, b), max(a, b) + 1))
        else:
            raise ValueError(f'无效episode选择：{part}')
    if episode_range:
        a, b = episode_range
        ids.update(range(min(a, b), max(a, b) + 1))
    if not ids or min(ids) < 0:
        raise ValueError('请用 --episode_ids 或 --episode_range 明确选择要测试的episode')
    return sorted(ids)


def source_folder(source, scene_id, episode_id, repeat, source_repeats):
    folder = source / 'episodes' / f'{scene_id}_{episode_id}'
    if source_repeats > 1:
        folder /= f'repeat_{repeat:02d}'
    return folder


def remaining_batch(details, prefix_count, max_actions):
    """Keep a last source model call's second action if the old cap cut it off."""
    calls = [s for s in details.get('step_details', [])
             if s.get('from_api_call') and s['step'] < prefix_count]
    if not calls:
        # Minimal-output runs lack step_details; use saved turn audit if available.
        return []
    last = max(calls, key=lambda s: s['step'])
    pending = list(last.get('actions_batch', []))
    consumed = prefix_count - last['step'] - 1
    pending = pending[consumed:]
    if len(pending) >= max_actions or any(a not in ACTION_IDS.values() for a in pending):
        raise ValueError('源跑次最后一个动作批次损坏')
    return pending


def prepare(args):
    args.episode_ids = ','.join(map(str, parse_ids(args.episode_ids, args.episode_range)))
    args.episode_range = None
    if args.max_steps < 1 or args.repeat < 1 or args.source_repeat < 1:
        raise ValueError('步数和重复次数必须为正整数')
    selected = list(map(int, args.episode_ids.split(',')))
    source = Path(args.source_run).expanduser().resolve() if args.source_run else None
    if args.mode == 'continue' and source is None:
        raise ValueError('固定前缀续跑需要 --source_run；完整重跑可用 --mode fresh')
    source_meta, entries = {}, {}
    snapshot = {'captured_at': datetime.now().astimezone().isoformat(), 'episodes': []}
    if source:
        source_meta = json.loads((source / 'meta.json').read_text())
        data_path = source / 'episodes.jsonl'
        snapshot.update(source_run=str(source), source_meta=source_meta,
                        source_episodes_sha256=sha256(data_path))
        records = {}
        for line in data_path.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                key = (int(r['episode_id']), int(r.get('repeat', 1)))
                if key in records and records[key]['scene_id'] != r['scene_id']:
                    raise ValueError(f'源跑次episode {key[0]}存在多个场景，无法唯一选择')
                records[key] = r
        for ep in selected:
            record = records.get((ep, args.source_repeat))
            if record is None:
                raise ValueError(f'源跑次没有episode {ep}的repeat {args.source_repeat}')
            folder = source_folder(source, record['scene_id'], ep, args.source_repeat,
                                   source_meta.get('repeat', 1))
            details_path = folder / 'episode_summary.json'
            details = json.loads(details_path.read_text()) if details_path.exists() else record
            entry = {'record': record, 'details': details, 'folder': str(folder)}
            if args.mode == 'continue':
                if record.get('api_failures') or record.get('execution_status', 'completed') != 'completed':
                    raise ValueError(f'源episode {ep}有API错误或未完成，不能作为固定动作前缀')
                actions = record.get('actions', [])
                if not actions or actions[-1] != 'STOP' or 'STOP' in actions[:-1]:
                    raise ValueError(f'源episode {ep}没有可验证的末尾STOP')
                if record.get('total_steps') != len(actions):
                    raise ValueError(f'源episode {ep}的步数与动作数量不一致')
                if any(a not in ACTION_IDS for a in actions):
                    raise ValueError(f'源episode {ep}包含无效动作')
                if not all(math.isfinite(float(record[k])) for k in ('distance_to_goal', 'oracle_success')):
                    raise ValueError(f'源episode {ep}的距离或Oracle指标无效')
                old_limit = source_meta.get('max_steps', source_meta.get('max_navigation_steps'))
                if old_limit is None:
                    if source_meta.get('topic') not in ('new_baseline', 'eval_spatial'):
                        raise ValueError('源meta没有步数上限，且不是已知50步的baseline跑次')
                    old_limit = 50
                count = len(actions) - 1
                termination = record.get('termination_source')
                if termination not in (None, 'step_limit') or count != old_limit:
                    raise ValueError(f'源episode {ep}并非步数上限停止；请使用 --mode fresh')
                if args.max_steps <= count:
                    raise ValueError(f'--max_steps 必须大于episode {ep}的原前缀长度{count}')
                entry['prefix_actions'] = actions[:-1]
                entry['pending_batch'] = remaining_batch(details, count, source_meta.get('api_max_actions', 2))
                # If no step details exist, recover a cut-off batch from turn audit.
                if 'step_details' not in details:
                    turns = sorted(folder.glob('steps/*/turn/response.json'))
                    if turns:
                        turn = json.loads(turns[-1].read_text())
                        consumed = count - turn['step']
                        entry['pending_batch'] = turn['action_ids'][consumed:]
                    elif source_meta.get('api_max_actions', 2) > 1:
                        raise ValueError(f'源episode {ep}缺少动作批次审计，无法准确续跑；请用 --mode fresh')
                if any(a not in ACTION_IDS.values() for a in entry['pending_batch']):
                    raise ValueError(f'源episode {ep}的待执行动作批次无效')
                entry['source_turn_count'] = len(list(folder.glob('steps/*/turn/response.json')))
            entries[ep] = entry
            snapshot['episodes'].append(entry)
        if sha256(data_path) != snapshot['source_episodes_sha256']:
            raise ValueError('读取期间源跑次发生变化，请等原评测结束后再测试')
    inherited = {'api_model': 'qwen3-vl-plus',
                 'api_url': 'https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions',
                 'api_max_actions': 2, 'api_history_len': 10, 'eval_split': 'val_unseen'}
    for key, default in inherited.items():
        meta_key = 'split' if key == 'eval_split' else key
        if getattr(args, key) is None:
            env_default = os.environ.get('API_MODEL' if key == 'api_model' else 'API_URL') if key in ('api_model', 'api_url') else None
            setattr(args, key, source_meta.get(meta_key, env_default or default))
        if args.mode == 'continue' and meta_key in source_meta and getattr(args, key) != source_meta[meta_key]:
            raise ValueError(f'固定前缀测试要求保持 {key} 与源跑次一致')
    if args.api_max_actions < 1 or args.api_history_len < 1 or args.api_retry < 0 or args.api_timeout < 1:
        raise ValueError('API动作数、历史长度、超时必须为正，重试次数不能为负')
    if args.mode == 'continue':
        for name, path in [('policy_sha256', TOPIC_DIR / 'policy.py'),
                           ('config_sha256', Path(args.habitat_config_path))]:
            if name not in source_meta or sha256(path) != source_meta[name]:
                raise ValueError(f'固定前缀测试无法确认{name}一致；请使用匹配配置或 --mode fresh')
    output = Path(args.output_path).expanduser().resolve() if args.output_path else None
    if output is None:
        suffix = args.tag or f'ep{args.episode_ids.replace(",", "-")}_{args.mode}_max{args.max_steps}'
        if '/' in suffix or '\\' in suffix or suffix in ('.', '..'):
            raise ValueError('--tag 不能包含路径分隔符')
        base = TOPIC_DIR / 'results' / (datetime.now().strftime('%Y-%m-%d_%H%M%S') + '_' + suffix)
        output = base
        n = 2
        while output.exists():
            output = base.with_name(f'{base.name}_{n}')
            n += 1
    if not is_within(output, (TOPIC_DIR / 'results').resolve()):
        raise ValueError('--output_path 必须位于 topics/step_budget_test/results/ 内')
    if source and (is_within(output, source) or is_within(source, output)):
        raise ValueError('输出目录不能覆盖或包含源跑次')
    if output.exists():
        raise ValueError('输出目录已存在；每次测试必须使用新目录')
    args.output_path = str(output)
    # Attributes used by shared setup helpers; the actual loop is topic-local.
    args.max_episodes = len(selected)
    args.chinese_font = False
    return {'episode_ids': selected, 'source': snapshot if source else None,
            'entries': entries, 'output_path': str(output), 'mode': args.mode,
            'max_steps': args.max_steps}


def public_plan(args, experiment):
    return {'topic': 'step_budget_test', 'mode': args.mode,
            'episode_ids': experiment['episode_ids'], 'max_steps': args.max_steps,
            'max_steps_includes_replayed_prefix': True, 'repeat': args.repeat,
            'source_run': args.source_run or None,
            'prefix_steps': {str(ep): len(e.get('prefix_actions', [])) for ep, e in experiment['entries'].items()},
            'pending_source_actions': {str(ep): e.get('pending_batch', []) for ep, e in experiment['entries'].items()},
            'api_model': args.api_model, 'api_url': args.api_url,
            'api_max_actions': args.api_max_actions, 'api_history_len': args.api_history_len,
            'split': args.eval_split, 'output_path': args.output_path}
