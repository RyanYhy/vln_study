# eval_spatial vs eval_spatial_subgoal：把指令转向写成「路口只转一次」之后

- **对照 ep1–5**：`topics/eval_spatial/results/2026-08-31_1914_ep1-5`
- **本轮 ep1–5**：`topics/eval_spatial_subgoal/results/2026-08-31_2103_subgoal_v1`
- **对照 ep8–15**：`topics/eval_spatial/results/2026-08-31_2134__ep8-15`
- **本轮 ep8–15**：`topics/eval_spatial_subgoal/results/2026-08-31_2121_subgoal_v1_ep8-15`
- **改动**：动作名仍是 TURN_LEFT；prompt 加一段：指令里的 turn left/right 是到路口才做一次的子目标；日常居中只看画面；禁止用指令转向词当持续旋转的理由
- **模型**：qwen3-vl-plus；每条 n=1

这是 alias（改输出名）之后的下一刀：不动 token，改英文规则。

## 结论（先说）

**话术改成功了，路走坏了。** Reason 里几乎每步都写 *Image only*、*not yet at the instruction's turn-left*——不再出现 alias 那种 *to the left per instruction, keep turning*。但 SR 从 0.40 掉到 **0.00**，平面三条（Ep1–3）全部卡在同一处（剩余都是 **8.73m**），出不去卧室。

原版「只左转、能走出走廊」被拆掉以后，模型改成按画面左右来回修，**左右交替**（Ep1 转向换向 11 次）。禁止「因为指令而连转」的同时，把原来碰巧有效的单向左转也禁掉了。

## 总指标

| | SR | SPL | Oracle | 平均 NE |
|--|----|-----|--------|---------|
| eval_spatial | 0.40 | 0.38 | 0.40 | 4.75m |
| eval_spatial_alias（A/B/C/D） | 0.00 | 0.00 | 0.00 | 8.73m |
| **eval_spatial_subgoal** | **0.00** | **0.00** | **0.00** | **7.90m** |

5 条都是 51 步系统 STOP，没有一次主动 STOP。

## 逐条对照

| Ep | 指令 | spatial | subgoal | ΔNE |
|----|------|---------|---------|-----|
| 1 | **turn left** | 成功 0.83m，L=10 R=**0** | 失败 **8.73m**，L=10 R=**14** | +7.90m |
| 2 | 无 turn left | 失败 4.36m，L=7 R=0 | 失败 **8.73m**，L=10 R=14 | +4.37m |
| 3 | **Turn left** | 成功 2.47m，L=8 R=0 | 失败 **8.73m**，L=10 R=14 | +6.27m |
| 4 | 上楼 | 失败 10.78m | 失败 **5.87m** | **−4.91m**（变近，仍失败） |
| 5 | turn to the right | 失败 5.31m，L=11 R=9 | 失败 7.46m，L=**0** R=15 | +2.14m |

Ep1/2/3 的 F/L/R 都是 **26/10/14**，终点距离小数都一样。三条不同指令，走成了同一套「贴墙左右拧」的模板，人还在出发附近。

轨迹：

```
ep1 spatial OK   F2 L F3 L … L F13 S          只左转，走得出去
ep1 subgoal FAIL F6 R F R F R3 … L R L R …    左右来回，出不去

ep3 spatial OK   只左转，茶几旁 STOP
ep3 subgoal FAIL 和 ep1 几乎同构的 R/L 交替

ep5 subgoal      全程 0 次左转、15 次右转（净 −225°）
```

## 话术上：串义被按住了

这正是 prompt 想要的。Ep1 step 0：

> *instruction turn-left will be executed only after reaching the junction*

之后约 20+ 步都是 *Image only … not yet at the instruction's turn-left subgoal*。没有再把「指令说了 left」写成「现在继续转」。

所以：**「指令转向 ≠ 每步按 TURN_LEFT」这件事，模型听懂了。**

## 几何：正对走廊，右侧小房间被当成「要居中的开口」

Ep1–3 同一起点：正面是该走的通道，右侧有小房间/衣帽间开口。模型**口头上不认为这是指令路口**（反复写 *not yet at the junction*），但**视觉上把右侧开口当成该对准的路**。

同一段几何，两种读法：

| | 看见右侧 | 结论 | 动作 |
|--|----------|------|------|
| 原版 spatial step 2 | *right is dominated by a close wall/door frame*；左边才是 *hallway entrance* | 侧门是障碍/门框，主路在左 | **TURN_LEFT**，把走廊摆中间 |
| subgoal step 6 起 | *left wall dominates, **right side open***；还写过 *closet wall*、*clothing on left*、*closet-like space* | 右边更空 = 偏左 = 该把开口摆中间 | **TURN_RIGHT**，拧进侧间 |

居中规则是「哪边墙占比大，就认为朝向偏那一边」。左侧衣柜墙填满画面、右侧小房间是开口 → 判定 biased left → 右转。侧间在视觉上像一个 T 字岔路，prompt 又满篇 *junction / intersection*，居中会去「对准开口」，即使它同时说这不是 instruction 的路口。

