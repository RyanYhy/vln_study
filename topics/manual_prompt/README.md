# Manual Prompt：逐轮修改输入

网页只保留三个可编辑部分：**本轮 instruction、完整正文、图片及对应含义**。没有 System prompt、单独的动作历史编辑区或候选比较方式。点击一次“提交并执行”，请求一次模型，执行完返回的动作批次（默认最多两个动作）后再次暂停。

## 正常启动

在原来运行 Habitat 的环境中执行：

```bash
cd .
python topics/manual_prompt/run.py \
  --episode_ids 17 --tag v4_manual_simple --ui_port 8766 \
  --description "逐轮编辑 instruction、完整正文和图片"
```

打开终端末尾的实验网页地址。左侧查看当前画面和上次回复，右侧修改三个输入区，再点击“提交并执行”。导航期间不显示真实目标距离、地图或成功信息；这些只在 episode 结束后展示。

默认终端只显示结果目录、日志位置、网页地址和结束状态。Habitat 及调用过程的详细输出写入 `logs/<启动时间>_<ID>.log`。需要排查时增加 `--verbose` 查看完整终端输出。

正常结束会生成 HTML，末尾同时打印 **`http://127.0.0.1:8766/report/`** 和实验网页地址；报告由同一个进程提供，无需额外启动报告服务器。进程关闭后，该地址停止服务，生成的 HTML 仍保留在 `reports/`；长期查看可用[实验报告主网站](../../tools/experiment_viewer/README.md)。

## instruction、正文和动作历史

上方 instruction 编辑框提供本轮导航指令，正文中的 `{{instruction}}` 决定它放在哪里：

```text
Instruction: {{instruction}}
Step: {{step}}
Action History: {{history}}
```

发送前，`{{instruction}}` 替换为当前指令，`{{step}}` 替换为实际 step，`{{history}}` 替换为实际最近 10 个动作。删去占位符就不会额外注入该字段。instruction 内的占位符按普通文字保留，不递归替换。

动作历史属于正文。想自定义时，直接把正文中的历史改为例如：

```text
Action History: ['MOVE_FORWARD', 'TURN_LEFT']
```

从早到晚排列；空列表为 `[]`。允许的实际动作是 `STOP`、`MOVE_FORWARD`、`TURN_LEFT`、`TURN_RIGHT`。自定义文字会按原样发送，程序不会执行它来改变轨迹；若写成非标准列表，则不虚构结构化历史，以实际 `request.json` 为准。手写的历史会随正文沿用；需要每轮自动更新时恢复 `{{history}}`。

下方折叠的“实际发送内容与图文顺序”可检查替换后的正文，也会注明 instruction 是否被引用。默认不发送 SYSTEM 消息。

## 图片与含义怎样绑定

每张图和它的说明组成一张有序卡片。默认已有当前画面，展开“添加历史图片或上传图片”可以增加已经经过的 step 图像或参考图片。说明可以编辑，来源 step 与哈希不改写；移动卡片时，图片和说明一起换序。

模型接收到的 USER 消息内容依次是：

```text
完整正文（已替换 instruction、step 和 history）
Image 1 [step_000]. Observation before action at step 0. 你填写的含义说明
图片 1 的实际字节
Image 2 [upload_...]. User-uploaded reference image... 你填写的含义说明
图片 2 的实际字节
```

绑定方式是同一消息中相邻的“说明文字 + 图片”，并保留顺序、来源和字节哈希，不是把文字写进图片，也不是向模型传一个图片路径。它保证发送内容对应，模型是否正确理解含义需要实验判断。每轮最多 24 张图，上传支持 JPEG / PNG / WebP，单张最多 6 MB；可移除全部图片做纯文本实验。

## 从指定 episode、step 复跑

通常不用这个参数。完整跑完后发现问题，使用**新的 tag**，指定源跑次、episode 和 step：

```bash
python topics/manual_prompt/run.py \
  --episode_ids 17 --tag v4_ep17_step12_prompt --ui_port 8766 \
  --replay_from topics/manual_prompt/results/v4_manual_simple \
  --replay_step 12 \
  --description "从 episode 17 的 step 12 调整正文，观察后续影响"
```

`--replay_step 12` 指 **step 12 执行动作之前**，编号从 0 开始。程序不调用模型，先重放源跑次 step 0–11 已实际执行的动作，逐步核对位姿、观察图和评测状态；到 step 12 后暂停，等待你修改输入并提交。若指定 step 位于原来两个动作的中间，也会在该步产生一次新的决策。

