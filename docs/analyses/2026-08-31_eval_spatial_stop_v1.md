# eval_spatial_stop：近景才停，停得对吗

- **跑次 1**：`topics/eval_spatial_stop/results/2026-08-31_2350_ep1-3`
- **跑次 2**：`topics/eval_spatial_stop/results/2026-08-31_2355_ep10-18`
- **对照**：`eval_spatial` 同 ep（`1914` / `2134` / `2238`）
- **改动**：居中规则不动；加一段何时 STOP——近景才停、中间还有地面就前进、走过了立刻停；reason 必须带 `still approaching` / `in the near field, STOP` / `already beside or past, STOP`
- **模型**：qwen3-vl-plus；每条 n=1
- **意图**：消融 Ep2 远看就停、Ep1 从不 STOP、拱门 Ep10–12、台球室近窗 0m 停

## 结论（先说）

**话术几乎每步都在写，成功条没有变多。** 重叠的 12 条上 spatial SR=0.25（Ep1/3/18），stop SR=**0.17**（Ep1/10）。Oracle 从 0.50 掉到 0.33。

规则办成了三件事，方向并不都对：

1. **早停被推迟，不等于走到点。** Ep2 不再在 4.36m 主动 STOP，但 50 步走到 **6.05m**，更远。Ep3 仍写 *coffee table … foreground … near field, STOP*，人却在 **4.62m**（spatial 是成功 2.47m）。
2. **近景启发式分不清「哪一扇窗 / 哪一座拱门」。** 台球室 Ep16/17 开局窗确实在前景，于是用 *in the near field, STOP* 把 0m 停**说得更硬**。拱门 Ep12 轨迹几乎与 spatial 相同（`F46 S`，NE 都是 4.39m），只是把「看见拱门」改写成「已经站在门槛上」。
3. **第三种标签从未出现。** 全程 `already beside or past, STOP` = **0 次**。走过了继续居中往前冲，这条没接上。

Ep1、Ep10 两条成功都不是模型主动 STOP：都是 50 步掐停时人碰巧在圈里。

## 总指标

| 批次 | n | SR | SPL | Oracle | 平均 NE |
|------|---|----|-----|--------|---------|
| stop ep1–3 | 3 | 0.33 | 0.32 | 0.33 | 3.61m |
| stop ep10–18 | 9 | 0.11 | 0.08 | 0.33 | 6.68m |
| stop 合计 | 12 | 0.17 | — | 0.33 | 5.92m |
| spatial 同 12 条 | 12 | **0.25** | — | **0.50** | **5.49m** |

## 逐条对照（相对 spatial）

| Ep | 场景 | spatial | stop | ΔNE | 主动 STOP？ |
|----|------|---------|------|-----|-------------|
| 1 | 卧室→地毯 | 成功 0.83m，从未 STOP | **成功 0.16m**，仍未 STOP | −0.67 | 否（50 步掐停） |
| 2 | 卧室→推拉门 | 失败 4.36m，远看就停 | 失败 **6.05m**，一直 approaching | +1.70 | 否 |
| 3 | 卧室→茶几 | **成功 2.47m** | 失败 4.62m，近景茶几 STOP | +2.15 | 是，停错/停晚 |
| 10 | 拱门大厅 | 失败 4.33m，OS=1 | **成功 2.98m** | −1.35 | 否（掐停擦线） |
| 11 | 拱门大厅 | 失败 4.55m，OS=1 | 失败 4.59m，OS=1 | +0.04 | 是，仍 >3m |
| 12 | 拱门大厅 | 失败 4.39m，F46 S | 失败 **4.39m，F46 S** | 0 | 是，话术换了距离没换 |
| 13 | 餐桌→厨房 | 7.50m | 8.76m | +1.26 | 否 |
| 14 | 餐桌→厨房 | 11.79m | 8.40m | −3.39 | 否 |
| 15 | 餐桌→厨房 | 6.79m | 5.28m | −1.51 | 否 |
| 16 | 台球室窗 | L2 后停，8.61m | **第一步 STOP**，8.61m | 0 | 是，近窗 |
| 17 | 台球室窗 | 第一步 STOP | 第一步 STOP | 0 | 是，近窗 |
| 18 | 台球室电视 | **成功 1.66m** | 失败 **8.55m**，原地拧 | +6.89 | 否 |

```
ep1  OK    F L F L F L F L F L F L F R F R F R F L F L F L F L F L F10 L F10 L S
ep2  FAIL  F R F R2 F R F R F R5 F L R6 F R F2 R4 F7 R F3 R F4 R F R S
ep3  FAIL  F L F L F2 L F5 L F L F3 L F L F13 L F9 S
ep10 OK    F31 R F2 R F R F L F R F R F L F L F R F S     ← 掐停 2.98m
ep11 FAIL  F43 R F3 R F S
ep12 FAIL  F46 S                                         ← 与 spatial 同形
ep13 FAIL  R4 F2 R F43 S
ep14 FAIL  R4 F7 R F7 R5 … 左右拧
ep15 FAIL  R4 F2 R F7 R F35 S
ep16 FAIL  S
ep17 FAIL  S
ep18 FAIL  R2 L2 R L R2 L R F L R L R … F 很少
```

