# 实验原始记录与 localhost 查看器

`new_baseline` 默认输出 v2 记录，每个实际执行 step 有自己的观察图片；每次调用另存完整请求内容、实际输入图片、API 返回和解析结果。运行结束后自动生成 HTML 报告，不再默认写 MP4 或拼接 frame。导航 prompt、动作语义、50 步动作预算、成功半径和指标均不改变。

本工具用于**已有实验的离线报告与回放**。实时编辑完整模型输入使用 [Manual Prompt 网页](../../topics/manual_prompt/README.md)，在 Habitat 中键盘探索使用 [episode 查看脚本](../../scripts/README.md)。`new_baseline` 与 `manual_prompt` 都默认 v2 输出和自动报告。manual 精简网页只编辑 instruction、完整正文（含历史）、图片与含义；指定 step 复跑通过 CLI 参数开启，报告标明重放前缀与新决策。历史候选比较记录仍由独立 comparison 插件展示，实时网页已移除比较操作。manual 的 100 步预算与人工干预另行标明。

manual 报告生成：`python3 -m tools.experiment_viewer build --run topics/manual_prompt/results/v4_manual_simple`。其网页构造中间数据集中在原始跑次的 `web/`，构建报告时排除 `web/` 与运行日志 `logs/`；正式人工记录位于 episode 的 `interventions/`；指定 step 复跑使用 `interventions/replay.json` 保存来源与核对结果，前缀标为 replay 且不产生新 call；原始历史 comparison.json / trials/ 继续保留并纳入证据哈希。更新日志或清理网页草稿不影响报告复现，已发送的上传图片另有确切字节保存在 call 的 inputs/。

## 运行与查看

需要 Python 3 和 Pillow。查看已经生成的报告不需要 Habitat。新报告里的地图按楼层高度画：出发时只有出发层的墙和通往目标层的楼梯，高度变化时出发层变模糊，目标层的墙逐渐清楚；走过的轨迹是较深的灰蓝色，最短路径仍是原来较浅的灰蓝色。已经生成的报告快照不会被改写。生成这种地图需要 habitat 环境；用系统 Python 生成时仍是原来的单层上色。在 `` 中：

```bash
cd .
# 新画法的地图：用 habitat 环境，不调用模型，也不改原始跑次
python -m tools.experiment_viewer build --topic new_baseline

# 系统 Python 仍可生成报告，地图保持原来的单层上色
python3 -m tools.experiment_viewer build --topic new_baseline

# 启动本地主网站；只提供 reports/，不提供原始跑次
python3 -m tools.experiment_viewer serve
```

浏览器打开 `http://localhost:8765`。按实验、模型、split、跑次日期、episode/scene 搜索；可切换每个跑次最新报告或全部历史快照。进入报告后按结果、instruction 或 episode 筛选。指标卡对应整份跑次，筛选不改指标分母。

已经生成报告时，直接运行 `serve` 即可。它不会监控原始数据自动刷新；新增实验数据或改了展示代码后重新 `build`，刷新主网站并从最新报告进入。已经打开的旧快照地址仍显示旧版本。

服务仅监听本机，终端 Ctrl+C 停止。端口被占用时执行 `python3 -m tools.experiment_viewer serve --port 8767`，再访问 `http://localhost:8767`。建议实时人工干预网页使用 `--ui_port 8766`，避免与默认报告端口冲突。远程运行时将对应端口转发到本机。

进入回放后，先选择 episode，再用播放 / 暂停、前后切换或缩略图定位 step。一个 call 返回多个动作时，连续几个 step 可以关联同一个 call；换到实际发起新调用的 step 才有新的模型回复。完整请求、prompt、API 原始回复留在原始跑次中，HTML 不展示这些内容。

实验名称下显示本轮改动说明，报告顶部也显示同一段文字。新跑次可用 `python topics/new_baseline/run.py --tag <tag> --description "本轮实际改动与对照条件"` 填写，文字保存在 `meta.json.description`。给已有跑次补说明时用 `python3 -m tools.experiment_viewer build --run <跑次目录> --description "本轮改动"`，只生成新的报告快照，不改历史原始文件。已有的 50 条 baseline 说明补在 `tools/experiment_viewer/run_descriptions.json`，明确其选样变化与不变的 prompt。

