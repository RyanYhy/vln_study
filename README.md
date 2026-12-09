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
├── topics/              # 每个实验一套 policy + run + results/
│   ├── baseline/        # 以及 spatial_cn、eval_spatial 及其 alias / subgoal / stop / stages / commit_stop
│   ├── new_baseline/    # 当前 50 条对照基线
│   ├── v1_subinstruction/
│   ├── v2_delegation/   # 以及 v2-1_next_motion、v2-2_four_view、v2-2-2、v2-2-2_escape、v2-3_place_sentence
│   ├── manual_prompt/
│   └── step_budget_test/
├── probes/              # 离线诊断，不出 SR
├── tools/               # 记录格式与 HTML 报告
├── reports/             # 生成的 HTML 报告（不上传）
├── api/                 # 旧策略。新实验用 topics/
├── src/                 # 共享评测循环。src/eval_*.py 是旧入口，仍可用
├── config/              # Habitat 配置
├── scripts/             # 键盘操控、API 单测、可视化
├── results/val_unseen/  # 旧入口的结果（不上传）
├── assets/              # 字体、截帧等资源
├── docs/                # 实验索引与跑次分析
├── .env.example         # API 配置模板
└── README.md
```

科研笔记在旁边的 `vln_research/`，不在本仓库里。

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

## 三个查看与交互工具

以下命令均在项目根目录 `` 执行。需要 Habitat 的工具使用原来能运行仿真的 Python 环境。

| 工具 | 用途 | 入口与详细说明 |
|---|---|---|
| 实验 HTML 查看器 | 从已有结果生成报告，选择实验、跑次和 episode，逐步回放与查看指标 | [查看器 README](tools/experiment_viewer/README.md)；默认端口 8765 |
| Manual Prompt 网页 | 实时编辑 instruction、完整 prompt、动作历史和输入图片 | [Manual Prompt README](topics/manual_prompt/README.md)；下例使用端口 8766 |
| Habitat episode 查看器 | 在仿真窗口用键盘探索 episode、查看 instruction、保存 RGB 截图 | [脚本工具 README](scripts/README.md)；使用桌面窗口 |

### 1. 查看已有实验的 HTML 报告

```bash
cd .
# 已生成报告时只执行 serve 即可；build 不运行 Habitat，也不调用模型
python3 -m tools.experiment_viewer build --topic new_baseline
python3 -m tools.experiment_viewer serve
```

打开 **http://localhost:8765**，在主网站筛选跑次，点击“查看回放”，再选择 episode、播放或手动切换 step。实验 / 跑次名称下显示改动说明。停止服务按终端 Ctrl+C；换端口用 `serve --port 8767`。需要 Python 3 和 Pillow，无需网页框架。

只处理一个跑次、给报告补说明：

```bash
python3 -m tools.experiment_viewer build \
  --run topics/new_baseline/results/2026-10-13_1720_first_instruction_50 \
  --description "沿用空间对齐 prompt，前 50 组任务各取第一条 instruction"
```

原始证据仍在 `topics/new_baseline/results/<run_id>/`，展示报告在 `reports/`。生成报告会建立固定快照，旧报告保留；重新生成后从主网站进入最新版本。`--description` 在这里仅写入新报告，不修改原始数据；新实验的原始说明使用 `topics/new_baseline/run.py --description "本轮改动"`。

### 2. 通过网页编辑本轮模型输入

```bash
cd .
# 会启动 Habitat；点击网页“提交并执行”后会真实调用模型
python topics/manual_prompt/run.py --episode_ids 17 --tag v4_manual_simple --ui_port 8766 \
  --description "人工编辑完整 prompt 与多模态上下文"
```

打开终端末尾的网址。只需编辑本轮 instruction、完整正文、图片及对应含义；动作历史直接在正文中修改。点击“提交并执行”，请求一次模型，执行完本次动作批次（默认最多两个动作）后再次暂停。没有 System prompt 或比较方式选择。导航过程中不展示目标距离或地图。

通常从头运行；需要诊断已完成跑次的问题时，新建 tag，增加 `--replay_from <源跑次目录> --replay_step 12`，即可重放同一 episode 的动作前缀，在 step 12 执行前暂停编辑；已有前缀不调用模型，100 步总预算保留。只测一轮时执行后点击“强制 STOP”。源记录需要 v2，核对失败则中断。

默认终端精简，详细日志保存在跑次 `logs/`；`--verbose` 展开全部日志。结束时打印同端口的 `/report/` 地址，可直接查看 HTML，不用额外启动服务器。

“强制 STOP”执行 Habitat STOP 并保存完整结果；“暂停并退出”保留未完成状态。结果在 `topics/manual_prompt/results/v4_manual_simple/`，相同 tag 累计 episode，`launches.jsonl` 分别记录每次启动。上例指定端口 8766，可以与报告主网站同时使用。完整操作与输出说明见 [Manual Prompt README](topics/manual_prompt/README.md)。

**输出格式：** 两者都默认 v2，分别记录 step / call / conversation，结束后自动生成 HTML。manual 的正式人工证据在 episode 的 `interventions/`，网页草稿、预览、上传暂存与展示副本集中在跑次 `web/`，不混入正式证据。旧数据显式使用 `--record_format legacy`，详见 [旧版说明](topics/manual_prompt/README_legacy.md)。manual 的 100 步预算与人工干预仍区别于 baseline 的 50 步。

### 3. 在 Habitat 中直接查看 episode

```bash
cd .
python scripts/view_episode.py
```

需要可用的桌面显示、Habitat、OpenCV 和本地场景数据，不调用模型。当前脚本在 `TARGET_EPISODE_ID = 11` 处固定选择 episode；查看其他编号需先修改该常量，没有 `--episode_ids` 参数。点击图像窗口获得键盘焦点，使用 W 前进、A/D 转向、S 结束、空格截图、Q 退出；截图保存在 `assets/view_episode_frames/`。`N` 键当前存在切换问题，限制和完整操作见 [脚本工具 README](scripts/README.md)。

## 其他工具脚本

```bash
python scripts/keyboard_ctrl.py   # 人控仿真
python scripts/test_api.py        # 单帧 API 冒烟测试
python scripts/check_data.py      # 数据检查
```
