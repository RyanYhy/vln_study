# eval_spatial_commit_stop：预知停能主动结束，但剩余距离系统性估短

- **跑次**：`topics/eval_spatial_commit_stop/results/2026-09-16_1413_commit_stop_arch`
- **对照**：`eval_spatial` ep8–15 的 Ep10–12（`2134`）；`eval_spatial_stop` `2355` 拱门段
- **改动**：看图禁 STOP；`mode=approach|commit`；commit 时用当前图锁死剩余动作，盲跑完由系统 STOP
- **模型**：qwen3-vl-plus；Ep10–12；n=1；成功半径 3m；测地线均为 7.11m

## 结论（先说）

**机制跑通了，估距没跑通。** 三条都完成了一次 `commit` + 盲执行 + 主动 STOP（不再是 50 步掐停或「看见就停」）。但 **三条 commit 时都写成「还剩 ~1.5 m ≈ 6 FORWARD」**——和 prompt 里的示例几乎逐字相同。Ep10/11 停在圈外（NE 3.61 / 3.11，OS=0）；只有 Ep12 碰巧已经够近（commit 时真实剩余约 2.4 m），6 步后进圈成功。

你的两个怀疑都成立：

1. **「地标」在 prompt 里是一串泛化例子，不是「本条指令的终点地标」。**
2. **「身前比较近」几乎没有可检查的画面标准**，大拱门从远处就「清晰可认」，模型会过早 commit，再套用示例里的 1.5 m。

## 总指标（Ep10–12）

| | SR | SPL | Oracle | 平均 NE |
|--|----|-----|--------|---------|
| eval_spatial | 0.00 | 0.00 | 1.00 | ~4.4 m |
| eval_spatial_stop | 0.33（Ep10 掐停擦线） | — | 0.33 | ~4.0 m |
| **commit_stop** | **0.33**（Ep12） | **0.33** | **0.33** | **2.53 m** |

相对 spatial：平均 NE 从 ~4.4 m 降到 2.53 m，且全部是**主动 STOP**。相对 stop：Ep12 从 4.39 m 早停变成 0.86 m 成功；Ep10/11 从「走过圈又离开 / 早停」变成「停短、从未进圈」（OS 从 1 掉到 0）。

## 逐条：估距 vs 几何

三条测地线都是 7.11 m。commit 时真实剩余 ≈ 最终 NE + 盲跑前进距离（6 × 0.25 = 1.5 m；路径近似直走）。

| Ep | 指令终点 | commit 步 | 模型自称剩余 | 盲跑 | 最终 NE | commit 时约剩 | 偏差 |
|----|----------|-----------|--------------|------|---------|---------------|------|
| 10 | entrance under balcony / other room | 8 | **1.5 m / 6F** | 6F | 3.61 m | **~5.1 m** | 估短 ~3.6 m |
| 11 | wait the archway | 10 | **1.5 m / 6F** | 6F | 3.11 m | **~4.6 m** | 估短 ~3.1 m |
| 12 | Stop in the archway | 19 | **1.5 m / 6F** | 6F | **0.86 m** 成功 | **~2.4 m** | 估短 ~0.9 m |

轨迹都是纯前进 + STOP：

```
ep10 FAIL  F8 + commit(6F) S     总前进 3.5 m / 7.11 m
ep11 FAIL  F10 + commit(6F) S    总前进 4.0 m
ep12 OK    F19 + commit(6F) S    总前进 6.25 m
```

Ep10/11 的 Oracle=0：盲跑结束后人仍在 3 m 圈外，说明问题不是「走过了」，而是 **commit 太早 + 剩余步数太少**。

## 证据：示例锚定 + 一帧跳变

prompt 示例原文：

> Archway close ahead, about 1.5 m of floor left ≈ 6 FORWARD

三条 commit reason 全部落在同一模板：

