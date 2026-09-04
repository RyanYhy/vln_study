# Eval Spatial Stages（指令只解析一次）

从 [`eval_spatial_stop`](../eval_spatial_stop/) 分叉。居中规则和近景 STOP 仍在看图那一步；**额外**在每条 episode 的 `step_id==0` 先做一次**纯文本**解析（不传图），把 instruction 拆成阶段列表。之后看图 prompt 不再塞整段原文，只给当前阶段和下一阶段预告。三个字段和预告禁令见 [当前阶段.md](当前阶段.md)。

对照问题：短局部指令是否比整段原文更好用（台球室近窗、提前宣告子目标完成）。不包含路口高层决策。

解析失败则退回「整段指令 = 唯一阶段」。

## 运行

```bash
cd .
python topics/eval_spatial_stages/run.py --episode_ids 1,2,3 --tag stages_v1
python topics/eval_spatial_stages/run.py --episode_ids 16,17,18 --tag stages_billiard
```

建议对照几何：Ep1–3（卧室）、Ep8–9（大厅）、Ep10–12（拱门）、Ep16–18（台球室窗/电视）。

## 审计

每个 API 步的 `steps/step_XXX/turn/extra.json` 含阶段列表、本次 `stage_event`、解析原文（`parse.prompt` / `parse.raw_response`）。视频 reason 前缀形如 `[stage 1/4 continue]`。

## 改 Prompt

- 解析：[`policy.py`](policy.py) 的 `_build_parse_prompt()`
- 看图：同文件 `_build_prompt_body()`
