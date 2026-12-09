# v2-2-2_escape · stuck_escape 四条探针

跑次：`topics/v2-2-2_escape/results/2026-11-19_1145_stuck_escape`  
模型：qwen3-vl-plus。动作预算 50。报告：`reports/runs/v2-2-2_escape/2026-11-19_1145_stuck_escape/c82f97ac13b67fd1/index.html`  
episode：7、16、37、127。**不是 50 条对照**，不能拿目录 SR 当正式结果。

## 指标

| ep | success | SPL | Oracle | NE (m) | steps | term | escape_count |
|----|---------|-----|--------|--------|-------|------|--------------|
| 7 | 0 | 0 | 0 | 5.24 | 40 | planner_stop | **1** |
| 16 | 1 | 0.98 | 1 | 0.37 | 47 | planner_stop | 0 |
| 37 | 1 | 1.00 | 1 | 1.19 | 45 | planner_stop | 0 |
| 127 | 1 | 0.92 | 1 | 2.68 | 45 | planner_stop | 0 |

目录均值 SR 0.75、SPL 0.73、NE 2.37。四条里只有 **ep7 触发了 escape**。

## Escape 本身（ep7）

- step 14：连续 3 次前进位移 &lt; 0.02 m（NE 卡在 8.02 m）→ phase=`escape`，选 **right**，执行 4×TURN_RIGHT + MOVE_FORWARD。
- 脱困前进后 NE 8.02 → 7.80；随后普通 handback，Planner 又选 forward，一路降到约 5.24 m 后在 step 39 Planner STOP（仍在 3 m 外）。
- 脱困后第一次交回理由是 `escape_maneuver`，模型仍写 continue/forward——门控把身体拧开了，但**没有改「脱困后怎么跟指令」**。

对照：同条 v2-3（`2026-11-08_1744_ep7`）顶住后仍 forward，停在 NE 8.02、70 步；本版至少从顶住点挪开并继续靠近，但最终仍失败。v2-2 单条追加 ep7 曾停在 NE 3.80（更近），也不能据此说 escape 更差——合同与随机性都不同。

## 另外三条：escape 没上场

16 / 37 / 127 全程 `escape_count=0`，没有 `blocked_forward` 交回。它们成功，说明的是 **v2-2-2 合同 + 这一次采样**，不是 escape 装置有效。

粗对照（同 ep、旧跑次，仅供看数量级）：

| ep | 本探针 | v2-2 fifty | v2_delegation fifty |
|----|--------|------------|---------------------|
| 16 | SR1 NE0.37 | SR0 NE9.34 | SR0 NE8.61 |
| 37 | SR1 NE1.19 | SR0 NE8.49 | SR1 NE0.38 |
| 127 | SR1 NE2.68 | SR0 NE3.94 | SR0 NE3.93 |

单次波动很大；37 在 delegation 也曾成功，16/127 这次变好不能归因 escape。

## 有价值的发现

1. **触发与执行链路是通的**：卡住 → ±60° → 选边 → 转 60°+前进 → 普通交回，证据完整。
2. **触发很稀**：四条目标「卡住」里只有 7 进了 escape；16/37 这次根本没顶死，探针覆盖偏窄。
3. **escape 解决的是「顶住还 forward」的执行层，不是 STOP/进度**：ep7 拧开后仍过早 STOP，NE 5.24。
4. **不能用 3/4 成功吹 SR**：三个成功都没调用 escape。

## 对下一步的建议

- 若要验 escape：再挑历史上明确 `blocked_forward` / 位移为 0 仍 forward 的条（或从 fifty 里筛无效前进次数高的），不要只靠「印象中会卡」的 16/37。
- ep7 类：考虑脱困后短暂禁止立刻再 forward，或强制小角/再看一眼，避免拧开后立刻又顶到下一堵墙或乱停。
- 与 `v2-2-2`（无 escape）同 ep 对照，才能把增益从合同/采样噪声里拆出来。
