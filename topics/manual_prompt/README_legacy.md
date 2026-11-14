# Manual Prompt 旧版：仅修改 instruction

从 `new_baseline` 创建的独立实验 topic。人负责 instruction 拆解、当前阶段和进度切换；模型负责选择动作，程序自动执行。第一版没有固定的子指令模板或自动进度逻辑。

本网页是**实验运行中的人工输入界面**，点击“提交并继续”会调用真实模型。查看已有实验的主网站见 [实验 HTML 查看器](../../tools/experiment_viewer/README.md)；只想在 Habitat 中键盘探索见 [episode 查看脚本](../../scripts/README.md)。

**本页仅说明旧版兼容模式。** 新版默认支持完整上下文编辑、v2 输出与 HTML 报告，见 [当前 README](README.md)。旧目录需显式使用 `--record_format legacy` 续跑。

## 启动

在原来能运行 Habitat 的 Python 环境中执行：

```bash
cd .
python topics/manual_prompt/run.py --record_format legacy --episode_ids 17 --tag window_v1
```

打开终端打印的本地地址，默认 **http://127.0.0.1:8765**。不需要安装网页框架或前端依赖。若端口被占用，加 `--ui_port 8766`。若仿真在远程主机运行，转发对应本机端口后访问。

如果实验 HTML 主网站已占用 8765，建议这样启动，两套网页可以同时打开：

```bash
python topics/manual_prompt/run.py --record_format legacy --episode_ids 17 --tag window_v1 --ui_port 8766
```

使用终端打印的完整网址进入；只启动服务不会自动替你提交 instruction。模型配置从根目录 `.env` 读取，运行前确认已准备好 Habitat、场景与任务数据。该工具的网页会控制正在运行的仿真，不是历史数据播放器。

必须显式传入 episode，支持单条、列表或范围：

```bash
python topics/manual_prompt/run.py --record_format legacy --episode_ids 1,4,17 --tag short_subgoals_v1
```

结果固定保存到 `topics/manual_prompt/results/<tag>/`，文件夹名不再加日期。同一 tag 可以分多次加入不同 episode：

```bash
python topics/manual_prompt/run.py --record_format legacy --episode_ids 10 --tag p1
python topics/manual_prompt/run.py --record_format legacy --episode_ids 16 --tag p1
python topics/manual_prompt/run.py --record_format legacy --episode_ids 19 --tag p1
```

这三次都写入 `results/p1/`，每条仍在各自的 `episodes/<scene>_<episode>/` 下。本次只执行命令选中的 episode；`meta.json` 的 episode 列表和 `summary.json` 则累计整个 tag 的任务。已完成的选中条目默认跳过；新增编号正常运行。未指定 tag 时使用 `manual`。

实际执行与共享 evaluator 一样按场景分组。多条 episode 时，每条结束后在网页确认结果，再开始下一条。

## 操作流程

1. 查看当前 RGB、原始 instruction、上次实际输入及模型回复。
2. 在编辑框中填写本轮 instruction；备注只用于记录，不传给模型。
3. 点击“提交并继续”，调用模型并自动执行返回的整批动作。
4. 执行完后出现新图，等待下一轮人工确认。未修改也需要点击继续。
5. 模型 STOP 或达到步数上限时结束，显示最终 RGB、目标距离、地图与指标。

**暂停发生在每轮模型调用前。** 默认每轮最多两个动作；模型返回一个动作就执行一步，返回两个就执行两步，再显示新图。人工等待不计入仿真步数，也不扩展视频的等待时长。

首轮编辑框使用原始 instruction，以后沿用上次提交内容。可以一键恢复原文或使用上次输入。多行草稿自动保存到实验进程，并立即备份到浏览器，刷新页面后可继续编辑。关闭浏览器不会自动推进仿真。

页面显示的图像、实际 API 图像和 `inputs/api_current.jpg` 使用同一份 JPEG 编码。只有 Instruction 内容会替换：空间对齐规则、动作历史和 JSON 输出规则都与基线一致。完整 prompt 的预览可展开查看，不能直接编辑。

导航时不展示真实目标距离、目标坐标或俯视地图；结束后才能看这些诊断信息。模型提前 STOP 时也执行并结束，另开一个 tag 从起点调整指令再次尝试。