若源 step 有模型请求，载入其 instruction、正文和确切输入图片，便于只改一个部分；若它沿用前一步的动作批次，则继承该次请求的编辑设置并将当前视角更新到指定 step。无可用请求时使用默认正文和当前画面。旧版自定义历史会转换进正文；非空 System prompt 的源请求会明确报错，不静默删掉内容。

复跑后恢复正常的“回复 → 执行动作批次 → 暂停”循环，整个 episode 仍是 **100 个导航动作 + 系统 STOP**；已有前缀计入预算，例如从 step 30 开始剩余 70 个导航动作。结束依旧由模型 STOP、人工 STOP 或预算 / 环境终止决定，不根据隐藏目标距离自动停止。

只想测试这一轮：提交一次，执行完动作再次暂停后点“强制 STOP”。之后换另一个新 tag，用相同源跑次和 step 再试。继续研究后续影响则按正常流程往下运行。

源记录必须为 v2，且具备指定 step 及其前缀的原始图像、状态和已执行动作。可使用 `new_baseline` 或 `manual_prompt` 的 v2 跑次；也可直接给源 episode 目录。源 repeat 默认 1，必要时加 `--replay_repeat 2`。当前每次复跑选择一个 episode，输出 repeat 为 1。环境配置和 split 必须与源跑次一致；核对失败中断并留证，不继续调用模型。

源跑次只读，结果写入新 tag。报告明确标出重放前缀与新决策；完整路径用于计算本条 episode 指标。它是人工干预诊断，不能当作独立自动导航的正式对照结果。

## 停止、续跑与目录

“强制 STOP”真实执行 STOP 并保存结果；等待时不调用模型，请求中则等待回复后放弃移动计划。动作批次中的 STOP 请求在当前动作后生效。未请求模型时不会创建假 call。

“暂停并退出”或 Ctrl+C 保留未完成状态，下次同 tag 从起点补跑；指定 step 复跑则重新重放源前缀。不是恢复上一次退出时的中间仿真状态。

同一 tag 是累计实验组，目录不自动加日期，启动时间写入 `launches.jsonl`。完成条目默认跳过；`--rerun_episode_ids 17` 强制重跑，旧尝试归档到 `attempts/`。代码 / 插件 / 模型 / 配置改变需新 tag，本次精简版默认 tag 为 `v4_manual_simple`，不要沿用此前 v2/v3 代码的 tag。

```text
results/<tag>/
  meta.json、launches.jsonl、summary.json、episodes.jsonl
  config_snapshot/                   # 环境配置、代码和插件快照
  episodes/<scene>_<episode>/
    episode.json、conversations.json  # 结果与 conversation → call 索引
    interventions/                   # 正式编辑、提交模板、备注、STOP、中断证据
      submissions/<id>.json
      replay.json                    # 仅复跑：源指纹、动作前缀、逐步核对结果
    steps/step_000/
      observation.jpg、step.json     # 每步独立图像、动作来源、执行前后状态
      calls/call_0000/               # 如本步请求模型
        request.json、prompt.txt、call.json、response.json
        inputs/、http_attempts/      # 确切发送图片、HTTP 重试
  attempts/                          # 被强制重跑 / 补跑归档的旧尝试
  web/                               # 所有网页构造中间数据
    episodes/<scene>_<episode>/repeat_XX/<尝试ID>/
      draft.json、preview.json、assets.json、uploads/
      final_rgb.jpg、final_frame.jpg、navigation.mp4（仅启用视频）
  logs/                              # 每次启动的详细终端日志
```

公共 step / call / conversation 格式仍与 `new_baseline` v2 对齐。重放动作标为 `action_source: replay`，没有新 call；指定 step 以后的调用正常留证。完整正文、请求和原始回复不复制到 HTML。`web/` 和 `logs/` 不参与报告证据哈希，草稿或日志更新不会产生新报告版本；正式提交、复跑核对和原始调用仍参与。

旧结果原样保留；旧 instruction-only 跑次使用 `--record_format legacy`，见 [README_legacy.md](README_legacy.md)。历史候选比较记录仍可在报告中查看，默认编辑器已移除该操作。

## 插件与验证

三个输入组件仍可插拔：后端 [inputs.py](inputs.py)，前端 [static/plugins/](static/plugins/)。`--editor_plugins instruction,prompt,images` 选择可见组件，隐藏不表示删除对应默认输入。实际构造函数同时用于预览和 API，不能只改展示而未改请求。

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s topics/manual_prompt/tests -v
```

测试使用假环境、假模型和临时目录。浏览器验收脚本 `tests/browser_qa.mjs` 只接受显式指定的 `fake-offline` / `http://unused` 工程跑次，不应在正式实验中自动提交。
