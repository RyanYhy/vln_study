# v1_subinstruction：名单抽出来了，卧室三条还是没出门

- **跑次**：`topics/v1_subinstruction/results/2026-09-23_0012_v1`
- **命令**：`python topics/v1_subinstruction/run.py --episode_ids 1,2,3 --tag v1`
- **对照**：`eval_spatial` ep1–3（`2026-08-31_1914_ep1-5`）；`eval_spatial_stages` ep1–3（`2026-09-01_0106_stages_v1_ep1-3`）；`eval_spatial_subgoal` ep1–3（`2103`）
- **改动**：开局纯文本抽 sub-instruction（原文连续片段 + nouns）；每步先看图把已走过前缀只增不减，再按 `eval_spatial` 居中再前进走路。前缀盖住全部项则跳过走路、直接 STOP。任一段对不上原文则整份作废，该条退回 `eval_spatial`
- **模型**：qwen3-vl-plus；git `b29a295`；n=3（episode 1, 2, 3）；成功半径 3 m；最多 50 步
- **几何**：三条同一起点/终点，场景 `zsNo4HB9uLZ`，测地线 7.96 m，只换指令。`api_failures=0`。视频按 `save_video=true` 写了

## 结论（先说）

**Ep1、Ep3 的抽取和进度调用都按设计工作了，路没有走出去。** 两份名单是原文连续片段，进度调用 25 次全部 `last_passed_number=0` 且被接受，从未系统 STOP。人在走出约 1.75 m 前进之后只剩左右转，50 步掐停，终点距离 8.45 m，Oracle=0。这和 `eval_spatial_stages` / `eval_spatial_subgoal` 是同一处死法：开局看见走廊，随后把衣帽间开口当成要居中的路，拧在里面。名单一直停在「下一项是出门」，没有把居中规则从衣帽间拉开。

**Ep2 没有测到进度标记。** 模型把 instruction 里的双空格 `walk  into` 收成 `walk into`，并给该段加了句号。核对失败，整份名单作废，全程按 `eval_spatial` 走。这一次 spatial 复跑也失败（NE 8.58 m，Oracle=0），比 2026-08-31 那次 spatial 的 Ep2（NE 4.36 m，远看就停）更远。n=1，不能当成「退回基线一定更差」。

这版相对 spatial 的 Ep1、Ep3（成功，NE 0.83 m / 2.47 m）是退步，和 stages 同形。小样本，只说明这刀在卧室三条上没有超过基线。

## 总指标（Ep1–3）

| | SR | SPL | Oracle | 平均 NE | 怎么结束 |
|--|----|-----|--------|---------|----------|
| eval_spatial | **0.67**（Ep1、3） | — | 0.67 | ~2.55 m | Ep2 主动早停；Ep1 被 50 步掐停但已在圈内 |
| eval_spatial_subgoal | 0.00 | 0.00 | 0.00 | 8.73 m | 侧间拧死 |
| eval_spatial_stages | 0.00 | 0.00 | 0.00 | 8.13 m | 锁在第 1 段，`arrived=0` |
| **v1_subinstruction** | **0.00** | **0.00** | **0.00** | **8.49 m** | 三条都是 51 步系统掐停；没有一次「最后一项已走过」的 STOP |

Oracle = SR = 0：三条全程没进过 3 m 圈。最终 NE 都大于测地线 7.96 m，人比开局离目标更远。

## 抽取（纯文本，无图）

| Ep | 结果 | 段数 | 名单 |
|----|------|------|------|
| 1 | 采用 | 4 | Exit the bedroom / and turn left / Walk straight passing the gray couch / and stop near the rug |
| 2 | **整份作废，退回 spatial** | 0 | 模型写出 4 段，第 3 段不是原文 |
| 3 | 采用 | 4 | Go out of the room you're in. / Turn left. / Go poast the dining room and into the living room. / Wait right by the coffee table. |

Ep1、Ep3 的 span 和 nouns 都在原文里，顺序对，拼写保留了 Ep3 的 `poast`。段与段之间可以空出句号，代码只要求从左到右能 `find` 到。

