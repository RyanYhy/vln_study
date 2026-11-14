# Habitat episode 查看与脚本工具

## 在 Habitat 中查看 episode

`view_episode.py` 在真实 Habitat 仿真中用键盘控制相机，查看数据集 instruction、起始画面、环境与目标距离，并按需保存纯 RGB 截图。不调用模型 API，也不生成正式实验的跑次记录或 HTML。

需要原来能运行本项目仿真的 Python 环境、Habitat / habitat-lab、OpenCV、Pillow，以及 `data/` 下的 R2R-CE 任务和 MP3D 场景。图像窗口需要可用的桌面显示；仅转发网页端口不能显示 OpenCV 窗口。

```bash
cd .
python scripts/view_episode.py
```

当前使用 `config/vln_r2r.yaml`，脚本固定选择 `val_unseen`。前进距离与转角来自该配置，当前为 0.25 米 / 15°；脚本上限为 500 个动作。此上限属于手动查看器，与正式 baseline 的 50 步预算不同。

### 选择想看的 episode

当前没有命令行选 episode 的参数。先编辑 [view_episode.py](view_episode.py) 中的常量：

```python
TARGET_EPISODE_ID = 11  # 当前默认；改成想看的 episode ID
# TARGET_EPISODE_ID = None  # 按数据集顺序查看全部 episode
```

保存后重新运行脚本。编号指数据集的 `episode_id`，不是终端展示的列表序号。终端会打印场景和完整 instruction；图像窗口仅叠加 instruction 前 80 个字符。

### 键盘操作

先点击 `Habitat VLN Viewer` 图像窗口获得键盘焦点，再按键。每次按键执行一个离散动作，等待下一次按键，不会自动连续前进。

| 按键 | 当前行为 |
|---|---|
| W | 前进 `MOVE_FORWARD` |
| A | 左转 `TURN_LEFT` |
| D | 右转 `TURN_RIGHT` |
| S | 执行 `STOP`，结束当前 episode；若没有指定单条，则继续后续 episode |
| 空格 | 保存当前纯 RGB 截图，不推进仿真 |
| Q | 关闭环境与图像窗口并退出 |
| N | 代码意图是跳到下一条，但当前实现没有递增 episode 索引，会重新打开同一条；暂时使用 S 结束或 Q 退出后修改编号 |

达到环境终止条件或 500 步上限后也会结束当前条目。窗口会显示真实目标距离，供人工检查场景；这些信息不应作为零样本模型可见输入。

### 截图保存位置

```text
assets/view_episode_frames/
  ep11_step000.jpg
  ep11_step001.jpg
```

空间键保存当前传感器 RGB，JPEG quality 85，不含窗口上的文字与距离叠加。文件名只包含 episode ID 和 step，同一编号与步数再次保存会覆盖旧截图；需要保留多次探索时先复制到其他目录。此工具没有模型调用，截图不是某次 API 实际输入的证据。

## 另外两个网页工具

| 需求 | 工具与说明 |
|---|---|
| 从历史实验选择跑次、episode 并播放轨迹 | [实验 HTML 查看器 README](../tools/experiment_viewer/README.md)，`python3 -m tools.experiment_viewer serve`，默认 localhost:8765 |
| 实时逐轮修改 instruction，让模型选择并执行动作 | [Manual Prompt README](../topics/manual_prompt/README.md)，`python topics/manual_prompt/run.py --episode_ids 17 --tag window_v1 --ui_port 8766` |

## 其他脚本入口

以下命令也在项目根目录执行：

```bash
python scripts/keyboard_ctrl.py   # 另一套键盘人控仿真入口
python scripts/test_api.py        # API 连通性检查，会真实调用模型
python scripts/check_data.py      # 数据检查
```

各脚本参数以对应源码为准；上述 episode 选择方式专指 `view_episode.py`。
