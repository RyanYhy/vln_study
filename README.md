# VLN：零样本 VLM 视觉语言导航（提示词工程）

基于 **Habitat + R2R-VLNCE** 的 VLM API 导航实验框架。用视觉语言模型逐步决策，研究 **Prompt Engineering**（空间对齐、历史帧、costmap、子目标等）。

代码原型来自同级目录 `lq_nav`；本仓库在其上扩展多条实验变体。

## 快速开始

```bash
cd .

# 首次：复制并编辑 .env，填入 API_KEY（只需一次）
cp .env.example .env

# 之后直接跑即可（脚本会自动读取 .env，不用 source）

# 推荐：topic 目录（每次 run 带时间戳，不覆盖）
python topics/spatial_cn/run.py --episode_ids 1 --max_episodes 1 --tag v1
python topics/eval_spatial/run.py --episode_ids 1 --max_episodes 1 --tag v1
python topics/baseline/run.py --episode_ids 1 --max_episodes 1

# 旧入口（仍可用）
python src/eval_baseline.py --episode_ids 1 --max_episodes 1
```

依赖见 `requirements.txt`；还需本地安装 Habitat / habitat-lab，并准备好 `data/` 下的 MP3D 场景与 R2R-CE 数据。

## 目录结构

```
vln/
├── topics/              # 研究方向（policy + run + results/）
│   ├── baseline/
│   ├── spatial_cn/
│   ├── eval_spatial/
│   ├── eval_spatial_alias/
│   ├── eval_spatial_subgoal/
│   └── eval_spatial_stop/
├── api/                 # 旧策略（兼容；新实验请用 topics/）
├── src/
│   ├── evaluator.py     # 共享 Habitat 循环 + ModelTurn 审计输出
│   ├── model_turn.py
│   └── policy_base.py
├── config/              # Habitat 配置
├── scripts/             # 键盘操控、API 单测、可视化
├── experiments/         # 探索性小实验（多视角、图像标注）
├── results/val_unseen/  # 按实验 ID 存放结果
├── assets/              # 字体、截帧等资源
├── docs/                # 论文笔记与实验索引
├── .env.example         # API 配置模板
└── README.md
```

## 实验一览

| 实验 ID | 新入口（推荐） | 旧入口 | 说明 |
|---------|----------------|--------|------|
| `baseline` | `topics/baseline/run.py` | `src/eval_baseline.py` | 单帧 RGB + 动作历史 |
| `spatial_cn` | `topics/spatial_cn/run.py` | `src/eval_spatial_cn.py` | 中文空间对齐 |
| `eval_spatial` | `topics/eval_spatial/run.py` | — | 英文空间对齐（与 spatial_cn 同规则） |
| `eval_spatial_alias` | `topics/eval_spatial_alias/run.py` | — | 英文空间对齐，动作输出改为 A–D |
| `eval_spatial_subgoal` | `topics/eval_spatial_subgoal/run.py` | — | 指令转向=路口子目标（基于 eval_spatial） |
| `eval_spatial_stop` | `topics/eval_spatial_stop/run.py` | — | 近景才 STOP（基于 eval_spatial） |
| `eval_spatial_commit_stop` | `topics/eval_spatial_commit_stop/run.py` | — | 快到时估剩余动作，盲执行后 STOP |
| `history` | — | `src/eval_history.py` | 历史 RGB 帧 |
| `costmap` | — | `src/eval_costmap.py` | 局部可通行图 |
| `gpt` | — | `src/eval_gpt.py` | 换模型对照 |
| `legacy_streamvln` | — | `src/eval_legacy.py` | 旧入口 |

更完整的对照表、指标快照与命令示例见 **[docs/EXPERIMENTS.md](docs/EXPERIMENTS.md)**。  
论文推荐见 **[docs/VLN_Prompt_Engineering_Papers.md](docs/VLN_Prompt_Engineering_Papers.md)**。

## API 配置

在项目根目录维护 `.env`（已 gitignore，不会上传）。评测脚本启动时会自动加载，无需每次 `source`。

- `API_URL`
- `API_KEY`
- `API_MODEL`

也可在命令行覆盖：`--api_key ... --api_url ... --api_model ...`。

## 工具脚本

```bash
python scripts/keyboard_ctrl.py   # 人控仿真
python scripts/view_episode.py    # 浏览 episode，截图存 assets/view_episode_frames
python scripts/test_api.py        # 单帧 API 冒烟测试
python scripts/check_data.py      # 数据检查
```
