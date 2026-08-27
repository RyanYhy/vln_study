# VLN：零样本 VLM 视觉语言导航（提示词工程）

基于 **Habitat + R2R-VLNCE** 的 VLM API 导航实验框架。用视觉语言模型逐步决策，研究 **Prompt Engineering**（空间对齐、历史帧、costmap、子目标等）。

代码原型来自同级目录 `lq_nav`；本仓库在其上扩展多条实验变体。

## 快速开始

```bash
cd .
cp .env.example .env          # 填入 API_KEY / API_URL / API_MODEL
set -a && source .env && set +a

# 跑 baseline（示例：只跑 episode 1）
python src/eval_baseline.py --episode_ids 1 --max_episodes 1
```

依赖见 `requirements.txt`；还需本地安装 Habitat / habitat-lab，并准备好 `data/` 下的 MP3D 场景与 R2R-CE 数据。

## 目录结构

```
vln/
├── api/                 # 各实验策略（Prompt + API）
├── src/                 # 评估入口 eval_<exp_id>.py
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

| 实验 ID | 入口 | 策略 | 说明 |
|---------|------|------|------|
| `baseline` | `src/eval_baseline.py` | `api/baseline.py` | 单帧 RGB + 动作历史 |
| `spatial_cn` | `src/eval_spatial_cn.py` | `api/spatial_cn.py` | 中文空间对齐 / 子目标 |
| `history` | `src/eval_history.py` | `api/history.py` | 历史 RGB 帧 |
| `costmap` | `src/eval_costmap.py` | `api/costmap.py` | 局部可通行图 |
| `gpt` | `src/eval_gpt.py` | `api/gpt.py` | 换模型对照 |
| `legacy_streamvln` | `src/eval_legacy.py` | `api/baseline.py` | 旧入口（不推荐新实验） |

更完整的对照表、指标快照与命令示例见 **[docs/EXPERIMENTS.md](docs/EXPERIMENTS.md)**。  
论文推荐见 **[docs/VLN_Prompt_Engineering_Papers.md](docs/VLN_Prompt_Engineering_Papers.md)**。

## API 配置

密钥通过环境变量读取，**不要写进代码**：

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
