# probes/

单项判断的离线诊断，不是导航跑次。

- 代码进仓库；`*/results/` 不进（见 `vln/.gitignore`）
- 结论写 `vln/docs/analyses/`，不进 `vln_research/复现/zeroshot_vlm_vln/results.md` 的版本表
- 不改 `vln/topics/` 下任何 topic

当前：

| 目录 | 问题 |
|---|---|
| [free_space/](free_space/) | 哪种深度呈现能让模型更准地判断近处能不能走 |
