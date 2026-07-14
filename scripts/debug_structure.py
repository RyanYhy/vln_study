"""
调试：查看 val_unseen.json.gz 的真实结构
"""
import gzip
import json

data_path = "data/datasets/r2r/val_unseen/val_unseen.json.gz"

with gzip.open(data_path, "rt", encoding="utf-8") as f:
    data = json.load(f)

print(f"顶层类型: {type(data).__name__}")
if isinstance(data, dict):
    print(f"顶层键: {list(data.keys())}")
    for k, v in data.items():
        if isinstance(v, list):
            print(f"  {k}: list, 长度 {len(v)}")
        elif isinstance(v, dict):
            print(f"  {k}: dict")
        else:
            print(f"  {k}: {repr(v)[:100]}")
elif isinstance(data, list):
    print(f"顶层是 list, 长度 {len(data)}")

# 看第一个 episode 的所有键
print("\n--- 第一个 episode 的键 ---")
if isinstance(data, dict) and "episodes" in data:
    ep0 = data["episodes"][0]
elif isinstance(data, list):
    ep0 = data[0]
print(f"episode 类型: {type(ep0).__name__}")
if isinstance(ep0, dict):
    for k, v in ep0.items():
        if isinstance(v, (str, int, float, bool)):
            print(f"  {k}: {v}")
        elif isinstance(v, list):
            print(f"  {k}: list, 长度 {len(v)}, 前几个: {v[:3]}")
        elif isinstance(v, dict):
            print(f"  {k}: dict, 键 {list(v.keys())}")
        else:
            print(f"  {k}: {type(v).__name__}")
