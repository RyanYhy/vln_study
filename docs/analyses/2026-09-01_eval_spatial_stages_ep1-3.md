# eval_spatial_stages：拆阶段之后，卧室三条还是出不去

- **跑次**：`topics/eval_spatial_stages/results/2026-09-01_0106_stages_v1_ep1-3`
- **对照**：`eval_spatial` ep1–5 的 1–3（`1914`）；`eval_spatial_stop` `2350_ep1-3`；`eval_spatial_subgoal` `2103`
- **改动**：step 0 纯文本解析 instruction → 阶段列表；看图只喂当前阶段 + 下一阶段预告；`stage_event=arrived` 才把指针 +1
- **模型**：qwen3-vl-plus；n=1；成功半径 3m；最多 50 步
- **几何**：三条同一起点/终点 `zsNo4HB9uLZ`，测地线 7.96m，只换指令

## 结论（先说）

**解析做成了，路没走出去。** 三份阶段列表都是合法 JSON、没有 fallback；Ep1/3 的「出门 → 左转一次 → 去客厅地标」拆得对。但 **`arrived` 全程 0 次**，三条都锁在第 1 段（出卧室门口），50 步掐停，Oracle=0。

这和 `eval_spatial_subgoal` 是同一处死法：开局能看见走廊，几步后把右侧衣帽间开口当成要居中的路，左右拧死。阶段文本把目标写成 *bedroom doorway*，并没有让模型分清「走廊门」和「侧间」。第 1 刀在这组成对样本上**没有**超过 spatial（Ep1/3 成功），也没有超过 stop（Ep1 仍成功）。

## 总指标（Ep1–3）

| | SR | SPL | Oracle | 平均 NE |
|--|----|-----|--------|---------|
| eval_spatial | **0.67**（Ep1、3） | — | 0.67 | ~2.55m |
| eval_spatial_stop | 0.33（仅 Ep1） | — | 0.33 | 3.61m |
| eval_spatial_subgoal | 0.00 | 0.00 | 0.00 | 8.73m |
| **eval_spatial_stages** | **0.00** | **0.00** | **0.00** | **8.13m** |

三条都是 51 步系统 STOP，没有一次主动 STOP。阶段指针从未离开 index 0。

## 解析本身（纯文本，无图）

| Ep | 段数 | 第 1 段 until / then_heading | 后面几段 |
|----|------|------------------------------|----------|
| 1 | 3 | 到卧室门口 / **左转一次** | 过灰沙发 → 地毯近景 STOP（写明不是沙发） |
| 2 | 5 | 出卧室进走廊 / **右转一次** | 走廊拐角左转 → 过餐桌 → 电视 → 推拉门旁椅子 |
| 3 | 4 | 出当前房间门口 / **左转一次** | 餐厅在右侧走过 → 进客厅 → 茶几 STOP |

Ep1、3 的语言拆分符合原文（*Exit … turn left* / *Go out … Turn left*）。stop_cue 也写了「不是沙发 / 不是别的桌子」，这正是设计想要的。

**Ep2 解析多造了方向。** 原文只有 *Turn the corner*，没有 left/right。模型写成第 1 段 `then_heading: turn right once`，第 2 段再 `turn left once`。后面轨迹 **L=0、R=19**，和这条幻觉同向。

非最终段的 stop_cue 都被代码清成空，fallback=false。解析 API 不是失败点。

## 逐条

| Ep | spatial | stop | subgoal | **stages** | F/L/R | 阶段 |
|----|---------|------|---------|------------|-------|------|
| 1 | 成功 0.83m，只左转 | 成功 0.16m | 失败 8.73m | **失败 8.71m** | 8/17/25 | 1/3 从未推进 |
| 2 | 失败 4.36m，早停 | 失败 6.05m | 失败 8.73m | **失败 7.08m** | 31/0/19 | 1/5 从未推进 |
| 3 | 成功 2.47m | 失败 4.62m | 失败 8.73m | **失败 8.61m** | 10/17/23 | 1/4 从未推进 |

压缩轨迹：

