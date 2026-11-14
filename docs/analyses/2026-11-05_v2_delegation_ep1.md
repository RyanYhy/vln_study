# v2_delegation：episode 1 单条试跑

跑次：`topics/v2_delegation/results/2026-11-05_1800_ep1`。模型 qwen3-vl-plus。场景 `zsNo4HB9uLZ`，episode 1。指令：Exit the bedroom and turn left. Walk straight passing the gray couch and stop near the rug.

这是合同冻住后的第一次自动跑，只为看循环和 HTML 是否成立。它不是和 `new_baseline` 50 条 SR 12% 的对照。

| 指标 | 这一条 |
|---|---|
| SR | 1 |
| SPL | 1 |
| NE | 1.34 m |
| Oracle Success | 1 |
| 步数 | 47（46 个动作后 Planner STOP） |
| 终止 | `planner_stop` |

`new_baseline` 的同一条在 `2026-10-13_1720_first_instruction_50` 里到过约 2.87 m，最后 3.37 m，50 步由系统 STOP，没有成功。两条轨迹不同，不能从这一条推出 SR 会上升。

## 交回

Planner 被调用 5 次，对话一直累积。

| 步 | 原因 | 决定 | 写下一段的指令 |
|---|---|---|---|
| 6 | 连续 3 次前进位移小于 2 厘米（这段净位移 0.27 m） | continue | Walk straight passing the gray couch and stop near the rug. |
| 16 | 本段 10 步 | continue | 同一句 |
| 26 | 本段 10 步 | continue | 同一句 |
| 36 | 本段 10 步 | continue | Stop near the rug. |
| 46 | 本段 10 步 | stop | 无 |

走路模型没有发出 STOP。左右来回转没有触发。第一次交回是无效前进，后面四次都是 10 步上限。Planner 在第 36 步把指令收成“停在地毯附近”，再走 10 步后自己 STOP。停的时候 NE 1.34 m。

## 下一步

同一 50 条的对照还没跑。这一次的提示没有根据这次回复再改。若要改 Planner 提示，换一个新跑次名。
