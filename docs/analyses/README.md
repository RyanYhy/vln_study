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
