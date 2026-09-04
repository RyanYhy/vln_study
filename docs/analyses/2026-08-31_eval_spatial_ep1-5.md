# eval_spatial：路通了为什么到不了终点

- **跑次 1**：`topics/eval_spatial/results/2026-08-31_1914_ep1-5`（ep 1–5）
- **跑次 2**：`topics/eval_spatial/results/2026-08-31_2134__ep8-15`（ep 8–15）
- **跑次 3**：`topics/eval_spatial/results/2026-08-31_2238_ep16-20`（ep 16–20）
- **模型**：qwen3-vl-plus
- **Prompt**：英文空间对齐（居中再前进）
- **数据**：val_unseen，成功半径 3m，前进一步 0.25m，最多 50 步

## 总指标

| n | SR | SPL | Oracle SR | 平均 NE |
|---|----|-----|-----------|---------|
| 5 | 0.40 | 0.38 | 0.40 | 4.75m |

Oracle = SR：失败条全程没进过 3m 圈，不是走过了又离开。

## 意外的对照结构

- **Ep1–3**：同一起点/终点，场景 `zsNo4HB9uLZ`，平面，测地线 7.96m，只换指令。
- **Ep4–5**：同一起点/终点，场景 `TbHJrupSAjP`，目标在楼上（Δy = +2.17m），测地线 9.66m。

平面三条前进占比约 77%，一次右转都没有。楼梯两条转弯占比 41–45%。

## 逐条结果

| Ep | 指令要点 | 结果 | NE | 实际前进 | 怎么结束 |
|----|----------|------|-----|----------|----------|
| 1 | 出卧室 → 沙发 → 停在地毯旁 | 成功 | 0.83m | 10.0m | 50 步被掐停，模型从未 STOP |
| 2 | 走廊 → 餐厅 → 客厅电视，停在椅子和推拉门旁 | 失败 | 4.36m | 6.75m | 远看地标就 STOP |
| 3 | 左转，过餐厅，在茶几旁等 | 成功 | 2.47m | 7.0m | 近景 STOP |
| 4 | 上楼，沿扶手进卧室，走向衣帽间 | 失败 | **10.78m** | 6.75m | 比测地线还远，人还在楼下 |
| 5 | 上楼，掉头进门，到床，右转进门口 | 失败 | 5.31m | 7.5m | 看见床，人还在走廊 |

压缩轨迹（F 前进，L/R 转向，数字为连续次数，S 停止）：

```
ep1 OK   F2 L F3 L F3 L F5 L F L F3 L F L F L F L F7 L F13 S
ep2 FAIL F2 L F3 L F3 L F5 L F L F3 L F L F9 S
ep3 OK   F2 L F L F3 L F5 L F L F3 L F L F5 L F7 S
ep4 FAIL F2 R F R F R F5 R F R F L F L F L9 F L F3 L F L F3 L F3 L F L F L F S
ep5 FAIL F2 R2 F2 R F R F R F3 R F L F L F R F R F3 R F L F3 L F L F3 L F L F L F L3 F3 S
```

## 道路通畅后仍到不了：五个机制

Prompt 规则是「没居中就先转，居中才前进」。模型写出 *viewpoint roughly centered, path is clear* 后就会连走。这 5 条里约 49 次这种判定，失败仍然发生。

### 1. 局部中线 ≠ 全局目标

空间分析只保证眼前这条通道居中，不保证是指令里的那条。Ep4 后期多次居中前进，理由却是客厅双开门、落地窗、扶手椅，目标在楼上衣帽间。终点 10.78m > 测地线 9.66m，走了反方向。

### 2. 转完立刻前进，看不到转后画面

每次 API 最多执行 2 个动作，图像只在整批执行完后更新。实际几乎全是 `TURN_*` + `MOVE_FORWARD`。15° 校正后立刻走 0.25m，转过了就撞墙。

- Ep4 step 18 左转再前进 → step 20 面对空白墙，接着连续左转 9 次（135°）自救。
- Ep5 至少 6 次「转+进」后下一步仍是 severely biased / facing wall。

### 3. 看见地标就 STOP，没有距离概念

开敞客餐厅里电视、餐桌、推拉门可以同时入画。同一条几何路径，成败由 STOP 质量决定：

- Ep2 在 4.36m 写 *this location matches, task complete*（阈值 3m）。
- Ep3 写 coffee table *in the foreground*，停在 2.47m，成功。
- Ep1 一直写 *rug further ahead, continue forward*，靠步数上限才停在 0.83m，成功带有运气。

### 4. 楼梯破坏左右对称启发式

不上楼不可能成功。楼梯一侧有扶手，画面永远不对称，模型反复判定 biased。

- Ep4 净转角 +195°，API 里 14/25 次第一动作是左转；后期理由混入 living area。
- Ep5 左右来回切了 3 次（prompt 禁止交替转向，但中间夹一次 FORWARD 就绕过了）。指令要求 turn around，从未掉头。床在侧门里时，规则仍要求先把走廊居中。

### 5. 步数预算被回正吃掉

