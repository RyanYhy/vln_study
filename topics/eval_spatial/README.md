# Eval Spatial（英文空间对齐）

与 [`spatial_cn`](../spatial_cn/) 同一套空间对齐规则，Prompt 为英文。用于对照语言对决策的影响。

## 运行

```bash
cd .
python topics/eval_spatial/run.py --episode_ids 1 --max_episodes 1 --tag v1
```

结果写入 `topics/eval_spatial/results/<run_id>/`。

## 改 Prompt

只编辑 [`policy.py`](policy.py) 中的 `EvalSpatialPolicy.build_turn()`。
