# Spatial CN（中文空间对齐）

中文 Prompt，强调视角相对道路中央的对齐分析后再决策。

## 运行

```bash
cd .
python topics/spatial_cn/run.py --episode_ids 1 --max_episodes 1 --tag v1
# 默认会生成 navigation.mp4；不需要视频时加 --no-save_video
```

## 输出结构

```text
topics/spatial_cn/results/2026-08-28_1646_v1/
  meta.json
  summary.json
  episodes.jsonl
  episodes/<scene>_<ep>/
    init_rgb.jpg
    navigation.mp4      # 由各步 frame.jpg 合成（默认开启）
    episode_summary.json
    steps/step_012/
      frame.jpg
      turn/
        prompt.txt
        manifest.json
        inputs/00_current.jpg
        response.json
```

## 改 Prompt

只编辑 [`policy.py`](policy.py) 中的 `SpatialCnPolicy.build_turn()`。
