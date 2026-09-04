# eval_spatial_stages：ep8–18 拆阶段挡住了近窗 STOP，没有挡住走错路

- **跑次**：`topics/eval_spatial_stages/results/2026-09-01_0119_stages_v1_ep8-18`
- **对照**：`eval_spatial` ep8–15（`2134`）+ ep16–18（`2238`）；`eval_spatial_subgoal` ep8–15（`2121`）；`eval_spatial_stop` ep10–18（`2355`）；本 topic 卧室 [`2026-09-01_eval_spatial_stages_ep1-3.md`](2026-09-01_eval_spatial_stages_ep1-3.md)
- **改动**：同 stages v1（开局纯文本解析；看图只喂当前阶段；`arrived` 才 +1）
- **模型**：qwen3-vl-plus；n=1；11 条（8–18）

## 结论（先说）

**SR 仍是 0。** Oracle=0.27，全部来自拱门三条（走过 3m 圈又离开）。没有一次主动 STOP，11 条都是 50 步掐停。

和卧室三条合在一起看，第 1 刀做成了两件相反的事：

1. **台球室不再 0m 停。** spatial / stop 的 Ep16/17 看见开局窗就 STOP；本轮 until 是「先掉头 / 先进入台球室」，窗不是当前 stop_cue，所以没停。这正是拆阶段想验证的。
2. **挡完早停之后，路更差。** Ep16 变成 **R50** 原地转（NE 仍 8.61m）；Ep17/18 走到 **10.17m**（比测地线 8.61m 还远，人离开目标）。spatial 的 Ep18 是成功 1.66m。

大厅吧台 **Ep8 仍是 F50、NE=8.02m**，和 spatial 同形；subgoal 那两条是成功的。阶段列表没有触发「往空地转」。

`arrived` 在 11 条里只出现 **2 次**（Ep10 第 4 步、Ep18 第 16 步）。其余 9 条锁死第 1 段。阶段注入经常等于没注入。

## 总指标

| | n | SR | Oracle | 平均 NE |
|--|---|----|--------|---------|
| spatial ep8–15 | 8 | 0.00 | 0.38 | 6.92m |
| subgoal ep8–15 | 8 | **0.25** | 0.63 | **4.45m** |
| stop ep10–18 | 9 | 0.11 | 0.33 | 6.68m |
| spatial ep16–18 | 3 | **0.33**（Ep18） | 0.33 | 6.29m |
| **stages ep8–18** | **11** | **0.00** | **0.27** | **7.78m** |

重叠 8–15（8 条）上 stages 平均 NE 约 7.08m，不如 subgoal（4.45m），和 spatial（6.92m）持平或略差。重叠 16–18 上比 spatial 差一截（stages 三条都失败且两条走远）。

## 逐条对照

| Ep | 场景 | spatial | subgoal | stop | **stages** | 轨迹要点 | 阶段 |
|----|------|---------|---------|------|------------|----------|------|
| 8 | 吧台大厅 | 8.02 F50 | **成功 0.66** | — | **8.02 F50** | 一次不转 | 1/3 未推进 |
| 9 | 同起点，椅→门 | 8.02 F50 | **成功 1.29** | — | 4.25 | 开局略转，仍 OS=0 | 1/5 未推进 |
| 10 | 拱门 | 4.33 OS=1 | 3.16 OS=1 | **成功 2.98** | 4.78 OS=1 | F41 后才转 | 第 4 步 arrived→2/4，其后停住 |
| 11 | 拱门 *wait archway* | 4.55 OS=1 | 4.39 OS=1 | 4.59 OS=1 | 4.64 OS=1 | F47 R3 | 1/2 未推进 |
| 12 | 拱门 *stop in archway* | 4.39 F46 S | 4.14 OS=1 | 4.39 F46 S | 4.41 OS=1 | 开局 R，后半乱转 | 1/2 未推进，没 STOP |
| 13 | 餐桌→厨房 | 7.50 | 6.90 | 8.76 | 9.82 | 开局 R3 再长走 | 1/4 未推进 |
| 14 | 同起点，含 left/right | 11.79 L11 | 8.83 | 8.40 | 8.99 | 开局 R4（没跟指令 left） | 1/5 未推进 |
| 15 | *turn right* 进厨房 | 6.79 | 6.27 | 5.28 | **11.70** | 开局 R 后走丢 | 1/4 未推进 |
| 16 | 台球室掉头→窗 | 8.61 L2 **早停** | — | 8.61 **第一步 STOP** | 8.61 **R50** | 没早停，原地转满 | 1/3 未推进 |
| 17 | 对面花园窗 | 8.61 **第一步 STOP** | — | 8.61 **第一步 STOP** | **10.17** | 离开起点，OS=0 | 1/3 未推进 |
| 18 | 过台球桌→电视 | **成功 1.66** | — | 8.55 拧死 | **10.17** | 右转离开窗后走偏 | 第 16 步 arrived→2/3 |

