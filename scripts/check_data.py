"""
查看 R2R 数据集中每个 episode 对应的指令
Usage: 把下面的 split 改成你要看的，然后 python scripts/check_data.py
"""
import gzip
import json
import argparse

parser = argparse.ArgumentParser()
parser.add_argument("--split", type=str, default="val_unseen")
parser.add_argument("--scene", type=str, default="", help="按场景筛选，如 zsNo4HB9uLZ")
args = parser.parse_args()

data_path = f"data/datasets/r2r/{args.split}/{args.split}.json.gz"

with gzip.open(data_path, "rt", encoding="utf-8") as f:
    data = json.load(f)

episodes = data["episodes"]

print(f"Split: {args.split}")
print(f"Episodes 总数: {len(episodes)}")
print(f"Instruction vocab 大小: {len(data['instruction_vocab'])}")
print()

# 统计每个场景的 episode 数量
from collections import Counter
scene_counts = Counter(ep["scene_id"].split("/")[1] for ep in episodes)
print("场景分布:")
for scene_id, count in scene_counts.most_common():
    print(f"  {scene_id}: {count} 个 episode")
print()

# 打印 episode 详情
for i, ep in enumerate(episodes):
    scene_name = ep["scene_id"].split("/")[1]

    # 按场景筛选
    if args.scene and args.scene != scene_name:
        continue

    print(f"--- Episode {i+1} ---")
    print(f"  episode_id:    {ep['episode_id']}")
    print(f"  trajectory_id: {ep.get('trajectory_id', 'N/A')}")
    print(f"  scene:         {scene_name}")
    print(f"  start:         {ep['start_position']}")
    print(f"  goal:          {ep['goals'][0]['position']}")
    print(f"  geo_distance:  {ep.get('info', {}).get('geodesic_distance', 'N/A')}m")
    print(f"  指令:         {ep['instruction']['instruction_text']}")
    print()

    # 只想看前 N 个可放开这行
    # if i >= 4:
    #     break