网页“强制 STOP · 结束当前 episode”可以主动执行 Habitat STOP，保存正常结束指标。等待输入时不调用模型；模型正在请求时等待它返回后忽略其移动动作；动作执行中则在当前动作完成后跳过剩余移动动作并停止。多条 episode 时，停止当前条目后仍可确认并继续下一条。

这与“暂停并退出”不同：人工 STOP 是一次完整评测，结果标记为 `manual_stop`，同一跑次续跑时会跳过；暂停退出仍保留未完成状态、等待补跑。按钮的备注单独记录，不传给模型。

## 默认设置与基线对照

| 项目 | 默认值 |
|---|---|
| 数据 | `val_unseen`，原始起点、朝向、目标 |
| 模型 | 与项目 `.env` 一致，可用原 API 参数覆盖 |
| 视觉输入 | 当前一张第一人称 RGB，JPEG quality 85 |
| 历史 | 最近 10 个动作 |
| 单轮动作 | 最多 2 个 |
| 前进 / 转向 | 0.25 米 / 15° |
| 上限 | 执行 100 个导航动作后，系统额外执行 STOP；日志计入 STOP 时总步数为 101 |
| 成功阈值 | 3 米 |

环境配置和 API 调用沿用共享实现。实际值写入 `meta.json`；对照实验中保持模型、配置及动作参数相同。不修改 instruction 时，生成的 API payload 与基线一致。人工阶段信息只能来自你输入的 instruction。

导航动作预算为 100（`new_baseline` 为 50），并允许人工 STOP；这两项差异写入 `meta.json`。100 步与人工 STOP 使用本 topic 独立评测循环，未修改共享 evaluator 或 `new_baseline`。同一 tag 要保持模型、固定策略、环境配置、步数预算和 repeat 等设置一致；改变这些设置时使用新的 tag，避免混合实验条件。修改程序后需重启评测进程并刷新浏览器才能生效。

## 续跑与新分支

同一 tag 固定复用同一个结果目录，episode 选择可以增加或减少。本次选中的完整完成条目跳过，包含正常导航失败 `success=0` 的条目；选中的中断、API 调用失败或没有有效动作的条目补跑。没有选中的待补跑任务不会自动执行，但仍体现在 tag 的累计汇总中。

中断条目从起点开始，编辑框也重新使用原始 instruction；不恢复到某个仿真步或自动重放人工输入。旧图像、视频和人工日志归档在该跑次 `attempts/` 中。

```bash
# 新分支：从起点测试另一种 instruction 表述
python topics/manual_prompt/run.py --record_format legacy --episode_ids 17 --tag window_v2

# 同一个 tag 内强制从起点重跑本次选中的条目，旧尝试归档
python topics/manual_prompt/run.py --record_format legacy --episode_ids 17 --tag window_v1 --no-resume

# 强制重跑本批选中的条目
python topics/manual_prompt/run.py --record_format legacy --episode_ids 1,4,17 --tag short_subgoals_v1 --rerun_episode_ids 17
```

`--no-resume` 不再创建带日期的新文件夹，而是重跑本次选中的全部条目；其他 episode 的当前结果不变。需要独立分支时换 tag。`--output_path` 仍可显式指定自定义目录，但同一目录只能对应一个 tag 和一致的实验设置。

已经将原来的 `2026-10-13_2220_p1`（episode 10）和 `2026-10-14_1213_p1`（episode 16）合并到 `results/p1/`，重新计算了累计指标。两份完整原目录保留在 `p1/source_runs/`，合并来源与文件校验记录位于 `p1/merge_manifest.json`。

在终端按 Ctrl+C 或点击网页“暂停并退出”可中断；不注入模型 STOP，未完成条目仍待补跑。若退出发生在 API 请求期间，网页退出会等待当前请求返回后停止执行动作；Ctrl+C 可直接中断等待。结果完成后网页保持打开，供查看；按退出按钮或 Ctrl+C 关闭服务。

## 当前输出（旧格式）