播放时只在缩略图条内部水平移动选中位置，不滚动整页；播放/暂停栏在回放区域内保持可见。换帧保留页面阅读位置，播放与暂停不重复创建当前图片和原因区域。

单份报告也能独立拷贝：复制其整个快照目录，用静态 HTTP 服务打开其中的 `index.html`；目录内部的图片、脚本与数据均使用相对路径。独立拷贝不包含主网站目录，页面的“VLN RESEARCH”返回链接只在完整 reports 目录下有效。

```bash
# 只生成指定跑次
python3 -m tools.experiment_viewer build \
  --run topics/new_baseline/results/2026-10-13_1720_first_instruction_50

# 后续真实实验（会调用模型；不是生成旧报告的命令）
python topics/new_baseline/run.py --tag first_instruction_50

# 兼容续跑历史格式；不把旧跑次混入 v2
python topics/new_baseline/run.py --record_format legacy \
  --output_path topics/new_baseline/results/<原run_id> --tag first_instruction_50
```

`--no-report` 跳过自动报告。`--save_video` / `--output_tier video` 显式额外导出视频；`--output_tier minimal` 仅供 legacy 使用。v2 与 legacy 不互相续跑。v2 的记录代码、策略或配置变化后建立新跑次。中断后可手动 `build --run ...` 查看已保存的部分证据。

## v2 原始文件

```text
<run_id>/
  meta.json                         # 时间带 +08:00，模型、代码与配置哈希、格式版本
  config_snapshot/                  # 配置原文、解析后配置、相关代码、数据文件哈希
  summary.json                      # 当前有效 episode 汇总
  episodes.jsonl                    # 当前结果/续跑检查点，不是历史追加日志
  .resume.lock                      # 防止同跑次并发写入
  episodes/<scene>_<episode>/        # 多次 repeat 时再分 repeat_XX/
    episode.json                    # 指令、初始条件、最终指标与终止来源
    conversations.json              # 对话到有序调用的索引
    map/<sha256>.png                # 保存的评测地图类别栅格；相同地图可共用
    steps/step_000/
      observation.jpg               # 执行动作前的独立 RGB；跨 step 不去重
      step.json                     # 动作、来源、执行前后位姿与指标
      fog.png                       # 若有，保存当时地图的覆盖掩码
      after_observation.jpg         # 仅最终 step 额外保存执行后的终止观察
      calls/call_0000/
        request.json                # 实际参数和 messages；图片替换成本目录文件引用
        prompt.txt                  # 文本消息按角色与顺序导出，供人工阅读
        call.json                   # 对话、输入历史、图片顺序、解析结果、扩展字段
        response.json               # 最终 API 返回 JSON；失败时为错误信息
        inputs/image_000.jpg        # 与实际发送字节相同，含历史图片时也在此保存
        http_attempts/attempt_00.json # 每次网络尝试的状态、用时、返回/错误
  attempts/                         # 重试前的 episode 证据，排除在当前汇总之外
```

API key、Authorization 请求头不归档。`request.json` 的 `image_url.file` 指向确切的图像文件；重新组装时按记录的 MIME 类型将这些字节编码为 data URL，原有其他参数与消息顺序保持不变。`prompt.txt` 是阅读副本，完整角色、内容块和消息结构以 `request.json` 为准。归档的 JPG 不声称是无损传感器图像。

`step.json` 的 `before`/`after` 保存位置、`rotation_wxyz`、NE、SR、SPL、Oracle Success、碰撞记录。`episode.json` 的数据集初始 `start_rotation_xyzw` 明确采用另一种原始顺序，字段名写出约定。地图及目标信息是评测覆盖图，不自动进入模型输入。

`execution_status=completed` 才确认该 step 已执行；中断时可能留下 `observed` 或 `executing` 记录。不得把未确认执行的 step 当作完成动作统计。call 的 `output_actions` 保存原始解析动作，`actions` 为完整的合法动作名称序列，`executable_actions` 为动作上限截取后的执行候选；`action_index_in_call` 从 0 开始，指向 `actions`。系统回退动作不占模型输出的序号。系统第 50 步后另执行 STOP，完整记录为 step 50，因此通常是 51 个执行 step。

成功的 HTTP 尝试引用同目录唯一的最终 `response.json`；失败尝试各自保留返回或错误内容，避免成功响应重复保存。