## 规则在画面上怎么被用

标签统计（所有 API 回合）：`still approaching` 出现很密；`in the near field` 主要出现在主动 STOP 上；`already beside or past` **一次没有**。

### 1. 卧室三条：早停挪走了，到点判定没有变准

Ep2 是这次实验最该修好的条。spatial 在 4.36m 写 *this location matches, task complete*。stop 全程 44 次 API 都标 *still approaching*，**0 次 near field**——早停确实被压住了。但轨迹从「几乎只左转」变成 **R=25**，50 步停在 6.05m，Oracle 仍是 0。不早停之后走的不是通往推拉门的路。

Ep3 两边都说茶几在前景：

> spatial：*coffee table clearly in the foreground … directly adjacent* → STOP，NE=**2.47m**（成功）  
> stop：*coffee table is in the foreground, occupying the lower half … in the near field, STOP* → NE=**4.62m**（失败）

同一句「前景茶几」，stop 版多走了 2m（36F vs 28F），停在圈外。近景规则匹配的是**物体类别**，不是「指令里那张茶几 / 距目标 <3m」。

Ep1 是反过来：地毯已经在画面右下，仍拒绝停。

> Ep1 step 49：*The rug is visible in the lower right but still distant and small, not in near field; still approaching*

此时 NE 已经 **0.16m**。规则把小件地标（地毯）判成还远，大件结构（窗、拱门）判成已到。50 步掐停才成功，和 spatial Ep1 同类运气，只是这回停得更近。

### 2. 拱门三条：Ep12 原样复现；Ep10 擦线成功与 STOP 无关

Ep12 与 spatial 逐步同构：`F46 S`，NE 都是 **4.39m**。prompt 写明 *Large structures … must not count as arrived just because they fill the center*。模型改口：

> stop Ep12：*arched wooden door fills the center … threshold is at the bottom edge … already in the archway; in the near field, STOP*

门槛在画面底边 ≠ 人在拱门里。3m 半径下仍差 4.4m。Ep11 同类：*rug inside is visible and large in the lower half* → STOP，NE=4.59m。

Ep10 成功 2.98m：最后一拍仍是 *Still approaching the archway; it's in mid-distance*，系统掐停。比 spatial 的 4.33m 近 1.3m，是后期多转了几下、掐停点运气好，**不是 near-field STOP 触发的**。

### 3. 台球室：近景规则给错误 STOP 提供了合法标签

开局窗就在身边，按字面满足「前景、很大、再走会碰到」。

> Ep16 step 0：*The window is large … window sill and immediate interior edge; in the near field, STOP*  
> Ep17 step 0：*window overlooking the garden is in the foreground … in the near field, STOP*

spatial Ep16 至少还转了 30°；stop 连转都没有。*opposite end* / *turn round* 仍然输给画面里已经很大的那扇窗，而且现在能引用官方标签。

Ep18 终点是电视不是窗，spatial 走过去成功 1.66m。stop 开局同样右转离开窗，随后 **L24 / R17 / F9** 左右交替（prompt 禁止交替），人还在起点附近 8.55m。STOP 段落没有修这条；多出来的约束把原来能走通的航向拧丢了。

### 4. 厨房：开局改成右转，不是 STOP 实验的效果

spatial Ep13/14 开局 L11；stop 三条都是 **R4**（*biased left → turn right*）。Ep14/15 NE 略近，Ep13 略远，三条仍 Oracle=0。这是居中启发式读墙的抖动，和「近景才停」关系不大。最后一拍仍写 *still approaching*，50 步用完。

## 失败机制（相对原五条）

| 原问题 | 加了 STOP 段之后 |
|--------|------------------|
| 远看地标就停（Ep2、拱门、近窗） | 话术改成 near field；**窗/拱门仍停早**，茶几停在另一处；Ep2 改成不停但走丢 |
| Ep1 从不 STOP | 仍不 STOP；看见地毯还标 approaching |
| 走过了继续居中 | `already beside or past` 从未输出 |
| 局部中线 ≠ 目标 | 未改，厨房/台球室拧转仍在 |
| 2-action batch | 未改 |

额外副作用：多一段规则会扰动整条轨迹（Ep2 变右转、Ep18 拧死）。这不是干净的 STOP 消融。

## 对下一步的建议

再加形容词（foreground / lower half）收益有限：模型会把拱门底边、窗台、任意茶几都写成 near field。

1. **STOP 不要只看「大」：要看是不是指令里那个目标、是不是已经走过中间路点。** 台球室「对面的窗」和开局窗同属 window，近景规则必然误停。
2. **拱门 / 门洞单独量化**：例如「门框左右两侧墙还在画面中部 → 禁止 STOP」，不要让模型自己宣布已到门槛。
3. **小件地标（地毯、椅子）不要用「占画面比例」。** Ep1 已经站在地毯旁仍判 small。
4. 若还做 STOP 消融，应用**同一条已走对的轨迹**只改最后是否停（Ep1、Ep18、Ep10–12），不要和开局转向缠在一起。
