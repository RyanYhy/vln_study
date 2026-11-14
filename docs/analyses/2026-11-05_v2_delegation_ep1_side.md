# v2_delegation：episode 1，画面一侧由程序转向

跑次：`topics/v2_delegation/results/2026-11-05_2131_ep1_side`。模型 qwen3-vl-plus。`continue` 必须带 `target` 和 `image_side`。`left` / `right` 由程序转两次 15°，再把新画面交回 Planner。`center` 才交给低层。

| 指标 | 这一条 |
|---|---|
| SR | 1 |
| SPL | 1 |
| NE | 2.05 m |
| Oracle Success | 1 |
| 步数 | 44 |
| 终止 | `planner_stop` |

step 19 这次选了 `left`，目标写成 the living area visible through the left opening。程序转了 30°。下一眼沙发仍在左侧，它又选了一次 `left`。再下一眼把沙发放在画面正中，改为 `center`，之后由低层前进，并在 step 43 由 Planner STOP。

这仍是一条 episode，不是 50 条对照。上一条 `2102_ep1_heading` 没有这个转向接口，系统 STOP，NE 6.14 m。
