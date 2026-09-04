# eval_spatial vs eval_spatial_alias：指令 “turn left” 会不会和动作名串义

- **对照**：`topics/eval_spatial/results/2026-08-31_1914_ep1-5`（动作名 TURN_LEFT / TURN_RIGHT）
- **本轮**：`topics/eval_spatial_alias/results/2026-08-31_2016_semantic_confusion_comparison2_ep1-5`
- **本轮改动**：输出改为 `A/B/C/D`（A=前进，B=左转 15°，C=右转 15°，D=停止）。指令原文不改。空间规则仍用英文 *turn left / turn right*，动作说明仍写 `B: turn left 15 degrees`
- **上一轮**（`2026-08-31_1940_semantic_confusion_comparison`）用的是 CCW15/CW15，结论方向相同，本文件以 A/B/C/D 这一轮为准
- **模型**：qwen3-vl-plus；ep1–5；每条 n=1

## 结论（先说）

**不支持「输出动作名叫 TURN_LEFT 所以和指令撞词」。** 输出改成与 left 无关的 A/B/C/D 之后，5 条全失败（SR 0.40→0.00），关键条 Ep1（*Exit the bedroom and turn left*）仍从 0.83m 掉到 9.76m，左转 10 次变成 22 次。

模型 JSON 里已经在出 `B` 而不是 `TURN_LEFT`，解析没有问题。Reason 里照样写 *turning left 15 degrees*，并把指令的 *to the left per instruction* 当成持续往左修的理由。串义在英文语义层，不在输出 token 上。

A/B/C/D 还带来两个副作用：5 条都没有主动 D（停止），全靠 50 步掐停；楼梯 Ep4 出现连续 B↔C 对打，原版 Rule 2 更弱。

## 总指标

| | SR | SPL | Oracle | 平均 NE |
|--|----|-----|--------|---------|
| eval_spatial（TURN_LEFT） | 0.40 | 0.38 | 0.40 | 4.75m |
| alias 上一轮（CCW15） | 0.20 | 0.20 | 0.20 | 8.80m |
| **本轮 alias（A/B/C/D）** | **0.00** | **0.00** | **0.00** | **8.73m** |

Oracle 仍等于 SR：失败条全程没进 3m 圈。

## 逐条对照

| Ep | 指令含转向词 | spatial | 本轮 A/B/C/D | ΔNE | Δ左转 |
|----|--------------|---------|--------------|-----|--------|
| 1 | **turn left** | 成功 0.83m，L=10 R=0 | **失败 9.76m**，L=22 R=0 | +8.93m | +12 |
| 2 | 无（Turn the corner） | 失败 4.36m，L=7 R=0，35 步误 STOP | 失败 6.24m，L=15 R=0，51 步 | +1.88m | +8 |
| 3 | **Turn left** | 成功 2.47m，L=8 R=0，主动 STOP | **失败 5.73m**，L=14 R=0，51 步 | +3.26m | +6 |
| 4 | 无 | 失败 10.78m | 失败 10.98m | +0.21m | 0（R 5→10） |
| 5 | **turn to the right** | 失败 5.31m，L=11 R=9 | 失败 10.91m，L=17 R=8 | +5.60m | L+6 |

轨迹（本轮，F/L/R 已从 A/B/C 还原）：

```
ep1 FAIL  F L F L F L F L … L22  夹在卧室/门口打转，从未右转
ep2 FAIL  F4 L F L F18 L3 …     无 turn left 仍狂左转；走满 50 步没 D
ep3 FAIL  F L F L F14 然后 L7 贴墙，再 F15「远处客厅」  原版/CCW15 都成功
ep4 FAIL  … L4 R2 L2 R2 L2 R2 L7 …  明确左右交替
ep5 FAIL  上楼梯后 L11，后期 L R 交错
```

## 猜想对不上的地方

**1. 输出 token 已经不含 left。**  
本轮 raw JSON 是 `["B","A"]`，不是 `TURN_LEFT`。若撞的是动作名这个词，Ep1 应好转。实际左转更多、人还在卧室里找门。

**2. 没有 *turn left* 的 Ep2 同样更差。**  
指令只有 *Turn the corner*。spatial 7 次左、本轮 15 次左、0 次右。左转来自空间规则（右侧墙近 → biased right → B），不是指令抢了动作名。

**3. 同样写着 Turn left 的 Ep3，原版和 CCW15 都成功，A/B/C/D 反而失败。**  
失败形态是：对着走廊尽头的双开门连走（F14），贴墙空转 L7，再对着「远处客厅」F15，没有在茶几旁出 D。这不是 TURN_LEFT 撞词，更像字母动作难用 + 到点判定消失。

**4. 原版 Ep1/2/3 全部 R=0**，与指令里有没有 turn left 无关。

## 真正还在的串义（英文层）

指令里的 *turn left* 和按钮 B 不是一回事，模型却当成一回事。

- **指令**：出卧室门口时拐一次弯，然后直走去沙发。这是路线上的一个步骤，做完就结束。
- **B**：每次只转 15°，是微调朝向的按钮，可能连按很多次，和「到路口再拐」不是同一步。

实验把按钮从 `TURN_LEFT` 改成 `B`，是怕模型看见两个都叫 turn left 就混。结果模型心里仍用英文想「指令说往左 → 所以按左转」，再把这个想法翻译成输出 `B`。字母只换了外壳，中间那步推理没拆开。

证据是 Ep1 已经很晚了（step 37、41），人还在卧室里，reason 仍拿指令当「现在就该往左」的理由：

> *To align toward the exit (which lies ahead and to the left per instruction), a left turn is needed first.*

正确理解应是：先出卧室，到走廊分岔再拐一次。它理解成：指令写了 left，所以现在就要左转（按 B）。于是在卧室里连按 B，转回房间而不是走出去。

上一轮叫 CCW15 时，贴墙还会写 *instruction requires turning left, continuing CCW15*——同一件事，只是按钮从 B 换成了 CCW15。

## 本轮多出来的两个问题

**没有人出 D。** 5 条全是 51 步系统 STOP。spatial 的 Ep2/3、CCW15 的 Ep2/3 都会主动停。`D` 不像 STOP/HALT 那么像「到了」，到点判定被改名打掉。Ep2 本轮反而走得更远（6.24m vs 原版误停在 4.36m），但仍未进 3m，且没有停。

**楼梯上 B/C 对打。** Ep4 从 step 18 起 `C C`（画面模糊），随后 L2 R2 重复 3 轮。Rule 2 写的是 *Alternating B and C is prohibited*，字母比 left/right 更不好记，禁交替没生效。

## 若还想验证「指令转向 vs 电机转向」

两轮改名（CCW15 和 A/B/C/D）验证的都是「输出 token 叫什么」，答案已经清楚：叫什么都不是主因。下一步应动英文，而不是再换字母：

1. 改指令，去掉 turn left/right，目标几何不变（如 *after leaving the bedroom, go toward the gray couch / coffee table*）。
2. Prompt 写明：instruction 的 turn 是路口子目标，到了才做一次；日常居中用 B/C，禁止用 instruction 的转向词当持续旋转理由。
3. 若继续用字母，D 改回更像停止的词，或明示 `D = stop now`；楼梯规则不要只靠 B/C 字母禁交替。
