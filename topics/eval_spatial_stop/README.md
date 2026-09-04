# Eval Spatial Stop（抵达 / STOP）

从 [`eval_spatial`](../eval_spatial/) 分叉，居中规则不动，只补何时 `STOP`：

- 近景才允许停（前景、画面下半、再走一两步会碰到）
- 目标和你之间还有可走地面 → 继续前进（拱门填满画面中部也不算到）
- 目标已在侧面/身后 → 立刻停，不要沿走廊冲出去

reason 必须带 `still approaching` / `in the near field, STOP` / `already beside or past, STOP`。

对照：`topics/eval_spatial/results/2026-08-31_1914_ep1-5`（Ep2 早停、Ep1 不停）以及拱门 Ep10–12。不要用 subgoal 的 ep1–5。

## 运行

```bash
cd .
python topics/eval_spatial_stop/run.py --episode_range 1 5 --tag stop_v1
python topics/eval_spatial_stop/run.py --episode_range 10 12 --tag stop_arch
```
