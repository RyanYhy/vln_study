# v2_delegation：episode 1 重跑，转向只报角度

跑次：`topics/v2_delegation/results/2026-11-05_2102_ep1_heading`。模型 qwen3-vl-plus。场景 `zsNo4HB9uLZ`，episode 1。相对 `2026-11-05_1800_ep1`，Planner 不再收到 `TURN_LEFT` / `TURN_RIGHT` 动作名单，只收到 15° 次数和净转角。前视、轨迹长度、净位移、交回原因不变。

| 指标 | 这一条 |
|---|---|
| SR | 0 |
| SPL | 0 |
| NE | 6.14 m |
| Oracle Success | 0 |
| 步数 | 51 |
| 终止 | 50 步后系统 STOP |

上一次同条试跑是 Planner 在第 46 步 STOP，NE 1.34 m。两次都不是 50 条对照。

## 第一次交回

低层动作仍是前进、前进、左转、前进、前进、前进。交给 Planner 的文字是：1 次向左 15°，净转角 15° left，并写明次数不能单独证明指令里的转向已完成。Planner 的回复把这次左转写成可能只是小幅修正，认为还没有出卧室，也还没看到灰色沙发。这和上一次把同一次左转写成“已经 turn left”不同。

后面几次里，Planner 在净转角到 120°、画面里看到沙发后，才把指令改成 “Walk straight passing the gray couch and stop near the rug.” 预算用完时还没 STOP，终点 6.14 m。