50 步全前进也只有 12.5m。楼梯两条实际只走了 6.75–7.5m，测地线 9.66m。转弯里很大一部分是贴墙后的连续转向，不是沿最短路的必要转弯。

## 对下一步实验的建议

再加强「必须居中再前进」收益有限：失败条里模型已经在居中后前进。该改的是走哪条路、何时停、转弯后是否看图。

1. **TURN 单独一拍**，看完新图再决定走不走（拆掉 2-action batch）。
2. **STOP 加近景约束**：地标在远处 / background 时禁止停。
3. **楼梯例外**：扶手不对称不算偏航；看见踏步就前进。
4. 用 Ep1–3 做 STOP 消融，用 Ep4–5 做楼梯规则消融，起终点已经对齐。

## 补充：ep8–15（`2026-08-31_2134__ep8-15`）

换场景后 **SR = 0**（8 条全失败），Oracle = 0.375，平均 NE = 6.92m。三种几何，每种三条指令共用起终点：

| 场景 | Ep | 测地线 | 结果要点 |
|------|-----|--------|----------|
| `x8F5xyUWy9e` 吧台大厅 | 8, 9 | 10.45m | **50 步全前进、一次没转**，两条都停在 8.02m，Oracle=0 |
| `2azQ1b91cZZ` 拱门大厅 | 10, 11, 12 | 7.11m | 几乎全前进；Oracle=1（走过 3m 圈又离开）。Ep12 在拱门前主动 STOP，但仍 4.39m |
| `zsNo4HB9uLZ` 餐桌→厨房 | 13, 14, 15 | 12.04m | 开局连转：Ep13/14 连续 **L11**（165°），Ep15 左右拧完再长直走。Oracle=0 |

轨迹：

```
ep8  F50 S          自认居中，朝错误航向往前冲
ep9  F50 S          与 ep8 同一几何，同样一次不转
ep10 F36 R F R F R F9 S
ep11 F38 R F6 R F3 R S
ep12 F46 S          看见拱门就 STOP，距离仍 >3m
ep13 L11 F …        开局空转 165°
ep14 L11 F L F L …  指令有 far left，开局同样连左转
ep15 R2 L F R F L … 然后 F33
```

### 这批新暴露的机制

**开敞大厅里「看起来居中」= 错误航向。** Ep8 step 0：*left wall (textured stone) and right side (bar counter) are symmetrically framed … path is clear* → 连走 50 步。吧台实际在侧前方，测地线 10.45m，走了 12.5m 还剩 8.02m，全程没进过 3m 圈。居中启发式在「左墙 + 右空」的非走廊空间会把斜向目标当成已经对准。

**拱门地标仍是远看就停。** Ep12：*doorway fills the central portion of the frame … reached the intended stopping location*，NE=4.39m。和 ep1–5 的 Ep2 同类：画面里有拱门 ≠ 站在拱门里。Ep10/11 Oracle=1 说明人曾经靠近过，50 步上限或晚停把人带出圈。

**指令里的 left 仍会变成开局连转。** Ep14 写 *far left corner of the table*，spatial 开局 L11。Ep13 指令没有 turn left，同样 L11——同一起点（面墙/餐桌）被判 *biased right* 就狂左转，和卧室那条「只左转」是同一套规则，只是这次转过了头。

### 和 ep1–5 合在一起

| 批次 | n | SR | OS | NE |
|------|---|----|----|-----|
| ep1–5 | 5 | 0.40 | 0.40 | 4.75m |
| ep8–15 | 8 | 0.00 | 0.38 | 6.92m |
| 合计 | 13 | 0.15 | 0.38 | — |

ep1–5 的 0.40 含运气（同一卧室三条指令里中了两条）。开敞大厅 + 远拱门 + 厨房长路径上，纯居中几乎不能成功；OS>SR 说明「走过终点附近却不停」在这批更明显。

## 补充：ep16–20（`2026-08-31_2238_ep16-20`）

n=5，SR=0.20，SPL=0.20，Oracle=0.20，平均 NE=6.87m。Oracle=SR：失败四条全程没进过 3m 圈。两种几何：

| 场景 | Ep | 测地线 | 共用起终点 |
|------|-----|--------|------------|
| `2azQ1b91cZZ` 台球室（与 ep10–12 同场景、**不同起点**） | 16, 17, 18 | 8.61m | 起点 `(20.81, 10.47)` 面窗；目标 `(12.23, 10.42)` 房间另一头 |
| `QUCTc6BB5sX` 客厅→厨房（新场景） | 19, 20 | **13.21m** | 起点走廊拱门；目标在厨房/四向交叉 |

逐条：

