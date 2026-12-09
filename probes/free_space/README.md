# free_space probe

离线诊断：哪种深度呈现能让 `qwen3-vl-plus` 更准地判断「前面 0.5 m 能不能走、哪边有 ≥1 m 开口」。

不是导航跑次，不出 SR，不进 `results.md` 版本表。

## 传感器（已核实）

- `depth_wide`：与 `rgb_sensor` 同位置同朝向，`hfov=120`，`normalize_depth=False` → **深度单位是米**，`max_depth=10`
- 相机离地高度：`rgb_sensor.position[1] = 1.25` m
- 还原位姿后重渲染 RGB 与原 `observation.jpg` 的 MAE 须 `< 8`（JPEG 压缩），否则中止

## 五种呈现

| 变体 | 内容 |
|---|---|
| `rgb` | 只有前视 RGB（对照） |
| `rgb_text` | RGB + 一行 `summary_text` |
| `rgb_map` | RGB + 可通行小图 |
| `rgb_depth` | RGB + 上色深度图 |
| `rgb_map_text` | RGB + 小图 + 文字 |

## 选 step

先 ep37 step 6–20、ep7 step 10–20；对候选算 navmesh truth，再挑约 20 个，堵/通大致各半。结果写 `steps.json`。

## 命令

```bash
cd .

# 单元测试（不需 Habitat GPU）
python -m unittest probes.free_space.tests.test_render

# 选 step（Habitat）
python probes/free_space/select_steps.py

# 调模型
python probes/free_space/probe.py --tag offline1

# 打分
python probes/free_space/score.py probes/free_space/results/<run_id>
```

API 从 `vln/.env` 读 `API_URL` / `API_KEY` / `API_MODEL`。

## 可视化

```bash
python probes/free_space/build_viewer.py probes/free_space/results/<run_id>
```

生成 `results/<run_id>/index.html`，用浏览器直接打开（图片用相对路径）。侧边栏可筛「误判能走 / 前进判错」，点 step 看 RGB、小图、上色深度和五种变体回复。

## 结果怎么读

`results/<run_id>/summary.json`：

- `forward_accuracy`：前进判断正确率
- `false_free_rate`：答案 blocked、模型说 free（最关心）
- `false_blocked_rate`：答案 free、模型说 blocked
- `open_precision` / `open_recall`：开口方向
- `depth_forward_agree_rate`：深度投影本身与 truth 的一致率（区分呈现问题 vs 投影问题）

离线分析写 `vln/docs/analyses/`。**选哪种呈现进闭环由用户决定**，助手不自挑。

## 第二阶段（用户选呈现之后）

`closed_loop/`：同一批 episode 上 50 步闭环；`human_scores/` 手工打分表。见 plan。
