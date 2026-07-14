"""
完整显示 val_unseen.json.gz 的第一个 episode 原始信息
"""
import gzip
import json
import pprint

data_path = "data/datasets/r2r/val_unseen/val_unseen.json.gz"

with gzip.open(data_path, "rt", encoding="utf-8") as f:
    data = json.load(f)

print(f"顶层键: {list(data.keys())}")
print(f"episodes 总数: {len(data['episodes'])}")
print()

pprint.pprint(data["episodes"][0], indent=2, width=120)