| Ep | 指令要点 | 结果 | NE | 前进 | 怎么结束 |
|----|----------|------|-----|------|----------|
| 16 | 掉头，过台球桌，停在窗边 | 失败 | **8.61m**（=测地线） | 0m | 转 30° 看见窗就 STOP |
| 17 | 走到台球室**对面**俯视花园的窗 | 失败 | **8.61m** | 0m | **第一步 STOP** |
| 18 | 过台球桌（左侧），停在沙发对面的电视前 | **成功** | 1.66m | 7.50m | 近景看见 TV 主动 STOP |
| 19 | 绕沙发进厨房，沿吧台去楼梯旁拱门 | 失败 | 9.16m | 10.25m | 50 步掐停，Oracle=0 |
| 20 | 沙发后进厨房，到门外左转，四向交叉停下 | 失败 | 6.34m | 10.50m | 50 步掐停，Oracle=0 |

```
ep16 FAIL L2 S              知道要转 180°，只转了 30°，近窗当终点
ep17 FAIL S                 开局窗 = 目标窗
ep18 OK   R2 L6 R F L3 F L F L F L F L F25 S
ep19 FAIL F24 R F L F R F L F R F L F L F3 L F L F7 S
ep20 FAIL F4 R F R F L F L F L F L F21 L F11 L F S
```

### 台球室：近窗把「对面那扇窗」吃掉了

起点已经对着一扇窗。目标在房间另一头（Δx ≈ −8.6m），指令 16/17 要去的也是窗，18 要去的是同一坐标上的电视。

**Ep17 是目前最干净的「看见地标就停」**：一步都没走。

> Ep17 step 0：*directly facing a large window with a clear view of the garden … already at the target location* → STOP，NE=**8.61m**

指令写了 *opposite end of the billiard room*，模型只匹配了「窗 + 花园」，没匹配「对面」。

**Ep16 更说明 2-action batch 和 STOP 怎么叠在一起。** 第一步其实读对了指令：

> Ep16 step 0：*instruction requires turning round … rotate ~180 degrees. Two consecutive LEFT turns (30° total) are the first step*

转完 30° 后新画面里窗还在右侧（房间角落），指令末尾 *stop by the window* 立刻生效：

> Ep16 step 2：*window on the right … instruction says to 'stop by the window' … the target location has been reached*

人还在起点。它知道要转 180°，但一次 API 只能转 30°；下一拍被近处那扇窗截胡。这不是 ep8 那种 F50 走偏，是 **还没出发就停**。

**Ep18 成功，是因为终点词换成了电视，开局那扇窗对不上。** 它先在窗/墙前面拧（`R2 L6`），再找到台球桌在左、走廊居中，连走 25 步：

> Ep18 step 22：*pool table is visible on the left side as instructed … distant doorway aligned* → 开始长直走  
> Ep18 step 46：*television clearly visible … at close range, and the couch is visible on the left* → STOP，NE=**1.66m**

和 ep1–5 的 Ep3 同类：地标真的在目标附近，近景 STOP 碰巧有效。同一几何、只换终点词，16/17 死在近窗，18 能走完。

### 厨房长路径：拱门居中 + 步数不够

测地线 **13.21m**，全前进也只有 12.5m。两条都 Oracle=0，走了 10.3–10.5m，分别还剩 9.16m / 6.34m——方向也不对，不是单纯差两步。

开局和 ep8 吧台、ep10 拱门同一套：看见对称拱门就前进。

> Ep19 step 0：*arched hallway ahead is symmetrically framed … progresses toward the living room*  
> Ep19 step 4（才走了 1m）：*after having navigated around the couches. Continuing forward aligns with … the hall beside the stairs*

指令里的「绕沙发背面」在第 4 步就被写成已经做完。之后 F24，再在餐厅里左右拧。最后一步仍在追远处拱门：

> Ep19 step 48：*distant arched entryway is aligned with the image center … progressing toward the arched entryway beside the stairs*

Ep20 指令有明确的 *Turn left when you reach the doors*。走到玻璃门时确实左转了（step 36），然后又进一条长廊居中直走，50 步掐停在 6.34m，没主动 STOP。四向交叉这个终点没有近景判定，步数先用完。

### 这批新暴露 / 加硬的机制

1. **近处同类地标 ≠ 指令里的那一个。** 「窗」在起点和终点都有；*opposite end* / *turn round* 压不过画面里已经很大的那扇窗。Ep2、Ep12 是走了一段才早停；这里是 0m 就停。
2. **「掉头」一次只能转 30°。** Ep16 口头要 180°，batch 上限把它变成 L2，下一拍被 STOP 接走。
3. **长路径上指令子目标会被宣告完成。** Ep19 走了 1m 就写已经绕过沙发。居中规则不检查中间路点是否真的经过。
4. **13m 测地线在 50 步预算外。** 即使航向全对也差一口气；这两条连圈都没进，预算不是唯一原因。

### 和前面合在一起

| 批次 | n | SR | OS | NE |
|------|---|----|----|-----|
| ep1–5 | 5 | 0.40 | 0.40 | 4.75m |
| ep8–15 | 8 | 0.00 | 0.38 | 6.92m |
| ep16–20 | 5 | 0.20 | 0.20 | 6.87m |
| 合计 | 18 | 0.17 | 0.33 | — |

三次成功（Ep1、3、18）都是：路大致走对 + 终点地标在近处入画。台球室把「远看就停」推到了极限——开局那扇窗就能让两条指令原地结束。
