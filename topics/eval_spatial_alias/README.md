# Eval Spatial Alias（A–D 动作代号对照）

与 [`eval_spatial`](../eval_spatial/) **其余 Prompt 相同**（空间分析、规则、指令原文都不改）。唯一差别：模型必须输出字母 `A/B/C/D`，并在 Prompt 里写清映射。

用来检验：指令里的 “turn left” 会不会被当成要输出的动作名 `TURN_LEFT`。

| 输出字母 | 含义 |
|----------|------|
| `A` | MOVE_FORWARD（前进 0.25m） |
| `B` | TURN_LEFT（左转 15°） |
| `C` | TURN_RIGHT（右转 15°） |
| `D` | STOP |

解析只认 `A/B/C/D`，不把裸词 `LEFT` 当成动作。写入 Prompt 的 action history 也显示字母。

## 对照怎么跑

```bash
cd .
python topics/eval_spatial/run.py --episode_ids 1,2,3,4,5 --tag lexical_a
python topics/eval_spatial_alias/run.py --episode_ids 1,2,3,4,5 --tag lexical_b
```

看两边 `steps/step_000/turn/response.json` 的第一步 actions + reason。