转进侧间之后画面变成贴墙，再判定 biased right → 左转，于是在卧室门口和侧间之间拧。这就是 Ep1–3 终点距离完全一样的原因：三条指令还没出门，已经被这块侧向开口绑死了。

## 路上：矫枉过正，左右拧死

原版 Ep1–3 **一次右转都没有**。那不是指令抢动作名，是居中规则碰巧总往左转，而这个场景出门确实要往左。subgoal 强调「别因为指令而左转」之后，模型开始认真用 TURN_RIGHT 做「画面偏左就右转」。

结果：

1. **左右交替**（prompt 仍禁止，但夹着 FORWARD 就绕过去了）。Ep1 转向换向 11 次。典型一步：偏左 → R+F；下一步画面又偏右 → L+F。人在门口原地拧。
2. **永远「还没到路口」**。因为根本没走出去，*not yet* 成了口头禅，子目标一次也执行不成。
3. **映射也会反**。Ep1 step 36：reason 写 *biased right*，按规则该左转，实际出了 TURN_RIGHT。

Ep5 是另一个极端：指令后半有 *turn to the right*，本轮 **零左转、15 右转**，最后看见远处的床还在前进，没有 STOP。楼梯/门口的「偏左就右转」被用满，该左转时也不转了。

Ep4 是唯一 NE 变好的（10.78→5.87）。上楼时多右转可能碰巧对了一点，但结尾仍是模糊贴墙、L2 R2 对打，Oracle 仍是 0。

## 和 alias 对照着看

| 手段 | 模型怎么理解 | 平面三条怎么死 |
|------|----------------|----------------|
| 原版 spatial | 不管指令，画面偏右就左转 | Ep1/3 成功（碰巧该往左） |
| alias 改名 | 指令 left → 一直按左转（B/CCW15） | 在卧室里连左转 |
| **subgoal 拆语义** | 指令 left 先别用，只按画面拧 | **左右交替，同样出不去** |

两种修法打的是同一处，死法相反：一个转过头，一个拧反了。原版那条「只往左修」在这个场景里是有用的偏差，拆掉以后没有替代的「出卧室」策略。

## 下一步（若还做这条线）

不要再加更长的「别因为指令而转」。已经听懂了。缺的是：

1. **出卧室优先于居中**：正前方是走廊就前进。侧面开口（衣帽间、小房间）不当主路、不当路口。
2. **真正禁交替**：TURN 和 FORWARD 不要打包；连续两拍转向方向反了就视为违规。
3. **到点仍要 STOP**：本轮 5 条都没主动停，和 alias 的 D 一样，到点判定是另一件事，subgoal 段落盖不住。

## 补充：ep8–15 成对对照

换了三种新几何之后，**subgoal 优于 spatial**：SR 0.25 vs 0.00，OS 0.63 vs 0.38，平均 NE 4.45 vs 6.92。8 条里 **每一条 NE 都不差于 spatial**。

| Ep | 场景 | spatial | subgoal | ΔNE |
|----|------|---------|---------|-----|
| 8 | 吧台大厅，*wait at the far end of the bar* | 失败 8.02m，**F50 一次不转** | **成功 0.66m** | **−7.36** |
| 9 | 同起点，椅子→台阶→门 | 失败 8.02m，F50 | **成功 1.29m** | **−6.73** |
| 10 | 拱门大厅，穿过客厅 | OS=1，4.33m | OS=1，3.16m | −1.17 |
| 11 | 同起点，*wait the archway* | OS=1，4.55m | OS=1，4.39m，主动 STOP | −0.17 |
| 12 | 同起点，*stop in the archway* | OS=1，4.39m，主动 STOP | OS=1，4.14m，主动 STOP | −0.25 |
| 13 | 餐桌→厨房水槽 | 7.50m，开局 L11 | 6.90m | −0.60 |
| 14 | 同起点，指令含 left/right | **11.79m**，开局 L11 | 8.83m | −2.95 |
| 15 | 同起点，*turn right* 进厨房 | 6.79m | 6.27m | −0.52 |

### 为什么这批 subgoal 能赢（三块几何分开说）

先记住居中规则在干什么：看画面里哪边「更满」。一边是墙、一边是空地，就认为朝向偏墙那一侧，往空地转。这条规则**不管空地后面是走廊、吧台还是衣帽间**。

#### 1. 吧台大厅（Ep8、9）——赢在开局转了一下

同一起点 `x8F5xyUWy9e`，测地线 10.45m。左边石墙，右边是吧台/水池空地，目标在房间另一头。

Spatial 第一步把这当成「已经对准」：

> Ep8 step 0：*left wall (textured stone) and right side (bar counter) are symmetrically framed … path is clear* → `MOVE_FORWARD, MOVE_FORWARD`

