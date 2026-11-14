# v2_delegation、v2-1、v2-2 的合同差在哪

三版的低层都是 `topics/new_baseline/policy.py`。交回条件相同：走路模型 STOP、连续 3 次前进位移不足 2 cm、一段满 10 步、来回转向。Planner 对话累积各段前视，不给到目标的距离。`instruction` 只替换低层那一句。`target` 只记录，不执行。动作预算 50，成功半径 3 m。每次离散转向仍是 15°。

差别只在 Planner 用哪个字段下令，以及 v2-2 多出来的取图和停步复核。

## 相对 v2-1_next_motion

v2_delegation 用 `image_side` 描述目标在当前画面的哪一侧。v2-1 改成 `next_motion`，由这个字段决定身体怎么动。

| | v2_delegation | v2-1_next_motion |
|---|---|---|
| 继续时的执行字段 | `image_side`：`left` / `center` / `right` | `next_motion`：`turn_left` / `forward` / `turn_right` |
| `left` 或 `turn_left` | 程序转 30°（两次 15°），再把新前视交给 Planner | 相同 |
| `right` 或 `turn_right` | 程序转 30° | 相同 |
| `center` 或 `forward` | 交给低层往前走 | 相同 |
| `target` | 记录目标名称 | 仍只记录。提示词写明：上一句里的 “on the left” 不能当成这一步的动作 |
| STOP | Planner 说 stop 就结束 episode | 相同，没有四向图复核 |

v2-1 的提示词还要求：通道已经在前方、只是偏离开画面中线时，`next_motion` 必须是 `forward`。`reason` 里写了向前，也不能代替这个字段；程序只读 `next_motion`。

v2-1 没有 50 条。已跑的是 episode 121（`2026-11-06_1628_ep121`，SR 1，NE 0.61 m）和 episode 127（`2026-11-06_1755_ep127`，SR 0，NE 4.84 m）。

## 相对 v2-2_four_view

v2-2 保留 v2-1 的 `next_motion`，再加三件事。v2_delegation 里都没有。

1. **`look_around`。** 前视里通道不在正前方时，Planner 先要四向图。程序用额外相机给出前、左、后、右，身体不动，不占 50 步。自上次身体移动以来只能要一次。指令里写了 turn around，不会因此自动取图。
2. **90°、180°、-90°。** 只在刚刚看过四向图的那一问里可选。90° 是面对左视图（6 次左转），180° 面对后视图（12 次左转），-90° 面对右视图（6 次右转），都计入 50 步。转完先看新的前视。30° 的 `turn_left` / `turn_right` 仍在，用来修正已经靠近画面中央的通道。没有四向图时，这三个大角度不会执行。
3. **前视 STOP 不直接结束。** 第一次 stop 不送进环境，原地再给四向图。下一问才能真正 STOP。下一问若改为继续，可以选大角度。连续两次 stop、中间没有移动，第二次结束 episode。

v2-2 的 50 条是 `2026-11-09_1335_fifty`：SR 0.10、SPL 0.087、Oracle Success 0.12、NE 8.11 m。同一 50 条上，v2_delegation 是 SR 0.14、SPL 0.128、Oracle Success 0.14、NE 7.58 m。逐步对照见 [2026-11-13_v2-2_four_view_fifty.md](2026-11-13_v2-2_four_view_fifty.md)。