## 多轮对话与插件

`EpisodeRecorder` 不限制每步的调用数。`RecordedPolicyMixin.execute_messages(messages, step_id, conversation_id=...)` 接受真正要发送的消息列表：多次调用复用同一 conversation ID 即为多轮；省略 ID 则每次建立独立对话，适合当前 baseline。保存历史调用不等于模型收到历史；以每次 request 的实际 messages 为准。一次 call 的多个动作可以映射到多个 step，未执行的输出动作仅保留在 call 中。HTTP 重试不创建新的逻辑 call。

HTML 导出的公共数据契约：

- episode：标准结果、`steps`、`calls`、缺失数据说明。
- step：`step`、`action`、`action_source`、`call_id`、`action_index_in_call`、本步发起的 `calls`、观察图片、执行状态与前后指标。
- call：`id`、`conversation_id`、完整输出动作批次、reason、实际输入历史、有序输入图片和明确指定的展示扩展字段。

公共播放器只控制当前 step 与播放状态。增加展示插件：

1. 在 `static/plugins/<名称>.js` 导出 `version` 和 `render(container, context)`。`context` 包含 `step`、`episode`、`selectedCall`、`selectCall` 与 `openImage`。
2. 设置原始跑次 `meta.json.viewer_plugin`，或构建时传 `--plugin <名称>`。无需改播放器。已有 `multi-image.js` 展示多图组件复用方式，baseline 本身也支持任意数量的输入图片。
3. 新实验希望展示的数据放入 `turn.extra['viewer']`；其他 extra 留在证据中，不会自动进入 HTML。不要把完整 prompt、request 或 raw response 放进 viewer 字段。`delegation.js` 用于 `v2_delegation`、`v2-1_next_motion` 和 `v2-2_four_view`：缩略图带 P 的 step 是 Planner 调用，右侧按提问顺序显示这一 step 上的每一次 Planner 回复：交回原因、这次新收到的图、回应，以及这一问有没有改句子。同一步里的 `look_around` 或前视 STOP 会紧接着再问一次，两次都显示，不把第一次的空句子写成下一段仍用原句。低层 prompt 里的句子单独放在这些回复下面。`v2-2_four_view` 里 `look_around` 才给出四向图，之后可以选择 90°、180° 或 -90°；前视上的 STOP 会先原地再看一次四向图。`v2-3_place_sentence` 另显示当前阶段，以及和后面阶段原文太像、因而没有交给低层的句子。

新格式直接使用 v2 读取器。新实验若采用其他原始格式，在 `adapters.py` 增加读取器，并通过 `register_adapter` 注册；程序调用 `build_report(..., adapter_name=...)`。读取器输出相同公共契约即可。缺字段显示未记录，不补造历史输入。

## 报告快照与证据

报告输出到 `reports/runs/<topic>/<run_id>/<revision>/index.html`。每份报告包含 `report.json`、按 episode 分开的展示 JSON、图片、JS/CSS、`episodes.csv`、`steps.csv` 和 `evidence.json`。完整请求/回复不复制进报告。`evidence.json` 记录源文件哈希、适配器/导出器/插件版本信息；它不是请求内容副本。

源文件或展示代码改变会产生新 revision。相同输入重复生成复用旧快照，旧目录不覆盖。导出前后再次核对源哈希，若运行中数据发生变化则失败，避免把两个时间点拼成一个报告。`reports/` 已加入 Git 忽略。

历史格式只读兼容：没有输入图的 step 从旧 frame 的 RGB 区域生成展示图；地图从旧 frame 提取，标明来源。没有记录的逐步坐标、距离或碰撞不会从回放结果冒充原始记录。系统 STOP 从原始动作列表与 step 50 记录识别。旧跑次文件不改动。

## 检查

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s topics/new_baseline/tests -v
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tools/experiment_viewer/tests -v
node tools/experiment_viewer/tests/test_player.mjs
# 已安装 Chrome 且本地服务运行时，做浏览器交互检查（不下载浏览器）
node tools/experiment_viewer/tests/browser_qa.mjs http://localhost:8765 /tmp/vln_browser_qa
```

这些自动测试使用模拟环境和假 HTTP 返回，不调用模型。浏览器检查使用现有 50 条 baseline 报告的 Ep10、6 条成功记录及独立构造的插件上下文。