之后 **50 步全是前进、一次没转**（轨迹 `F50 S`）。走了 12.5m，终点还剩 **8.02m**，Oracle=0：航向一开始就偏，一直在错误方向上走。Ep9 同一画面同一套动作，同样 8.02m。

Subgoal 第一步把同一画面读成「左墙太大、该往右转」：

> Ep8 step 0：*left wall dominates the frame (~60% width), right side shows open space with bar counter … TURN_RIGHT*  
> Ep9 step 0：*left wall ~60% … right side has open pool area … TURN_RIGHT*

轨迹是 `R F L F R F …` 再长直走。Ep8 停在 **0.66m（成功）**，Ep9 **1.29m（成功）**。两边都没主动 STOP，是 50 步掐停时人已经在 3m 圈里。

和 ep1–3 卧室对比（同一句话、两种空地）：

| | 画面 | subgoal 怎么说 | 空地后面是什么 | 结果 |
|--|------|----------------|----------------|------|
| 卧室 Ep1 step 6 | 左墙满、右边空 | *right side open → TURN_RIGHT* | 衣帽间 | 拧进侧间，失败 8.73m |
| 吧台 Ep8 step 0 | 左墙满、右边空 | *right side shows open space with bar → TURN_RIGHT* | 通往吧台的大厅 | 对准目标，成功 0.66m |

不是 subgoal 换了一套更聪明的规则，是 **「往更空的一侧转」碰巧对准了真正该去的空地**。Spatial 把「左墙+右吧台」看成对称走廊，连转都不转。

#### 2. 拱门大厅（Ep10–12）——两边半斤八两，不是 subgoal 赢出来的

同一起点，测地线 7.11m，指令都是走到对面拱门停下。双方 **Oracle 都是 1**（轨迹进过 3m 圈），最终 NE 都在 3.2–4.6m，**成功判定都是 0**。

主动 STOP 的依据都是「看见拱门了」：

> Spatial Ep12 step 46：*doorway fills the central portion of the frame … reached the intended stopping location* → STOP，NE=**4.39m**  
> Subgoal Ep11 step 46：*archway … fully visible; instruction says wait at the archway, which is now reached* → STOP，NE=**4.39m**  
> Subgoal Ep12 step 45：*doorway directly ahead and within reach* → STOP，NE=**4.14m**

成功半径是 3m。画面里拱门很大，人还在 4m 外。这是 ep1–5 里 Ep2「远看沙发/推拉门就停」的同一问题，**subgoal 的路口段落不管 STOP**，所以这里没有质变，只是略近十几厘米到一米。

#### 3. 厨房（Ep13–15）——没赢成功，只是少空转

同一起点（餐桌旁，测地线 12.04m）。两边都失败。差别在开局转哪边。

Spatial 第一步认为「偏右、该连左转」：

> Ep13/14 step 0：*entire left side is a blank wall … far right edge shows a narrow vertical structure … two consecutive left turns*

接着 **连续 11 次 TURN_LEFT**（165°）。Ep14 指令是 *Move to the far left corner of the table*，开局左转和指令方向一致，但转过了头，最终 **11.79m**（比测地线还差）。

Subgoal 第一步认为「偏左、该右转」，并写明不是在执行指令：

> Ep13 step 0：*almost entirely wall on left, open space visible only on far right edge … turn right twice. Not yet at any instruction subgoal.*  
> Ep14 step 0：*need to TURN_RIGHT to center … not yet at any instruction subgoal*

Ep14 指令明明说 far **left**，它仍按画面右转。这正好说明 *image only / not yet* 在这批生效了：没有把指令 left 焊成连按 TURN_LEFT。Ep14 NE 从 11.79 降到 **8.83**（少走丢约 3m），13/15 也略近，但三条仍失败、没进 3m 圈。

#### 小结

| 几何 | spatial 开局 | subgoal 开局 | 谁赢 |
|------|--------------|--------------|------|
| 吧台：空地 = 目标方向 | 以为居中，F50 | 往空地转 | **subgoal 成功** |
| 拱门：长直走 + 看见就停 | 看见拱门 STOP，~4.4m | 同上 | 平手（都失败） |
| 厨房：面墙 | 连左转 165° | 按画面右转、不跟指令 left | subgoal 少亏，仍失败 |
| （对照）卧室：空地 = 衣帽间 | 当门框，往走廊左转 | 往空地转 | **spatial 成功** |

### 两批合在一起

| 批次 | spatial SR / NE | subgoal SR / NE |
|------|-----------------|-----------------|
| ep1–5（卧室侧间 + 楼梯） | **0.40** / 4.75m | 0.00 / 7.90m |
| ep8–15（大厅 + 拱门 + 厨房） | 0.00 / 6.92m | **0.25** / 4.45m |

subgoal 不是全面更好，是 **对「开敞空间需要先转一下对准空地」有用，对「侧向小开口不该当成路」有害**。下一步仍应写明侧面衣帽间不当主路；大厅这种样本值得保留作正例。拱门 STOP 过早两边都要修。
