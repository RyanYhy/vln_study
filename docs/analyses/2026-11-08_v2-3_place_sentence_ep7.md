# v2-3_place_sentence：episode 7

跑次：`topics/v2-3_place_sentence/results/2026-11-08_1744_ep7`。模型 qwen3-vl-plus。评测循环 70 步。报告 `vln/reports/runs/v2-3_place_sentence/2026-11-08_1744_ep7/2757cb8cef8f97d5/index.html`。

场景 `x8F5xyUWy9e`。指令分成三段：过泳池；走在吧台和椅子之间；在吧台转角停下并在那里等。测地线 10.45 m。

| episode | SR | SPL | Oracle Success | NE | 步数 | 终止 |
|---|---:|---:|---:|---:|---:|---|
| 7 这一版 | 0 | 0 | 0 | 8.02 m | 71 | max_steps |
| 7 `v2-2_four_view` | 0 | 0 | 0 | 3.80 m | 31 | planner_stop |
| 7 `new_baseline` | 1 | 1 | 1 | 0.89 m | 51 | 系统 STOP |

阶段指针没有提前跳到停止句。低层全程用的都是 “Go straight past the pool.”。`clause_done` 没有把阶段加一，也没有改写成后面的原文。

前 19 步从 10.45 m 走到 8.02 m。从 step 19 起，前进的位移小于 2 厘米，距离停在 8.02 m，直到第 70 步系统 STOP。21 次 Planner 调用里，19 次交回原因是连续 3 次这种前进。模型每次仍选 `forward`，理由都是泳池还在右侧、这一阶段还没走完。没有 `look_around`，没有转向。

这一版挡住了 v2-2 把停止句提前交给低层的做法，但阶段 1 在已经顶住、不再靠近目标之后仍不结束。70 步用在重复向前。

顶住之后没有改方向，是因为程序只负责交回，不改动作。step 20 的交回写明这段路径长度 0.00 m、净位移 0.00 m、3 次前进都小于 2 厘米。同一条提示仍允许 `look_around`、左转 30°、右转 30° 或继续 forward，没有写「位移已经是 0 就不能再 forward」。模型的回复把泳池还在右侧读成阶段 1 没完成、前方道路是通的，于是又选 forward。上一问的回复会写进下一问，这句话被原样重复了很多次。低层收到的仍是 “Go straight past the pool.”，输出的也是前进。

这只是一条，不是 50 条对照。
