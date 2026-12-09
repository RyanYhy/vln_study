# probe_free_space · offline1

离线判断诊断，不是导航结果。不出 SR，不进 `results.md` 版本表。

## 跑次

| 项 | 值 |
|---|---|
| 路径 | `vln/probes/free_space/results/2026-11-16_2014_offline1` |
| 可视化 | 同目录 [`index.html`](../../probes/free_space/results/2026-11-16_2014_offline1/index.html)（浏览器打开） |
| 模型 | `qwen3-vl-plus`，temperature 0 |
| steps | `vln/probes/free_space/steps.json`（20 个；forward free / blocked 各 10） |
| 来源跑次 | `vln/topics/v2-2_four_view/results/2026-11-09_1335_fifty` |
| episode | ep7（`x8F5xyUWy9e`）11 个 step；ep37（`zsNo4HB9uLZ`）9 个 step |
| 传感器 | `depth_wide` hfov 120，**深度单位米**（`normalize_depth=False`），相机高 1.25 m |
| RGB 核对 | 全部 step MAE &lt; 8（典型 0.6–2.4） |

## 五种变体打分

来源 `summary.json`。最关心 **误判能走率**（答案 blocked，模型说 free）。

| 变体 | 前进正确率 | 误判能走 | 误判堵住 | 开口精确率 | 开口召回 | 解析失败 |
|---|---:|---:|---:|---:|---:|---:|
| `rgb` | 0.75 | **0.25** | 0.00 | 0.34 | 0.47 | 0 |
| `rgb_text` | 0.70 | 0.25 | 0.05 | 0.31 | 0.23 | 0 |
| `rgb_map` | 0.65 | **0.35** | 0.00 | 0.40 | 0.61 | 0 |
| `rgb_depth` | **0.80** | **0.20** | 0.00 | 0.39 | 0.60 | 0 |
| `rgb_map_text` | 0.70 | 0.25 | 0.05 | 0.33 | 0.16 | 0 |

深度投影本身与 navmesh truth 的前进一致率：`depth_forward_agree_rate = 0.70`。

## 有价值的发现

1. **纯 RGB 已经会系统性地把堵住说成能走**（false_free 0.25）。没有变体在「误判堵住」上出问题（几乎全是 0）。
2. **上色深度图（`rgb_depth`）最好**：前进正确率 0.80，false_free 降到 0.20；开口召回也到 0.60。
3. **可通行小图（`rgb_map`）反而最差**：false_free 升到 0.35。模型会把小图里近处的灰格子读成「前面能走」，即使 truth 是顶墙。
4. **文字摘要（`rgb_text` / `rgb_map_text`）没有明显帮到前进判断**，开口召回还掉到 0.16–0.23（模型常只报一两个角，或跟错摘要）。
5. **投影 ≠ navmesh**：6/20 个 step 上深度投影说 blocked，但实际前进 ≥0.5 m（例如 ep37 step 6：navmesh 2.42 m，深度中线整列约 0.60 m 竖直面，投影 ahead=0）。摘要/小图会把这种步写成「0 m clear」，和答案冲突；这是呈现噪声，不是模型单独的问题。

## 典型错例

### A. 全员误判能走：ep7 step 11

- 路径：`.../steps/x8F5xyUWy9e_7_step011/`
- truth：`forward_ok=false`，`forward_free_m=0`，开口 `[-60,-45]`
- 深度 ahead ≈ 0.125 m
- 五种变体都答 `free`；`rgb` 理由写 corridor ahead is clear；`rgb_map` 说 grey floor directly ahead；`rgb_map_text` 即使摘要只有 0.12 m 仍写 free

### B. 深度与答案不一致但模型靠 RGB 答对：ep37 step 6

- 路径：`.../steps/zsNo4HB9uLZ_37_step006/`
- truth：free 2.42 m；深度投影 ahead=0（中线打到近处竖直面）
- 各变体仍答 `free`（与 truth 一致）。说明在「投影过黑」时，模型有时忽略小图/文字、仍信 RGB。

### C. 只有带文字的变体答对堵住：ep37 step 20

- truth：blocked（0.25 m），开口在右侧正角
- `rgb` / `rgb_depth` / `rgb_map` 说 free；`rgb_map_text` 说 blocked（跟了「0.00 m」摘要）

## 对下一步的建议（助手建议，未拍板）

- 这是约 20 个 step 的判断诊断，不能外推成导航 SR。
- 若只按离线表选呈现进闭环：**`rgb_depth` 相对 `rgb` 有一点好处；`rgb_map` 目前像在帮倒忙；纯文字不明显。** 最终选哪 1–2 种由用户定。
- 闭环前值得知道：小图/文字依赖的投影与 navmesh 有 30% 前进不一致；若选 `rgb_map*`，闭环里模型可能被错误摘要带偏，也可能像 step 6 那样忽略它。
- **不要自己开 `v2-2-1_free_space` 分支**；等用户看完本表并指定闭环变体。

## 停在这里（已搁置）

原计划请用户选 1–2 种进闭环。**2026-11-16 用户确认：** 上色深度肉眼难分地/障，离线提升有限，近处可通行先不管，后续再解决；不做闭环、不开分支。见 `vln_research/brainstorm.md` 同日条。
