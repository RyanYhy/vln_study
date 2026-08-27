# VLN 提示词工程：论文推荐与方向总结

> 面向本仓库（`vln`）的大学生科研笔记：零样本 VLM/LLM 视觉语言导航 + Prompt Engineering。  
> 整理日期：2026-08-27

---

## 1. 本项目定位（简要）

本仓库是一套基于 **Habitat + R2R-VLNCE** 的 **VLM API 零样本导航** 实验框架：

- **输入**：自然语言指令 + 第一人称 RGB（可选历史帧 / costmap）
- **策略**：调用视觉语言模型 API（如 Qwen3-VL、GPT）做逐步决策
- **输出**：离散动作 `STOP / MOVE_FORWARD / TURN_LEFT / TURN_RIGHT`
- **核心研究点**：提示词设计、多模态上下文、子目标分解、失败归因

**直接代码原型**：同级目录 `lq_nav`（`api/ApiVLNPolicy.py` + `src/eval.py`）。  
当前 `vln` 是在其上扩展的实验版（history / costmap / GPT / 中文空间对齐 Prompt / subgoal）。

**说明**：旧结果目录曾命名为 `streamvln`，现已归档为 `legacy_streamvln`，**不等于**本仓库在复现 StreamVLN。StreamVLN 是训练 Video-LLM；本项目是 API 零样本决策。

---

## 2. 与现有论文的关系

### 2.1 不是哪一篇的严格复现？

本项目**不是**某一篇论文的完整开源复现，而是：

> 自建「NavGPT / MapGPT 式零样本大模型导航 Agent」基线，跑在 **VLN-CE** 任务与 Habitat 评测底座上。

### 2.2 相似度排序（方法层面）

| 排名 | 论文 | 相似度理由 |
|------|------|------------|
| 1 | **MapGPT** | 多模态直接看图决策；本仓库的 costmap 实验与 map-guided prompting 最接近 |
| 2 | **NavGPT** | 零样本逐步推理、历史、reason、子目标分解；本仓库的 subgoal / reason 很像 |
| 3 | **Open-Nav** | 连续环境 VLN-CE + CoT 式 Prompt |
| 4 | **DiscussNav** | 靠 Prompt / 专家分工提升决策，偏提示词工程 |
| — | **StreamVLN** | 环境/数据布局可能相近，但方法不是同一类（训练 Video-LLM vs API 零样本） |

### 2.3 任务与评测底座

| 层级 | 对应 |
|------|------|
| 任务定义 | **VLN-CE**（连续 Habitat、R2R-CE） |
| 代码骨架原型 | 本地 `lq_nav` |
| 方法范式 | NavGPT / MapGPT 一类零样本 LLM/VLM Agent |

---

## 3. 推荐论文清单（含链接）

### 3.1 优先精读（与本方向最贴）

#### 1) NavGPT — 零样本 LLM 导航与显式推理

- **要点**：文本化观察 + 历史 + 可探索方向；显式推理；指令分解为子目标；进度跟踪与异常调整
- **对本仓库的启发**：`reason` 字段、动作历史、subgoal 实验
- **链接**
  - 论文：https://arxiv.org/abs/2305.16986
  - 代码：https://github.com/GengzeZhou/NavGPT

#### 2) MapGPT — Map-Guided Prompting + 自适应路径规划

- **要点**：拓扑/地图信息写入 Prompt；多步规划；支持 GPT-4 / GPT-4V
- **对本仓库的启发**：costmap 进 Prompt、全局空间意识、规划式输出
- **链接**
  - 论文：https://arxiv.org/abs/2401.07314
  - PDF：https://arxiv.org/pdf/2401.07314
  - 代码：https://github.com/chen-judge/MapGPT
  - ACL：https://aclanthology.org/2024.acl-long.529.pdf

#### 3) DiscussNav — 多专家讨论式 Prompt

- **要点**：指令理解 / 环境感知 / 完成度估计等多专家讨论后再行动
- **对本仓库的启发**：把单轮 Prompt 拆成多角色、多阶段
- **链接**
  - 论文：https://arxiv.org/abs/2309.11382
  - PDF：https://arxiv.org/pdf/2309.11382
  - 代码：https://github.com/LYX0501/DiscussNav

#### 4) Open-Nav — 连续环境 + 时空 CoT Prompt

- **要点**：开源 LLM；instruction comprehension → progress estimation → decision-making；细粒度物体/空间描述增强
- **对本仓库的启发**：结构化 CoT Prompt、连续 VLN-CE、开源模型对照
- **链接**
  - 论文：https://arxiv.org/abs/2409.18794
  - PDF：https://arxiv.org/pdf/2409.18794
  - 代码：https://github.com/YanyuanQiao/Open-Nav
  - 主页：https://sites.google.com/view/opennav

#### 5) InstructNav — Dynamic Chain-of-Navigation

- **要点**：用 DCoN 统一不同指令类型的规划；再落到可执行轨迹
- **对本仓库的启发**：指令规划链、通用指令导航、与 R2R-CE 零样本设定对照
- **链接**
  - 论文：https://arxiv.org/abs/2406.04882
  - PDF：https://arxiv.org/pdf/2406.04882
  - 主页：https://sites.google.com/view/instructnav

#### 6) AO-Planner — Visual Affordances Prompting（连续 VLN-CE）