- Ep10：`~1.5 m … ≈ 6 × 0.25 m FORWARD`
- Ep11：`~1.5 m … ≈ 6 FORWARD`
- Ep12：`~1.5 m … ≈ 6 × 0.25 m steps`

Ep10 更夸张：step 7 还写 `mid-range (~3–4 m)` → approach；**下一步** step 8 就变成 `close … ~1.5 m` → commit。同一条走廊，0.25 m 不可能少 2 m。说明「是否 commit」和「估几米」都不可靠，且被示例数字吸住。

commit 帧（Ep10 step 8）：拱门仍在大厅远端，前景还有地毯、扶手椅、大片木地板——按人眼不是「门槛前一两米」。Ep12 step 19 时拱门才真正占画面中部偏近，所以同样「估成 1.5 m」碰巧还能进圈。

## Prompt 里「地标」现在怎么写的

原文：

> the last stop landmark (archway, doorway, rug, furniture named as the stop place)

问题：

1. **括号里是类型菜单，不是「从本条 Instruction 抽出的终点」。** 模型容易把「视野里最大的拱门」当成 last landmark，而不是指令停点。
2. Ep10 终点是 *entrance under the balcony / entrance to the other room*；客厅里还有侧向拱门。模型 reason 虽提到 balcony，但估距仍按「对面大拱门还剩 1.5 m」处理，和几何不符。
3. 「last」没有操作定义（最后出现的词？最终 STOP 处？），和 stages 里的 `stop_cue` 比起来含糊。

**应该改成：只认指令要求停下的那个地方**（本条的 stop place），中间路过的客厅/走廊不算 commit 地标。当前这刀还没节点表，至少应在 prompt 里写清：先从 Instruction 点名终点地标，再只对它做 approach/commit。

## 「身前比较近」为什么不够准

当前定义：

> roughly close ahead: still in front of you, clearly recognizable, remaining distance looks like a few meters or less

对大开口（拱门）几乎总是太松：

| 条件 | 拱门上的问题 |
|------|----------------|
| clearly recognizable | 大厅对面 5 m 外就已经清晰 |
| a few meters or less | 「几米」含 1–5 m，和成功半径 3 m 冲突 |
| walkable floor 要折进步数 | 模型会写，但数字仍抄 1.5 m 示例 |

和 `eval_spatial_stop` 的近景规则同类失败：大结构填满画面中部 ≠ 人在门槛。commit 只是把「早 STOP」换成了「早 commit + 固定少走几步」。

更可检查的候选（下一刀可试，本笔记不改代码）：

- 门槛 / 门框底部进入画面下半，且门洞左右墙已贴到画面左右缘附近
- 地标与你之间的可见地面短于约 1–2 m（并要求估距时 **上取整、宁多勿少**）
- 禁止把 prompt 示例里的「1.5 m / 6」当默认答案；示例改用不同数字，或删掉具体米数

## 和旧实验比：这刀证明了什么

| 机制 | spatial / stop | 本跑次 |
|------|----------------|--------|
| 看见拱门就停 | Ep12 NE≈4.4 m | 被 commit 推迟；Ep12 成功 |
| 走过圈不停 / 掐停 | Ep10/11 OS=1 | 变成停短 OS=0 |
| 主动结束 | 少 | 三条都主动 STOP |

所以：**「锁死剩余动作再盲跑」这条控制链是有效的**；当前瓶颈是 **何时 commit + 估多少步**，不是系统有没有把 STOP 接上。

## 建议的下一步（仍属 Ep10–12 消融）

1. **终点地标**：prompt 要求先写出 `stop_landmark=`（必须来自 Instruction 的停点句），commit 只允许针对它。
2. **收紧 commit 门**：用画面几何（下半屏 / 门槛 / 剩余地面），去掉或改掉「1.5 m ≈ 6」示例，避免锚定。
3. **估距偏置**：明确「宁多走 2–4 步，不要估短」；可对比一组强制 `ceil` 多估 50% 的变体。
4. 先不要扩到节点序列；把停准测稳再叠人手节点。