```
ep8  F50 S
ep9  F7 L F4 R2 F12 L F23 S
ep10 F41 R F3 R F4 S
ep11 F47 R3 S
ep12 R F20 R F R4 F R6 F16 S
ep13 R3 F4 R F17 …
ep14 R4 F3 R F13 …
ep15 R2 F2 R F11 R F23 …
ep16 R50 S
ep17 R3 F R2 L … F12 S
ep18 R3 F R3 F … F13 S
```

## 解析质量（无图，全部 fallback=false）

语言清单大多能读。出问题的是 **until 写得模型永远判不成**，以及 **第一段假定人还不在那个房间**。

| Ep | 第 1 段 until | 问题 |
|----|----------------|------|
| 8 | *reach the middle of the room* | 太糊；开局「看起来居中」就 F50，middle 永不 arrived |
| 9 | *moved forward exactly one meter* | 画面无法量 1m；5 段计划全锁在第 1 段 |
| 16 | *turned around completely* | 15°×12 才够 180°；模型用居中右转代替掉头，转完一圈仍写 not yet |
| 17 | *enter the billiard room* | 人已经在台球室里对着窗。无图解析不知道，底层去「找入口」 |
| 11/12 | 走向对面拱门 / 门口在正前方 | 合理，但 until 要「到门口/进拱门」才 arrived；远看很大也不肯切到 STOP 段 |
| 10 | *enter the living room* | 唯一较早 arrived（走 1m 就宣告进入客厅，偏早，和 Ep19 同类） |
| 18 | *pool table visible on the left* | 第 16 步 arrived，until 写成「看见」不是「走过」 |

Ep14 解析把 *far left corner of the table* 的 then_heading 写成 **turn right once**（指令这段是去桌角，右转是下一段门口）。开局 R4 是居中对墙，不是执行 then_heading。

## 四块几何

### 1. 吧台大厅（Ep8、9）——stages 没有复现 subgoal 的开局右转

同一起点，左边石墙、右边吧台空地。spatial 把画面判成已居中 → F50。subgoal 往空地转 → 成功。

本轮 Ep8 step 0 看见了右侧空地，仍前进：

> *slightly biased to the left … right side shows open pool area and bench, but the central path ahead is still visible and walkable … one MOVE_FORWARD is acceptable*

当前阶段是 *middle of the room*，不是「对准吧台」。居中规则允许「偏一点也前进」，于是和 spatial 一样 F50、NE=**8.02m**。

Ep9 指令已被解析成 5 个路点（1m / 椅子 / 台阶 / 边桌 / 门），但 until 是 *exactly one meter*。走了 46 次前进仍标 continue。NE 从 spatial 的 8.02 降到 **4.25**（略近），Oracle 仍 0，远不如 subgoal 的 1.29m 成功。

### 2. 拱门（Ep10–12）——早停被推迟，到点仍没有

三条 Oracle 都是 1，最终 NE 4.4–4.8m，和 spatial / stop 同一量级。成功半径 3m，人进过圈又走出。

差别在 STOP：spatial/stop 的 Ep12 是 `F46 S` 主动停在 4.39m。本轮 **没有一次 STOP**。Ep12 最后仍在 stage 1/2：

> *doorway … directly ahead but still distant; still approaching — until condition not yet satisfied*

stop_cue（进拱门再停）在第 2 段，第 1 段 until 过严 → 永远切不到 STOP 段。非最终段又禁止 STOP。结果是：早停是压住了，50 步在圈外掐停。

Ep10 是本批唯二 `arrived` 之一：step 4 写已经进入客厅（走了约 1m）。之后锁在 2/4 *past the living room … entrance under the balcony*，再没推进。偏早 arrived 没有变成成功。

### 3. 厨房（Ep13–15）——开局右转对墙，第 1 段过不去

