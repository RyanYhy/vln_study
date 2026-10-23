# v1_subinstruction

从 `eval_spatial` 复制。开局把 instruction 抽成有序 sub-instruction；每步先看图更新已走过前缀，并留下一句场景事实给下一步的进度判断。走路仍是居中再前进。最后一项标成 passed 后不再走路，直接 `STOP`。名单不和原文逐字核对。

一条 episode 的调用顺序、原始提示词和 Episode 1 的实例见 [流程.md](流程.md)。

## 运行

```bash
cd .
python topics/v1_subinstruction/run.py --episode_ids 1,2,3 --tag v1
```

结果写入 `topics/v1_subinstruction/results/<run_id>/`。
