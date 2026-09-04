# Baseline

单帧 RGB + 动作历史的零样本 VLM 导航基线。

## 运行

```bash
cd .
python topics/baseline/run.py --episode_ids 1 --max_episodes 1
```

结果写入 `topics/baseline/results/<run_id>/`，每次运行使用时间戳目录，不会覆盖历史跑次。

## 改 Prompt

只编辑 [`policy.py`](policy.py) 中的 `BaselinePolicy.build_turn()`。
