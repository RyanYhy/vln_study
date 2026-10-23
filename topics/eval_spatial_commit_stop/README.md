# Eval Spatial Commit Stop（预知剩余动作后盲执行再 STOP）

从 [`eval_spatial`](../eval_spatial/) 分叉。居中规则不动，只改终点怎么停：

- 看图时**不许**输出 `STOP`
- 最后地标还远 / 在中距：`mode=approach`，最多 2 个动作（和 spatial 一样）
- 地标已经在身前比较近：`mode=commit`，用**这一张图**估还要多少动作（可超过 2 个）
- 系统把这串动作执行完，**不再传图**，最后自动 `STOP`

对照：拱门 Ep10–12（`eval_spatial` `2134` 看见拱门就停 / 走过圈；`eval_spatial_stop` 近景话术仍早停）。

## 运行

```bash
cd .
python topics/eval_spatial_commit_stop/run.py --episode_ids 10,11,12 --tag commit_stop_arch
```

## 审计

commit 那一步的 `steps/step_XXX/turn/extra.json` 含 `mode`、`remaining_actions`、`blind_steps`。视频 reason 前缀形如 `[commit remaining=6]`。盲执行的后续步没有新的 `turn/`，只有 `frame.jpg`。

## 改 Prompt

只编辑 [`policy.py`](policy.py)。