```text
topics/manual_prompt/results/<tag>/
  meta.json                       # 模型、选择列表、固定策略/配置指纹、人工干预约定
  summary.json                    # 累计基线指标、完成/待补跑数量
  episodes.jsonl                  # 每条当前结果，不重复计数
  source_runs/                    # 合并前的完整原目录（仅迁移过旧结果时有）
  merge_manifest.json             # 合并来源与原文件校验记录（仅迁移时有）
  episodes/<scene>_<episode>/
    manual_edits.jsonl            # 每次实际提交，调用 API 前保存
    manual_events.jsonl           # 开始、模型回复、结束或中断事件
    manual_state.json             # 当前已保存草稿与轮次
    manual_interruption.json     # 中断时记录（如发生）
    manual_stop.json             # 人工 STOP 的时刻、仿真步和备注（如发生）
    manual_stop_view.jpg         # 请求人工 STOP 时页面所显示的 RGB（如发生）
    episode_summary.json         # 指标、轨迹、人工等待/修改统计、结束来源
    final_rgb.jpg                # 实际结束位置的 RGB
    final_frame.jpg              # 结束后的地图、距离等诊断画面
    navigation.mp4               # 基线格式视频，默认开启
    steps/step_000/turn/
      prompt.txt                 # 本次实际完整 prompt
      manual_input.json          # 本次人工提交及备注
      manifest.json              # 解析后的模型计划动作、reason、解析方法与图像清单
      extra.json                 # 与人工记录的关联
      response.json              # 原始模型回复及解析结果
      inputs/api_current.jpg     # 与浏览器/API 相同的 JPEG 字节
      inputs/00_current.jpg      # 共享审计器的 RGB 副本
```

`--repeat` 大于 1 时，episode 下增加 `repeat_XX/`。`--output_tier minimal` 仍保留人工输入和完整模型调用审计，不生成基线逐步合成画面。

每条人工提交包含分支、episode、重复次数、仿真步数、调用轮次、原始/上次/本次 instruction、修改标记、备注、提交时间、人工等待时长，以及图像/prompt/回复的相对路径。备注和等待信息不传给模型。

结束来源区分 `model_stop`、`manual_stop`、`step_limit`、`api_error`、`environment_limit`；未完成条目区分 `human_interrupted` 和 `execution_error`。每条结果另保存人工轮次数、指令修改次数及总等待时间。人工 STOP 的请求和实际 STOP 动作都保存到事件日志，不伪装为模型返回的动作。

具体 prompt 形式和分支数量后续结合典型错误定义。现在用 tag 给每个分支命名，用备注说明修改原因，便于回看后整理共同范式。

## 开发验证

```bash
python -B -m unittest discover -s topics/manual_prompt/tests -v
```

测试使用模拟环境和伪造 API 回复，不加载 Habitat 或真实模型；其中 HTTP 测试需要临时监听本机端口。

## 实验输出文件怎么读