和 stop 那批一样开局 R2–R4（面墙 → 往空处转），没有 spatial Ep13/14 的 L11。NE 没有因此变好：13 到 **9.82**，15 到 **11.70**（比测地线 12.04 还差一截，走反了）。until 分别是「餐桌在左侧并已经经过」「到桌子左角」「走过桌子」——画面里对墙时这些都不成立，于是一直 continue，阶段等于没换。

### 4. 台球室（Ep16–18）——第 1 刀真正测到的对照

设计上这三条最该赢：开局窗很大，原文要去对面或电视。

**早停确实没了。** 11 条里 0 次主动 STOP。Ep16/17 不再复制 spatial/stop 的 0m 结束。

**Ep16 换成原地转。** 第 1 段 until=*turned around completely*，then_heading=*turn around once*。底层每步用居中规则右转（窗在右 = 偏左 = TURN_RIGHT），50 步全是右转 = 750°， pot 上转了两圈多。step 0 和 step 24 理由几乎一样：

> *need to turn right to center on path; current until is 'turned around completely', not yet satisfied*

掉头从未被判完成，后面「过台球桌 / 停在窗边」从未加载。NE=8.61m = 测地线，人还在起点转。

**Ep17 解析假定人还在房间外。** 第 1 段 *enter the billiard room*。step 0 已经面对花园窗，模型写 *no doorway or billiard room visible yet*，往右转去「找入口」。走到 NE=**10.17m**，比站着不动更差。无图解析不知道「已经在房间里、对面才是目标窗」。

**Ep18** spatial 成功 1.66m（终点词是电视，开局窗对不上）。本轮第 16 步看见台球桌在左侧 → arrived 到 2/3，随后仍走偏到 10.17m。阶段推进了一次，航向已经错了。

## 失败机制（相对卧室三条）

| 机制 | ep1–3 | ep8–18 |
|------|-------|--------|
| 解析 JSON 失败 | 无 | 无 |
| arrived=0，锁死第 1 段 | 三条全是 | 11 条里 9 条 |
| 侧间当门口 | 主因 | 本批不是 |
| until 无法在画面上验证（1m / 完全掉头 / 房间正中） | — | Ep8、9、16 |
| 无图第 1 段与开局位姿矛盾（已在房内） | — | Ep17 |
| 非最终段禁止 STOP → 拱门走过圈也不停 | 未走到 | Ep10–12 |
| 挡掉错误地标 STOP | 未走到 | **Ep16/17 做到了**，被 R50 / 走远替代 |
| 开局居中 F50 | — | Ep8 原样复现 |

## 和「第 1 刀是否可行」

ep8–18 补上了 ep1–3 测不到的两件事：

- **短指令能挡住开局窗。** 这是正向信号，说明 stop_cue 隔离有效。
- **挡住之后必须有可执行的第 1 段。** 「完全掉头」「进入已经在里面的房间」「正好一米」都会让 `arrived` 永不触发，底层退回居中启发式，于是 R50 / F50 / 走去 10m。

大厅 Ep8 说明：只换当前阶段文本、不改「轻微偏了也可以前进」，subgoal 那种救命的开局右转不会出现。

所以第 1 刀在这批上的结论不是「拆阶段没用」，是 **解析列表质量 ≠ 阶段指针会动 ≠ 航向会对该走的开口**。三件里目前只稳定做成了第一件。

## 建议

1. **until 必须是画面谓词，不要计量。** 禁止 *exactly one meter* / *turned around completely* / *middle of the room*。掉头写成「身后/侧面的窗或家具转到画面里」或单独用动作计数（12×15°）而不是 VLM 自报。
2. **解析加一句：不要输出「进入 X」除非指令表明人还在 X 外面。** Ep17 这种「已在台球室」应直接从「去对面的窗」起。
3. **until 与 then_heading 拆段**（ep1–3 已写）：Ep16 把掉头完成和右转绑在一起，转了 50 次也不肯 arrived。
4. **最终段之前允许「近景 STOP」的例外没有意义；拱门要把 STOP 段的 until 放宽到「拱门占画面下部且地面很短」**，否则 OS=1 永远变不成 SR。
5. 样本上：卧室侧间、吧台 F50、台球室近窗是三条不同轴。改 until 可执行性后再跑 **8、9、16、17、18**；不要用 11 条平均 SR 判断拆阶段。