- **要点**：可通行区域/ affordance 提示；低层运动规划 + 高层路径选择
- **对本仓库的启发**：空间可通行性如何写进 Prompt；与 costmap / 图像标注实验衔接
- **链接**
  - 论文：https://arxiv.org/abs/2407.05890
  - HTML：https://arxiv.org/html/2407.05890
  - 代码：https://github.com/chen-judge/AO-Planner
  - 主页：https://chen-judge.github.io/AO-Planner/

#### 7) CA-Nav — 约束感知零样本 VLN-CE

- **要点**：约束感知、子指令切换；面向连续环境的零样本设定
- **对本仓库的启发**：子目标切换时机、约束写入 Prompt
- **链接**
  - 可用关键词检索：`Constraint-Aware Zero-Shot Vision-Language Navigation in Continuous Environments` / `CA-Nav`
  - OpenReview 相关稿：https://openreview.net（搜索 CA-Nav / Constraint-Aware VLN-CE）

### 3.2 任务定义与对照基线

#### 8) VLN-CE — 连续环境任务定义（必读）

- **要点**：Habitat 连续控制、R2R-CE、Success / SPL 等指标
- **链接**
  - 论文：https://arxiv.org/abs/2004.02857

#### 9) StreamVLN — 训练式 Video-LLM 对照（非 Prompt 主线）

- **要点**：SlowFast 上下文；流式多模态导航；可作为强训练基线对照
- **链接**
  - 论文：https://arxiv.org/abs/2507.05240
  - 主页：https://streamvln.github.io/
  - 代码：https://github.com/InternRobotics/StreamVLN

---

## 4. 研究方向总结（结合本仓库已有实验）

### 4.1 已有实验线（代码侧）

统一实验 ID 见 [EXPERIMENTS.md](EXPERIMENTS.md)。

| 实验 ID | 入口 / 策略 | 研究问题 |
|---------|-------------|---------|
| `baseline` | `src/eval_baseline.py` / `api/baseline.py` | 单帧 RGB + 动作历史的基础 Prompt |
| `history` | `src/eval_history.py` / `api/history.py` | 历史图像能否减少卡住 / 左右来回转 |
| `costmap` | `src/eval_costmap.py` / `api/costmap.py` | 局部可通行图进 Prompt 是否提升空间决策 |
| `gpt` | `src/eval_gpt.py` / `api/gpt.py` | 换模型对 Prompt 敏感度与成功率影响 |
| `spatial_cn` | `src/eval_spatial_cn.py` / `api/spatial_cn.py` | 「先居中再前进」规则化 Prompt / 子目标 |

### 4.2 提示词工程可投稿切入点

按「论文模块 ↔ 本仓库」对齐：

| 你想做的方向 | 优先对标论文 | 本仓库已有基础 |
|--------------|--------------|----------------|
| 空间对齐 / 居中再前进 | MapGPT、AO-Planner | `spatial_cn`、`costmap` |
| 子目标分解 | NavGPT、InstructNav | `spatial_cn`（可切短指令） |
| 多阶段 CoT / 多专家 | DiscussNav、Open-Nav | reason + 可扩展多轮 Prompt |
| 地图进 Prompt | MapGPT | `costmap` |
| 模型与 Prompt 交互 | Open-Nav、MapGPT | `gpt` / `baseline` 对照 |

### 4.3 建议推进顺序（科研落地）

1. **规范实验**：固定 episode 集合与评测协议，做 baseline / 中文对齐 / history / costmap / GPT 对照表  
2. **定性失败分析**：利用 `results/.../episodes/*/run_*/` 中的 `rgb / prompt / response / video` 做错误类型学（提前 STOP、撞墙、左右振荡、漏看地标等）  
3. **Prompt 消融**：每次只改一个模块（空间规则 / 历史 / 地图 / 子目标 / CoT 结构）  
4. **形成主打贡献**：例如「面向连续 VLN 的结构化空间对齐 Prompt」或「子目标切换触发条件」

---

## 5. 一句话总结

- **代码原型**：`lq_nav` → 扩展为当前 `vln`  
- **任务底座**：VLN-CE（Habitat + R2R-CE）  
- **方法最像**：MapGPT / NavGPT 的零样本大模型导航 + Prompt 路线  
- **你的主攻**：提示词工程（空间规则、子目标、历史/地图上下文、结构化 CoT）

---

## 6. 快速链接汇总

| 论文 | ArXiv / 主链接 | 代码 / 主页 |
|------|----------------|-------------|
| NavGPT | https://arxiv.org/abs/2305.16986 | https://github.com/GengzeZhou/NavGPT |
| MapGPT | https://arxiv.org/abs/2401.07314 | https://github.com/chen-judge/MapGPT |
| DiscussNav | https://arxiv.org/abs/2309.11382 | https://github.com/LYX0501/DiscussNav |
| Open-Nav | https://arxiv.org/abs/2409.18794 | https://github.com/YanyuanQiao/Open-Nav |
| InstructNav | https://arxiv.org/abs/2406.04882 | https://sites.google.com/view/instructnav |
| AO-Planner | https://arxiv.org/abs/2407.05890 | https://github.com/chen-judge/AO-Planner |
| VLN-CE | https://arxiv.org/abs/2004.02857 | — |
| StreamVLN | https://arxiv.org/abs/2507.05240 | https://github.com/InternRobotics/StreamVLN |

---

*本文档用于科研阅读与选题，后续可按实验进展继续增补「消融结果 / 失败案例 / Prompt 模板版本」。*
