# v1_subinstruction：加上 History 之后，passed 仍不往前走

- **跑次**：`topics/v1_subinstruction/results/2026-09-23_1405_history`
- **命令**：`python topics/v1_subinstruction/run.py --episode_ids 1,8,17 --tag history`
- **模型**：qwen3-vl-plus；成功半径 3 m；最多 50 步
- **改了什么**：进度提示词增加 `[History]`。每步 `observe` 写一句场景事实，下一步带上。`last_passed_number` 的规则没变。走路的 `_spatial_body` 没变
- **对照**：Ep1 对 `2026-09-23_0012_v1`；Ep8、Ep17 对 `2026-09-23_1300_ep4-18`

## 结论

**导航指标没有实质改善。进度标记也没有改善：三条的 `last_passed_number` 全程是 0。**

History 写进了提示词，句子里有时已经出现「门 / 走廊不再在画面里」。这个句子没有推动 passed。Ep17 的进度层不再把开局窗标成已走过，但走路层当步就 STOP，人和上次一样停在起点。

## 三条对照

| Ep | 上一跑 | **这次** | passed | 结束 |
|----|--------|----------|--------|------|
| 1 卧室 | 失败 NE 8.45 m，passed 0/4 | **失败 NE 8.45 m** | 0/4，25 次都是 0 | 50 步掐停。动作序列从第 22 步起和上一跑不同，终点距离相同 |
| 8 吧台 | 成功 NE 1.37 m，SPL 0.89，passed 0/2 | **成功 NE 1.15 m，SPL 0.91** | 0/2，25 次都是 0 | 仍是 50 步掐停时人在 3 m 圈里。前进 46、右转 4 |
| 17 台球室窗 | 失败 NE 8.61 m，进度返回 1，系统 STOP，没走路 | **失败 NE 8.61 m** | 0/1 | 进度返回 0，走路被调用，走路模型自己 STOP。一步没走 |

三台合计：上一组 SR 0.33、Oracle 0.33、平均 NE 约 6.14 m。这次 SR 0.33、Oracle 0.33、平均 NE 6.07 m。成功的仍只有 Ep8，而且 passed 没参与。

## History 写了什么，数字有没有跟

Ep1 从 step 6 起，`observe` 多次写明更早的走廊、门口、双扇木门已经不在画面里，人在衣帽间里看挂着的白衣服。step 6 的进度提示词里，`[History]` 已经有 step 0、2、4 的句子。`candidate` 仍是 0。第 1 段 `Exit the bedroom` 没有被标成 passed。

同几步的 `observe` 后半句仍写 “this is the first view” / “no prior view”，和提示词里已经列出的 History 矛盾。模型把当前画面描述出来了，没有用它去改数字。

Ep8 前 30 多步的 `observe` 反复写 “has not yet moved forward” / “no prior views”，同时动作已经在前进。step 36 以后才写成更早的走廊、泳池、长吧台不在画面里。即便如此，25 次候选值全是 0。结束时 NE 1.15 m，名单仍是 0/2。

Ep17 step 0 的 `observe` 写窗在眼前，并写 nothing is yet behind。`last_passed_number` 是 0，这次没有系统 STOP。走路 reason 写窗在画面中央、和 instruction 一致，所以 STOP。早停从进度层挪到了走路层。

## 这刀测到了什么

1. **把「身后」写成文字，不会自动变成 passed。** Ep1 的门已经在 history 里消失，数字仍是 0。
2. **成功仍不经过进度层。** Ep8 比上一跑近了 0.2 m，passed 仍是 0。
3. **Ep17 的进度误判被这次压住了，整条 episode 没有变好。** 走路模型看见窗就停，和 spatial 在这条上的停法相同。