本节解释 `manual_prompt` **当前旧格式**的文件。`new_baseline` 的新实验已经默认使用 v2，文件名和调用目录不同，不能用本节的路径去查新 baseline；v2 结构见 [查看器 README](../../tools/experiment_viewer/README.md#v2-原始文件)。人工编辑、人工 STOP 和人工事件日志仍是本 topic 的专用记录。

### 先分清三个层级

| 层级 | 路径示例 | 对应什么 |
|---|---|---|
| Tag 实验组 | `results/p1/` | 相同 tag 的多次启动共用一个目录，累计多个 episode；文件夹名前没有日期 |
| 单条导航任务 | `episodes/2azQ1b91cZZ_10/` | 场景 `2azQ1b91cZZ` 的 episode 10；这里放该任务的过程和结果 |
| 实际执行步骤 | `steps/step_002/` | 仿真 step 2 对应的动作前画面（是否保存取决于输出选项） |
| 旧版模型调用记录 | `steps/step_002/turn/` | 在仿真 step 2 开始前准备或实际进行的一轮模型调用；并非每个 step 都调用模型 |

仿真步数从 0 开始。一轮模型可能返回两个动作：step 0 调用模型，step 1 执行同一批的第二个动作，到 step 2 再调用。因此，并不是每个 `step_XXX/` 都有 `turn/`；只有逐步 `frame.jpg` 而没有 `turn/` 通常是正常现象。人工强制 STOP 也可能有带 `manual_stop` 标记的调用记录，但没有真实调用模型。

`.json` 是一个完整记录或汇总，`.jsonl` 是“一行一个 JSON 记录”，适合顺序查看。文件数量会受保存选项、是否中断、是否点击人工 STOP 影响。

### 建议先看这五个

| 想了解的问题 | 优先打开 |
|---|---|
| 这批整体表现如何，还有哪些没跑完？ | 跑次根目录的 `summary.json` |
| 这一条是否成功，走了多少步，为什么结束？ | 对应 episode 的 `episode_summary.json` |
| 我在哪一轮改了什么 instruction，为什么改？ | `manual_edits.jsonl` |
| 模型是怎么走的，什么时候走错？ | `navigation.mp4`，再定位对应的 `steps/step_XXX/` |
| 某一轮模型到底看了什么、收到什么、返回什么？ | 同一个 `turn/` 里的 `inputs/api_current.jpg`、`prompt.txt`、`response.json` |

### 跑次根目录：整批实验的信息

| 文件 | 内容与用途 |
|---|---|
| `meta.json` | 这个 tag 的共有实验设置、累计 episode 列表，以及 `last_requested_episode_ids` 表示的最近一次选择。启动命令可能来自最初创建目录的那次；比较不同分支前检查模型、策略、动作和步数等条件；它不是导航结果。 |
| `summary.json` | 整批累计指标及完成情况，包含之前续跑已经完成的条目；模型调用出错或未完成的条目不计入有效指标。 |
| `episodes.jsonl` | 每个 episode / repeat 的当前记录，各一行；适合并排比较多条结果。完整结束时包含指标、动作、人工统计和结束来源；运行中或中断时可能只是待完成记录，需看 `execution_status`。 |
| `.resume.lock` | 防止两个进程同时写同一跑次的锁文件。不是实验数据，不需要阅读；文件存在也不表示进程仍在运行。 |
| `attempts/` | 重跑前的旧尝试归档。里面保留旧轨迹、人工日志和结果，供回看；它们不与当前结果重复计入 `summary.json`。 |
| `source_runs/` | 合并旧目录时保留的完整原始档案，含原来的 `meta.json`、汇总、episode 和旧尝试。它不是新的当前结果，不重复统计。 |
| `merge_manifest.json` | 旧目录合并来源、episode 列表和原文件 SHA256 校验值，用于核对归档完整性；不是导航指标。 |
| `backfills/` | 历史结果补充字段前的摘要备份及 `manifest.json`，记录哪些文件、哪些 step 做了回填；不是额外的导航任务，不参与统计。 |

`summary.json` 中的关键字段：

| 字段 | 含义 |
|---|---|
| `episodes_expected` | 本批期望的任务次数，包含 `--repeat` |
| `episodes_completed` | 已完整执行且没有最终调用错误的任务次数；导航失败 `success=0` 也算完整执行 |
| `episodes_pending` | 尚未运行、中断或调用出错而需要补跑的次数 |
| `episodes_with_errors` | 当前记录为 API / 动作回复错误的次数；人工中断属于待补跑，不一定计入此项 |
| `success_rate` | 成功率 SR，取有效条目的 `success` 平均值 |
| `avg_spl` | 有效条目的平均 SPL，同时考虑导航成功和路径效率 |
| `avg_oracle_success` | 有效条目中曾进入目标 3 米范围的比例，不要求在那个位置 STOP |
| `avg_distance_to_goal` | 有效条目停止位置到目标的平均可行走路径距离，单位为米，越小越接近目标 |

### Episode 目录：这一条怎么跑、最后怎么样

以下文件位于 `episodes/<scene>_<episode>/`；使用重复实验时位于其 `repeat_XX/` 子目录。

| 文件 | 对应什么 | 什么时候看 |
|---|---|---|
| `episode_summary.json` | 单条最终结果：成功、SPL、最终距离、动作序列、步数、结束来源、人工统计和 `step_details`。标准输出还包含起终点坐标、最短路径距离。 | 分析这一条的结论时最先看 |
| `manual_edits.jsonl` | 每次点击“提交并继续”的记录，含原始 / 上次 / 本次实际 instruction、修改标记、备注、时间、等待时长及对应文件路径。调用模型前就保存。 | 复盘人工拆解和阶段切换 |
| `manual_events.jsonl` | 按时间排列的事件：任务开始、模型返回、实际动作执行、人工 STOP 请求、结束或中断。 | 查真实执行顺序，尤其是中断或人工 STOP |
| `manual_state.json` | 最近保存的编辑草稿、step、round、阶段状态。会覆盖更新，不是每一轮的历史；结束后也可能仍保存最后一轮调用时的状态。 | 查看最近草稿；历史输入应看 `manual_edits.jsonl` |
| `init_rgb.jpg` | 从原始起点、朝向看到的第一张纯 RGB。 | 检查不同分支是否从同一视角出发 |
| `navigation.mp4` | 每个动作前的复盘画面组成的视频，带动作、reason、地图和距离信息；人工等待不会拉长视频。 | 快速看整体轨迹 |
| `final_rgb.jpg` | 实际结束位置的纯 RGB，不带地图或文字。 | 看最后究竟停在哪里 |
| `final_frame.jpg` | 最终 RGB 加地图、距离和文字的诊断合成图。 | 对照结束位置与目标 |
| `manual_stop.json` | 点击“强制 STOP”的时间、当时 step / round、备注及来源。 | 区分人工停止与模型自己 STOP |
| `manual_stop_view.jpg` | 请求人工 STOP 时页面显示的 RGB。若当时正在执行动作，它可能是该批执行前的图，不一定等于最终停下的图。 | 还原你决定停止时看到什么；真正终点看 `final_rgb.jpg` |
| `manual_interruption.json` | 人工退出或执行异常时的原因、时间、step / round。中断不等于 STOP。 | 查为什么没有正常最终结果 |
| `final_visualization_error.json` | 最终诊断画面生成失败的错误信息。例如存在 `final_rgb.jpg`，但没有 `final_frame.jpg` 时，可打开它找原因。 | 排查缺失的最终合成图；它不等于导航失败 |

关键区别：`episode_summary.json` 和 `episodes.jsonl` **顶层**的 `instruction` 是数据集原始指令。`episode_summary.json` 的 `step_details` 中，`from_api_call=true` 的步骤另外保存该轮实际手动提交的 `instruction`，可以直接与 action、reason 对照；同批后续动作和未调用模型的人工 STOP 不重复添加此字段。完整人工输入历史仍保存在 `manual_edits.jsonl`，完整模型输入在 `turn/prompt.txt`。

单条结果中的几个字段：

| 字段 | 含义 |
|---|---|
| `success` | 1 表示成功，0 表示导航失败；正常执行完但失败，仍是有效评测 |
| `spl` | 成功与实际路径效率结合的得分，越高越好；路径长度按位置移动计算，转向不直接增加米数 |
| `oracle_success` | 是否曾经进入目标 3 米范围；如果它为 1 而 `success=0`，说明曾靠近目标但最终没有成功停止 |
| `distance_to_goal` | 最终位置到目标的可行走路径距离，不是相机画面中的视觉距离 |
| `actions` | 程序实际执行的完整动作序列，包含最终 STOP |
| `total_steps` | 实际动作总数，STOP 也算一次。当前最多 100 个导航动作，额外 STOP 后可能显示 101 |
| `api_failures` | 模型调用轮次最终出错或回复没有有效动作的次数；暂时失败但重试成功的 HTTP 请求不一定计入这里 |
| `manual_rounds` | 提交 instruction 的轮数，不是仿真步数；直接人工 STOP 不会额外增加一次 instruction 提交 |
| `manual_instruction_changes` | 本次 instruction 相比上一轮实际输入发生变化的次数；首轮与原始指令比较，仅修改备注不计入 |
| `human_wait_seconds` | 各轮人工编辑 / 确认等待时间之和，不是仿真步数或模型响应耗时 |
| `termination_source` | 为什么结束，见下表 |

| `termination_source` | 实际含义 |
|---|---|
| `model_stop` | 模型自己返回 STOP，程序执行并结束 |
| `manual_stop` | 你点击强制 STOP，程序执行并保存结束指标；属于完整评测，分析时应单独标记人工干预 |
| `step_limit` | 到 100 个导航动作后，程序执行 STOP |
| `api_error` | 模型调用或动作回复出错，使用错误后的 STOP 结束；通常需要补跑 |
| `environment_limit` | 环境自身结束任务 |
| `human_interrupted` | Ctrl+C 或“暂停并退出”；未完成，不伪造 STOP |
| `execution_error` | 仿真或执行程序异常；未完成 |

### Step / turn 目录：这一轮具体发生了什么

| 相对路径 | 内容与用途 |
|---|---|
| `steps/step_XXX/frame.jpg` | 该动作执行前的复盘合成图，包含 RGB、动作 / reason、地图和距离。不是上传给模型的图片。 |
| `steps/step_XXX/turn/prompt.txt` | 这轮实际准备发送的完整文字：固定规则、你提交的 instruction、step、动作历史和图片说明。人工 STOP 的记录会明确说明没有模型调用。 |
| `turn/manual_input.json` | 本轮人工提交记录，是 `manual_edits.jsonl` 中相应一行的副本，方便只看这一轮时就能读到备注和原始 / 上次 / 本次输入。 |
| `turn/inputs/api_current.jpg` | 这轮浏览器展示和实际 API 上传使用的同一份 JPEG，分析模型视觉输入时优先看它。 |
| `turn/inputs/00_current.jpg` | 同一 RGB 帧由共享审计器再次保存的副本；画面内容相同，但 JPEG 编码可能不同。 |
| `turn/response.json` | 程序解析后的动作、reason、解析方法，以及 `raw_response` 内的原始模型回复。原始回复正文通常在 `raw_response.choices[0].message.content`；实际结构随 API 而定。 |
| `turn/manifest.json` | 本轮图片清单、输入排列顺序、解析出的计划动作和 reason，便于快速定位输入与输出。 |
| `turn/extra.json` | 与人工提交或人工 STOP 的关联信息。通常是人工记录的补充 / 副本，不是另一份模型回复。 |

**模型计划动作与实际动作要分开读。** `manifest.json` 的 `parsed_actions`、`response.json` 的 `actions` 是解析后的动作计划。若你在模型请求中或执行中点击人工 STOP，其中的移动动作可能被跳过；真正执行了什么，以 `episode_summary.json` 的 `actions` 和 `manual_events.jsonl` 的 `action_executed` 为准。

`step_details` 中的 `from_api_call=true` 表示该步所在轮次进行了模型调用，`false` 可能是同一批的后续动作或人工 STOP。当前实现的 `actions_batch` 保存的是取出本步动作后**剩余的动作队列**，并不是模型完整返回列表；完整计划应看 `manifest.json` / `response.json`。

模型调用步骤现在直接包含实际 instruction，例如：

```json
{
  "step": 0,
  "action": "TURN_RIGHT",
  "from_api_call": true,
  "instruction": "Turn right past the table. Then go forward.",
  "reason": "Turn right to face the passage.",
  "actions_batch": [1]
}
```

该字段保存原样的多行文本，不包含备注。`--output_tier minimal` 也保留 `step_details` 及其 instruction；旧实验结果不自动回填，需要查当时的人工日志。

`p1` 已有的当前结果及旧尝试摘要已按人工日志回填此字段，并逐轮核对 `manual_input.json` 和完整 prompt。修改前的摘要与回填清单位于 `p1/backfills/`；其他结果字段和累计指标保持不变，`source_runs/` 原始档案保持原样。

### 重跑档案和“为什么有些文件没有”

- 旧尝试位于 `attempts/<scene>_<episode>/repeat_XX/<时间戳>/`，保留原有文件；额外的 `attempt_summary.json` 是归档时保存的旧结果或未完成状态。
- 合并前的完整目录位于 `source_runs/<原目录名>/`。主实验组名不带日期，旧档案内部保留原目录名以方便追溯；不要把其中的结果再加到当前汇总里。
- `manual_stop.json`、`manual_stop_view.jpg` 只有人工 STOP 时出现；`manual_interruption.json` 只有相关中断被程序捕获时出现。
- 未正常结束或进程被直接杀死时，可能没有 `episode_summary.json`、最终图或视频，但已经提交的 instruction 和模型审计通常仍在。
- `manual_input.json` 和 `api_current.jpg` 通常由 instruction 提交生成；直接点击人工 STOP 而未提交，不一定有这些文件，不能据此判断审计丢失。
- `--output_tier minimal` 不生成 `init_rgb.jpg`、逐步合成 `frame.jpg` 和基线视频画面，但仍保留人工记录、模型调用审计、单条结果及可生成的最终图。
- `--no-save_video` 不生成视频；视频生成或最终画面生成出错时，其他指标和已保存记录不因此全部失效。
- 有文件不代表任务已完整结束：判断完成状态看 `episodes.jsonl` 的 `execution_status` 和 `summary.json` 的完成 / 待补跑数量，不要只数目录。

一次常用的复盘顺序是：**`episode_summary.json` 看结果 → `navigation.mp4` 找问题位置 → `manual_edits.jsonl` 找你当时的调整 → 对应 `turn/` 看图、完整 prompt 和模型回复 → `manual_events.jsonl` 确认实际执行动作。**