```
ep1 FAIL  F4 R L F R L R L R3 …     先走 1m，再进侧间左右拧
ep2 FAIL  F5 R3 F R F R4 … F10 S    零左转，反复往右拧再往前
ep3 FAIL  F5 R L F R L …            和 ep1 同构的 R/L 交替
```

Ep1 转向换向 26 次（连续转向里），Ep3 27 次。prompt 仍禁止左右交替，夹着 FORWARD 或「纠正过冲」就绕过去了。

## 阶段指针为什么不动

设计上只有 `stage_event=arrived` 才 +1。三条合计约 145 次看图 API，**arrived=0**。

开局其实读对了走廊。Ep1 step 0：

> *Viewpoint is roughly centered on the hallway path; distant wooden double doors (bedroom doorway) visible ahead but not yet reached* → `MOVE_FORWARD`，`continue`

前 4 步都是前进。step 4 画面变成「左墙满、右边空 + 衣服」：

> *left wall dominates frame, right side shows open space and hanging clothes; need to turn right to center on the path toward the bedroom doorway*

之后 until 一直是 *bedroom doorway not yet visible*。人已经拧进衣帽间，门口从画面里消失，`continue` 变成正确的口头禅：第 1 段确实没完成，但完成它的动作（对准侧向开口）在把人带离走廊。

**until 写「门口」+ 居中规则「往更空的一侧转」= 侧间开口是视觉上最像门口的东西。** 阶段文本没有禁止把衣帽间当主路。这和 subgoal 分析里 Ep1–3 的表是同一行。

Ep2 多一层：`then_heading` 是右转，until 是出门。模型在 step 41 写出自己已经进走廊，却仍标 `continue`，因为 prompt 要求「先做完 then_heading 再 arrived」：

> *we are already in the hallway … To satisfy arrived, we must perform the one-shot turn now. But rule says: output that turn this step and set arrived only after that turn is done. … stage_event remains continue*

until 和 then_heading 绑在同一段，造成「到了也不能 arrived、不 arrived 就不转下一段」的环。50 步结束时仍在 stage 1/5。

## 第 1 刀在这批上测到了什么

测到的是「短局部指令能否替代整段原文」。答案：**语言层可以，几何层不能。**

| 设计想挡的 | 这 3 条里实际发生了吗 |
|------------|------------------------|
| 指令 turn left 被当成连转 | 没有。Ep1/3 的左转是居中，不是执行 then_heading；也从未 arrived 所以没执行过「左转一次」 |
| 看见后续地标就 STOP | 没有机会。人没出卧室，沙发/地毯/茶几从未成为当前 stop_cue |
| 提前宣告子目标完成（Ep19 类） | 相反：until 过严，**永不 arrived** |
| 侧间 vs 走廊 | **没挡**，和 subgoal 一样翻车 |

所以这 3 条**不能**用来判断「拆阶段对台球室近窗 / 拱门早停有没有用」——那些机制根本没被走到。卧室出门是第 1 刀的压力测试，结果是负的。

spatial 在同一几何上 Ep1/3 成功，靠的是「只往左转、把走廊摆中间」，不是更好的阶段语义。stages 把当前目标说成 doorway 之后，居中更积极地去找开口，侧间受益。

## 对下一步的建议

1. **不要用 Ep1–3 的总 SR 否定拆阶段。** 解析质量已经够用；缺的是「正前方走廊优先于侧面开口」。这和分层正交，可以写进第 1 段 until（*the hallway door ahead, not a closet/wardrobe opening to the side*），或加一条底层规则。
2. **until 和 then_heading 拆成两段。** 现在「到门口且左转完才 arrived」会卡住。出门 = 一段；到门口后的一次转向 = 下一段。
3. **Ep2 解析禁止发明 left/right。** *Turn the corner* 不要变成 turn right。可在解析 prompt 写：指令没写左右就 `then_heading: go straight` / `follow the corridor`。
4. **下一刀样本不要只跑卧室。** 大厅 Ep8–9、台球室 Ep16–18 才测得了「当前阶段挡住错误地标」。卧室三条若还跑，应先加「侧面衣帽间不当门口」，否则会重复 subgoal。
5. 若 arrived 仍然为 0，阶段注入等于没注入——看图模型一直在执行同一句 until，和把原文缩成一句没有差别。
