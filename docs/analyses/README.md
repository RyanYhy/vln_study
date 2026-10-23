# 实验分析笔记

跑次原始数据在 `topics/<id>/results/<run_id>/`。  
这里只放**读完数据之后的结论**：指标解读、失败机制、对 prompt 的建议。

对着屏幕讲的看板入口：[展板.md](展板.md)（点链接或 `Ctrl+P` 搜 `canvas`）。

命名：`YYYY-MM-DD_<topic>_<run_id或标签>.md`

| 日期 | 文件 | Topic | 跑次 | 一句话 |
|------|------|-------|------|--------|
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
