# 实验对照与结果索引

> **新结构（推荐）**：一个研究方向 = `topics/<id>/`（`policy.py` + `run.py` + `results/<run_id>/`）。  
> **旧结构（兼容）**：策略 `api/<id>.py`、入口 `src/eval_<id>.py`、结果 `results/val_unseen/<id>/`。

## 0. Topic 布局（新）

| Topic | 入口 | 改 Prompt | 结果路径 |
|-------|------|-----------|----------|
| `baseline` | `topics/baseline/run.py` | `topics/baseline/policy.py` | `topics/baseline/results/<run_id>/` |
| `spatial_cn` | `topics/spatial_cn/run.py` | `topics/spatial_cn/policy.py` | `topics/spatial_cn/results/<run_id>/` |
| `eval_spatial` | `topics/eval_spatial/run.py` | `topics/eval_spatial/policy.py` | `topics/eval_spatial/results/<run_id>/` |
| `eval_spatial_alias` | `topics/eval_spatial_alias/run.py` | `topics/eval_spatial_alias/policy.py` | `topics/eval_spatial_alias/results/<run_id>/` |
| `eval_spatial_subgoal` | `topics/eval_spatial_subgoal/run.py` | `topics/eval_spatial_subgoal/policy.py` | `topics/eval_spatial_subgoal/results/<run_id>/` |
| `eval_spatial_stop` | `topics/eval_spatial_stop/run.py` | `topics/eval_spatial_stop/policy.py` | `topics/eval_spatial_stop/results/<run_id>/` |
| `eval_spatial_stages` | `topics/eval_spatial_stages/run.py` | `topics/eval_spatial_stages/policy.py` | `topics/eval_spatial_stages/results/<run_id>/` |
| `eval_spatial_commit_stop` | `topics/eval_spatial_commit_stop/run.py` | `topics/eval_spatial_commit_stop/policy.py` | `topics/eval_spatial_commit_stop/results/<run_id>/` |
| `v1_subinstruction` | `topics/v1_subinstruction/run.py` | `topics/v1_subinstruction/policy.py` | `topics/v1_subinstruction/results/<run_id>/` |
| `v2_delegation` | `topics/v2_delegation/run.py` | 走路正文仍是 `topics/new_baseline/policy.py`；Planner 在 `planner_text.py` | `topics/v2_delegation/results/<run_id>/` |
| `v2-1_next_motion` | `topics/v2-1_next_motion/run.py` | 同上，执行字段改为 `next_motion`。当前动作预算是 `leg.py` 的 `ACTION_BUDGET = 100`，`resume.py` 从这里读取。2026-11 的 fifty 跑次是 50 步，结果目录保留；要重跑 50 步，把 `ACTION_BUDGET` 改回 50 | `topics/v2-1_next_motion/results/<run_id>/` |
| `v2-2_four_view` | `topics/v2-2_four_view/run.py` | 同上。`look_around` 取四向图后才能选 90°、180°、-90°；前视 STOP 先用四向图确认 | `topics/v2-2_four_view/results/<run_id>/` |
| `v2-2-2` | `topics/v2-2-2/run.py` | 相对 v2-2：去掉 STOP 二次确认；取消四向图解锁 90/180/-90；`turn_around` 仅当原指令含掉头用语且整集一次 | `topics/v2-2-2/results/<run_id>/` |
| `v2-2-2_escape` | `topics/v2-2-2_escape/run.py` | 相对 v2-2-2：`blocked_forward` 进唯一 escape phase（±60° 图 → left\|right → 转 60°+前进 1）；冷却 5 步、每集最多 5 次 | `topics/v2-2-2_escape/results/<run_id>/` |
| `v2-3_place_sentence` | `topics/v2-3_place_sentence/run.py` | 低层只看地点句；原始指令按阶段推进；平常最多 4 张当前阶段前视；最后阶段的 STOP 复核才附上已结束阶段。评测循环 70 步 | `topics/v2-3_place_sentence/results/<run_id>/` |

每次运行自动生成 `run_id`（时间戳 + 可选 `--tag`），**不会覆盖**历史跑次。

输出结构（`--output_tier standard`，默认）：

```text
topics/spatial_cn/results/2026-08-28_1646_v1/
  meta.json           # 命令、模型、git commit
  summary.json        # 批次 SR/SPL/NE
  episodes.jsonl      # 每 episode 一行指标
  episodes/<scene>_<ep>/
    steps/step_012/
      frame.jpg       # 可视化（每步）
      turn/           # API 步：审计包（prompt + manifest + inputs + response）
```

```bash
python topics/spatial_cn/run.py --episode_ids 1 --max_episodes 1 --tag v1
python topics/eval_spatial/run.py --episode_ids 1 --max_episodes 1 --tag v1
python topics/eval_spatial_stop/run.py --episode_range 1 5 --tag stop_v1
python topics/eval_spatial_stages/run.py --episode_ids 1,2,3 --tag stages_v1
python topics/eval_spatial_commit_stop/run.py --episode_ids 10,11,12 --tag commit_stop_arch
python topics/v1_subinstruction/run.py --episode_ids 1,2,3 --tag v1
python topics/eval_spatial_alias/run.py --episode_ids 1,2,3,4,5 --tag lexical_b   # 动作输出 A-D
# 默认会写 navigation.mp4；关掉：加 --no-save_video
python topics/baseline/run.py --episode_ids 1 --output_tier minimal   # 只写指标
```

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

先配置密钥（只需一次）：

```bash
cp .env.example .env   # 编辑填入 API_KEY 等
```

之后直接跑（脚本会自动读 `.env`，不必每次 `source`）：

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
- `--episode_ids`：如 `1,3,7` 或 `1-10`
- `--episode_range 1 10`：闭区间，等价于 `--episode_ids 1-10`
- `--max_episodes` / `--repeat`
- `--api_max_actions`：单次 API 返回最多执行几个动作

## 4. 相关文档

- 项目入口：[README.md](../README.md)
- 论文与方向：[VLN_Prompt_Engineering_Papers.md](VLN_Prompt_Engineering_Papers.md)
- 跑次分析笔记：[analyses/](analyses/)（读完 `results/` 之后的结论，不和原始数据混放）
