# 实验对照与结果索引

> 规整后统一使用 **实验 ID** 命名：策略 `api/<id>.py`、入口 `src/eval_<id>.py`、结果 `results/val_unseen/<id>/`。

## 1. 命名对照（旧 → 新）

| 实验 ID | 原策略 / 脚本 | 原结果目录 |
|---------|----------------|------------|
| `baseline` | `ApiVLNPolicy.py` + `eval_test.py` | `eval_test` |
| `spatial_cn` | `ApiVLNPolicy_cn.py` + `eval_test_subgoal.py` | `subgoal` |
| `history` | `*_history` | `history` |
| `costmap` | `*_costmap` | `costmap` |
| `gpt` | `*_gpt` | `eval_test_gpt` |
| `legacy_streamvln` | `eval.py` | `streamvln` |
| `archive_汇总` | — | `汇总`（仅归档） |

## 2. 当前指标快照（`val_unseen`）

来自各目录 `summary.json`（小样本，仅作趋势参考）：

| 实验 ID | n | SR | SPL | NE |
|---------|---|----|-----|-----|
| `gpt` | 7 | 0.429 | 0.385 | 4.92 |
| `spatial_cn` | 6 | 0.167 | 0.167 | 6.01 |
| `costmap` | 4 | 0.000 | 0.000 | 8.19 |
| `baseline` | 1 | 0.000 | 0.000 | 5.05 |
| `history` | 1 | 0.000 | 0.000 | 8.02 |
| `legacy_streamvln` | — | （无 summary.json） | — | — |
| `archive_汇总/1` | 15 | 0.000 | 0.000 | 7.89 |

原始逐步日志在：`results/val_unseen/<id>/episodes/<scene>_<ep>/run_*/`（含 `rgb.jpg` / `prompt.txt` / `response.json` / 视频）。

## 3. 怎么跑

先配置密钥：

```bash
cp .env.example .env   # 编辑填入 API_KEY 等
set -a && source .env && set +a
```

```bash
# baseline
python src/eval_baseline.py --episode_ids 1 --max_episodes 1

# 中文空间对齐 / 子目标
python src/eval_spatial_cn.py --episode_ids 1 --max_episodes 1

# 历史帧
python src/eval_history.py --episode_ids 1 --max_episodes 1

# costmap
python src/eval_costmap.py --episode_ids 1 --max_episodes 1

# GPT 对照（可按需覆盖 URL/模型）
python src/eval_gpt.py --episode_ids 1 --max_episodes 1

# 旧入口（不推荐）
python src/eval_legacy.py
```

常用参数：

- `--output_path`：默认已是 `./results/val_unseen/<exp_id>`
- `--episode_ids`：如 `1,3,7`
- `--max_episodes` / `--repeat`
- `--api_max_actions`：单次 API 返回最多执行几个动作

## 4. 探索性实验

| 路径 | 内容 |
|------|------|
| `experiments/more_view/` | 多视角采样相关结果 |
| `experiments/photo_deal/` | 图像区域标注工具与样例 |
| `experiments/photo_deal/script/annotate_region.py` | 标注脚本 |

## 5. 相关文档

- 项目入口：[README.md](../README.md)
- 论文与方向：[VLN_Prompt_Engineering_Papers.md](VLN_Prompt_Engineering_Papers.md)
