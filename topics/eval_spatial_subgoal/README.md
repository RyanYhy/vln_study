# Eval Spatial Subgoal（指令转向 = 路口子目标）

从 [`eval_spatial`](../eval_spatial/) 分叉，**不是** `eval_spatial_alias` 的开关。动作名仍是 `TURN_LEFT` 等；只多写清：

- Instruction 里的 turn left/right：到路口/门口后做一次的子目标
- 日常居中：只根据当前画面用 ±15° 电机转向
- 禁止用指令里的转向词当「每步继续转」的理由

`eval_spatial_alias` 保持不动，作为「改输出名挡不住语义串义」的对照。

## 运行

```bash
cd .
python topics/eval_spatial_subgoal/run.py --episode_ids 1,2,3,4,5 --tag subgoal_v1
```

对照：`topics/eval_spatial/results/2026-08-31_1914_ep1-5`。主看 Ep1 `step_000` 及后期 reason 是否还写 *per instruction, turn left now*。
