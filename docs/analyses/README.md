# 实验分析笔记

跑次原始数据在 `topics/<id>/results/<run_id>/`。  
这里只放**读完数据之后的结论**：指标解读、失败机制、对 prompt 的建议。

对着屏幕讲的看板入口：[展板.md](展板.md)（点链接或 `Ctrl+P` 搜 `canvas`）。

命名：`YYYY-MM-DD_<topic>_<run_id或标签>.md`

| 日期 | 文件 | Topic | 跑次 | 一句话 |
|------|------|-------|------|--------|
| 2026-11-19 | [2026-11-19_v2-2-2_escape_stuck_escape.md](2026-11-19_v2-2-2_escape_stuck_escape.md) | v2-2-2_escape | `2026-11-19_1145_stuck_escape` | 4 条探针 SR 0.75；仅 ep7 触发 escape 一次，拧开后仍 Planner STOP（NE 5.24）；另三条成功未用 escape |
| 2026-11-19 | [2026-11-18_v2_vs_v2-1_vs_v2-2_fifty.md](2026-11-18_v2_vs_v2-1_vs_v2-2_fifty.md) · [对照 HTML](2026-11-18_v2_vs_v2-1_vs_v2-2_compare.html) | v2 / v2-1 / v2-2 | fifty / fifty_100（50/50） | 100 步 SR 0.14→0.16；max_steps 下降，墙钟约 3× |
| 2026-11-16 | [2026-11-16_probe_free_space_offline1.md](2026-11-16_probe_free_space_offline1.md) | probe_free_space | `2026-11-16_2014_offline1` | 20 step 离线：rgb_depth 最好；rgb_map 误判能走升到 0.35；等用户选闭环变体 |
| 2026-11-13 | [2026-11-13_v2-2_fifty_what_to_change.md](2026-11-13_v2-2_fifty_what_to_change.md) | v2-2_four_view | `2026-11-09_1335_fifty` | 先补近处能不能走；v2-3 先不改成拓扑或深度 |
| 2026-11-13 | [2026-11-13_v2_delegation_vs_v2-1_v2-2.md](2026-11-13_v2_delegation_vs_v2-1_v2-2.md) | v2_delegation / v2-1 / v2-2 | 合同对照 | `image_side` 换成 `next_motion`；v2-2 再加四向图、90/180/-90 和 STOP 复核 |
| 2026-11-13 | [2026-11-13_v2-2_four_view_fifty.md](2026-11-13_v2-2_four_view_fifty.md) | v2-2_four_view | `2026-11-09_1335_fifty` | 同一 50 条 SR 0.10、Oracle 0.12、NE 8.11；转向占一半动作 |
| 2026-11-08 | [2026-11-08_v2-3_place_sentence_ep7.md](2026-11-08_v2-3_place_sentence_ep7.md) | v2-3_place_sentence | `2026-11-08_1744_ep7` | 停在阶段 1，顶住后仍向前，70 步，NE 8.02 m |
| 2026-11-08 | [2026-11-08_v2-2_four_view_ep7.md](2026-11-08_v2-2_four_view_ep7.md) | v2-2_four_view | `2026-11-07_1303_ep115_127` | 追加 ep7：Planner 在吧台近端 STOP，NE 3.80 m，没进 3 m |
| 2026-11-07 | [2026-11-07_v2-2_four_view_ep115_127.md](2026-11-07_v2-2_four_view_ep115_127.md) | v2-2_four_view | `2026-11-07_1303_ep115_127` | 新合同：127 SR 1、NE 2.64 m；115 到过 2.73 m，系统 STOP 时 3.31 m |
| 2026-11-06 | [2026-11-06_v2-2_four_view_ep115.md](2026-11-06_v2-2_four_view_ep115.md) | v2-2_four_view | `2026-11-06_1833_ep127` | 115 与 127 同目录：开局 turn_around 出衣柜，最近 4.88 m，停在 5.32 m，SR 0 |
| 2026-11-06 | [2026-11-06_v2-2_four_view_ep127.md](2026-11-06_v2-2_four_view_ep127.md) | v2-2_four_view | `2026-11-06_1833_ep127` | 开局 turn_around 对着后视图的门；最近 2.36 m，停在 3.49 m，SR 0、OSR 1 |
| 2026-11-06 | [2026-11-06_v2-1_next_motion_ep121.md](2026-11-06_v2-1_next_motion_ep121.md) | v2-1_next_motion | `2026-11-06_1628_ep121` | 只跑 121：next_motion 为 forward 后走进拱门，NE 0.61 m |
| 2026-11-06 | [2026-11-06_v2_delegation_fifty.md](2026-11-06_v2_delegation_fifty.md) | v2_delegation | `2026-11-05_2154_fifty` | 同一 50 条 SR 14%、OSR 14%、NE 7.58；baseline 为 12%、18%、8.80 |
| 2026-11-05 | [2026-11-05_v2_delegation_ep1_side.md](2026-11-05_v2_delegation_ep1_side.md) | v2_delegation | `2026-11-05_2131_ep1_side` | 左侧开口由程序转 30°；本条 Planner STOP，NE 2.05 m |
| 2026-11-05 | [2026-11-05_v2_delegation_ep1_heading.md](2026-11-05_v2_delegation_ep1_heading.md) | v2_delegation | `2026-11-05_2102_ep1_heading` | 转向只报 15° 次数；第一次不再把对齐左转当成指令转向；本条系统 STOP，NE 6.14 m |
| 2026-11-05 | [2026-11-05_v2_delegation_ep1.md](2026-11-05_v2_delegation_ep1.md) | v2_delegation | `2026-11-05_1800_ep1` | episode 1 单条试跑：Planner 在第 46 步 STOP，NE 1.34 m，SR 1；不是 50 条对照 |
| 2026-08-31 | [2026-08-31_eval_spatial_ep1-5.md](2026-08-31_eval_spatial_ep1-5.md) | eval_spatial | `1914` + `2134` + `2238_ep16-20` | 居中≠到点；大厅 F50；拱门/近窗早停；台球室 0m 停 |
| 2026-08-31 | [2026-08-31_eval_spatial_alias_semantic_confusion.md](2026-08-31_eval_spatial_alias_semantic_confusion.md) | eval_spatial_alias | `2026-08-31_2016_semantic_confusion_comparison2_ep1-5` | A/B/C/D 仍解不开指令 turn left 串义；5 条全失败，无人出 D |
| 2026-08-31 | [2026-08-31_eval_spatial_subgoal_v1.md](2026-08-31_eval_spatial_subgoal_v1.md) | eval_spatial_subgoal | `2103` ep1–5 + `2121` ep8–15 | 卧室侧间拧死；大厅/吧台反而比 spatial 强 |
| 2026-08-31 | [2026-08-31_eval_spatial_stop_v1.md](2026-08-31_eval_spatial_stop_v1.md) | eval_spatial_stop | `2350_ep1-3` + `2355_ep10-18` | 近景标签会写；窗/拱门仍早停；SR 没超过 spatial |
| 2026-09-01 | [2026-09-01_eval_spatial_stages_ep1-3.md](2026-09-01_eval_spatial_stages_ep1-3.md) | eval_spatial_stages | `2026-09-01_0106_stages_v1_ep1-3` | 解析对了但 arrived=0；侧间拧死，SR 0，和 subgoal 同形 |
| 2026-09-01 | [2026-09-01_eval_spatial_stages_ep8-18.md](2026-09-01_eval_spatial_stages_ep8-18.md) | eval_spatial_stages | `2026-09-01_0119_stages_v1_ep8-18` | 近窗不再 0m 停；换成 R50/走远；Ep8 仍 F50；arrived 几乎不动 |
| 2026-09-16 | [2026-09-16_eval_spatial_commit_stop_arch.md](2026-09-16_eval_spatial_commit_stop_arch.md) | eval_spatial_commit_stop | `2026-09-16_1413_commit_stop_arch` | 能主动 commit+STOP；三条都估成 1.5m/6F；Ep10/11 停短 |
| 2026-09-23 | [2026-09-23_v1_subinstruction_ep1-3.md](2026-09-23_v1_subinstruction_ep1-3.md) | v1_subinstruction | `2026-09-23_0012_v1` | 卧室三条 SR 0；Ep1/3 名单合法但 passed 始终 0，衣帽间拧死；Ep2 双空格对不上，整份退回 spatial |
| 2026-09-23 | [2026-09-23_v1_subinstruction_ep4-18.md](2026-09-23_v1_subinstruction_ep4-18.md) | v1_subinstruction | `2026-09-23_1300_ep4-18` | 9 条 SR 0.11（仅 Ep8 掐停进圈）；8 条 passed 始终 0；Ep17 一段整句，开局系统 STOP |
| 2026-09-23 | [2026-09-23_v1_subinstruction_split_and_passed.md](2026-09-23_v1_subinstruction_split_and_passed.md) | v1_subinstruction | `0012_v1` + `1300_ep4-18` | 12 条的开局名单原文和每步 last_passed_number；只有 Ep17 离开 0 |
| 2026-09-23 | [2026-09-23_v1_subinstruction_progress_why_zero.md](2026-09-23_v1_subinstruction_progress_why_zero.md) | v1_subinstruction | 同上，对照 stages 与 Open-Nav | 进度问「是否已在身后」，但只给当前前视；stages 的这一帧到达也是 0；Open-Nav 靠历史摘要写身后 |
| 2026-09-23 | [2026-09-23_v1_subinstruction_history_ep1-8-17.md](2026-09-23_v1_subinstruction_history_ep1-8-17.md) | v1_subinstruction | `2026-09-23_1405_history` | History 写进了提示词，passed 仍全是 0；Ep8 仍掐停成功；Ep17 早停改由走路模型发出 |
| 2026-09-23 | [2026-09-23_v1_subinstruction_history_observes.md](2026-09-23_v1_subinstruction_history_observes.md) | v1_subinstruction | `2026-09-23_1405_history` | Ep1/8/17 每步 observe 原文；Ep1 从 step 6 起写门已不在画面里 |