Ep2 原文是 `Pass the dining table and walk  into the living room…`（`walk` 和 `into` 之间两个空格）。模型写成 `walk into`，并在 television 后加了句号。`coerce_subinstructions` 在这一段返回空列表，前面两段、最后一段即使能对上也不保留。进度调用因此一次都没发出。

Ep2 模型那 4 段里，有几段含两个动词（turn the corner **and** walk…）。这一版代码不检查「一段一个动作」，只检查连续原文。这次没走到那一步，因为空格已经整份作废。

## 进度标记

Ep1、Ep3 各 25 次看图进度调用。候选值全是 0，全部 `accepted=true`，没有一次被「只能增加、不能跳、不能超过名单长度」拒掉。`passed` 从 0 到结束都是 0。`between` 全程是「还没有已走过，下一项是第 1 段出门」。

进度模型的 0 和画面一致：人没出门。它没有把衣帽间误标成已经走过「Exit the bedroom」。指针不动是这次的事实，不是解析 JSON 失败。

最后一项已走过才会跳过走路。这次没发生。三条的最后一个 `STOP` 都是评测循环 50 步掐停。

## 逐条

| Ep | spatial | subgoal | stages | **v1** | F / L / R | 名单 |
|----|---------|---------|--------|--------|-----------|------|
| 1 | 成功 0.83 m | 失败 8.73 m | 失败 8.71 m | **失败 8.45 m** | 7 / 20 / 23 | 4 段，passed 始终 0/4 |
| 2 | 失败 4.36 m | 失败 8.73 m | 失败 7.08 m | **失败 8.58 m** | 19 / 22 / 9 | fallback，没有进度调用 |
| 3 | 成功 2.47 m | 失败 8.73 m | 失败 8.61 m | **失败 8.45 m** | 7 / 20 / 23 | 4 段，passed 始终 0/4 |

Ep1 和 Ep3 的最终距离是同一个数（8.4476 m）。两条都是先 `F×6 R×5 F`，之后只有转向。平移停在同一步，所以终点距离相同。左右换向各 12 次：单次调用里往往是同向两下，下一次调用再换边，prompt 里「禁止左右交替」跨调用挡不住。

压缩轨迹：

```
ep1 FAIL  F6 R5 F  L/R 交替到掐停     passed 0/4
ep2 FAIL  F6 R5 F  L×10 之后又前进     fallback，按 spatial 走
ep3 FAIL  F6 R5 F  L/R 交替到掐停     passed 0/4
```

开局三条都读对了走廊。Ep1 step 0 的走路理由：门口在画面中央，再前进。step 6 起理由改成衣帽间：左墙和挂着的衣服占满画面，要右转去对准「出口」。之后理由在「偏左就右转 / 偏右就左转」之间循环，`passed` 标签一直是 `[passed 0/4 was 0]`。

Ep2 在同样的前 12 个动作之后没有锁死成纯转向。step 32 起理由写成已经在走廊、玻璃门在前方，后面还有前进。最终仍没进 3 m 圈。这条没有 sub-instruction 列表，失败不能记到进度标记上。

## 这刀测到了什么

1. **原文核对会因一个空格整条退回。** Ep2 的语义拆分大体可读，但双空格被模型收掉，进度层整个没上场。
2. **进度调用可以稳定输出 0，并且这次没有误加。** 和 stages 的 `arrived=0` 同类：语言名单在，视觉上「这一段已经在身后」没有出现。
3. **名单贴在居中再前进旁边，没有改掉衣帽间拧死。** 走路 prompt 仍是「往更空的一侧转」。下一项一直是出门时，衣帽间开口仍然是画面里最像路的东西。
4. **Ep1、Ep3 相对 spatial 变差，不是评测口径变了。** 同一场景、同一模型、成功半径仍是 3 m。spatial 那两次成功（Ep1 圈内被掐停、Ep3 近景 STOP）这版都没再现。

## 下一步

先不要加局部规划器，也不要改 `eval_spatial`。若还改这一版，优先只动已经看到的两处：抽取对空格是否仍要求逐字（Ep2 整份作废）；走路仍用居中规则时，已走过前缀停在 0 能不能避免再次把衣帽间当走廊。换一批 episode 之前，这两条在 1 和 3 上还没分开。
