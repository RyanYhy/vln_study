# New Baseline

从 `topics/eval_spatial` 复制，`policy.py` 保持完全一致，沿用英文空间对齐提示词与共享评测流程。

默认选取 `val_unseen` 的前 50 组导航任务，每组三条 instruction 只取第一条：
`1, 4, 7, 10, ..., 145, 148`，共 50 个 episode。
已核对原始数据：episode 1–150 每组三条的场景、起点、初始朝向和终点相同。
这些任务分布在 8 个室内场景中；共享 evaluator 按场景分组执行，不保证 episode 编号递增。

## 运行

在已安装 Habitat 依赖的 Python 环境中运行：

```bash
cd .
python topics/new_baseline/run.py --tag first_instruction_50
```

结果保存至 `topics/new_baseline/results/<run_id>/`。默认采用 v2：每步独立 RGB 与执行记录，每次调用完整请求、输入图片、回复与解析结果；默认不生成视频或拼接 frame。结束后自动生成 HTML 报告到 `reports/`。
其他设置沿用 `eval_spatial`：单次 API 最多执行 2 个动作，动作历史长度为 10，执行 50 步后系统强制 STOP。

localhost 查看器：`python3 -m tools.experiment_viewer serve`，打开 `http://localhost:8765`。已有跑次只读生成报告：`python3 -m tools.experiment_viewer build --topic new_baseline`。完整格式、插件接口和检查方法见 [`tools/experiment_viewer/README.md`](../../tools/experiment_viewer/README.md)。

`--save_video` 显式导出视频，`--no-report` 跳过报告。续跑旧格式时加 `--record_format legacy`；v2 不匹配旧跑次，因此不会混写历史目录。仅指标输出 `--output_tier minimal` 只适用于 legacy。

## 中断续跑与补跑

默认开启自动续跑。中断后再次运行同一条命令即可：

```bash
python topics/new_baseline/run.py --tag first_instruction_50
```

入口会寻找相同 tag、episode 选择、模型和策略配置的最新结果目录：

- 已完整结束且无 API 错误的 episode 跳过，即使导航指标 `success=0`。
- 未运行、执行中断、API 重试耗尽或回复没有有效动作的 episode 补跑。
- 中断的 episode 从起点重新开始；不恢复到中断前的某一步。
- 重跑前旧图片、调用与指标等移至该跑次的 `attempts/`，保留供对照。
- 每条结束后立即更新检查点与累计 `summary.json`；重跑结果替换该 episode 的当前结果，不重复计入指标。
- 全部完成后重复命令只提示已完成，不再调用模型。

强制重跑某些 episode，包括正常结束但导航失败的条目：

```bash
python topics/new_baseline/run.py --tag first_instruction_50 --rerun_episode_ids 4,7
```

精确指定续跑目录（其他参数保持与原跑次一致）：

```bash
python topics/new_baseline/run.py --output_path topics/new_baseline/results/<原run_id>
```

开始一批全新的评测：

```bash
python topics/new_baseline/run.py --tag first_instruction_50 --no-resume
```

更换 tag 或模型、episode、策略配置会建立新跑次。旧版本生成的匹配目录也可续跑。

## 自选 episode

显式传入 `--episode_ids` 或 `--episode_range` 可替换默认选择：

```bash
python topics/new_baseline/run.py --episode_ids 1 --tag ep1
python topics/new_baseline/run.py --episode_ids 2,5,8 --tag second_instruction_3
```

与共享 evaluator 一致，显式选择 episode 时，`--max_episodes` 不截断选择列表。
默认的完整 50 个编号会写入跑次的 `meta.json`，实际 instruction 写入 `episodes.jsonl` 和每轮 prompt。
