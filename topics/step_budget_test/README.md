# Step Budget Test

专门测试疑似步数不足、需要更长运行时间才能确认终点的案例。可选任意一个或多个episode，设置100、150等导航动作上限。默认采用固定源动作前缀后继续的方式；也支持从起点完整重跑。

这个topic拥有独立评测循环和一份与创建时`new_baseline`完全相同的空间对齐policy。没有修改`src/evaluator.py`、`topics/new_baseline/`或Habitat配置文件；其他topic仍按原步数运行。每次创建新结果目录，源结果只读，不自动续跑或覆盖已有目录。

## 固定原轨迹后继续

在安装Habitat的环境中、仓库根目录运行。当前EP7的参考跑次是：

```bash
python topics/step_budget_test/run.py \
  --source_run topics/new_baseline/results/2026-10-13_1720_first_instruction_50 \
  --episode_ids 7 \
  --max_steps 100 \
  --tag ep7_max100
```

默认`--mode continue`：从同一起点回放源episode的导航动作，去掉原系统STOP，再继续运行策略。例如50步源前缀加最多50个后续动作，总导航上限100；不是再追加100步。每次模型仍最多给2个动作，沿用源跑次模型、API地址、split、动作历史长度和policy/config哈希。

原上限如果截断了一个两动作批次，尚未执行的动作也会保留，先执行它再请求模型。回放末尾会验证目标距离和oracle_success与源结果一致；不一致就终止，不继续请求模型。

**先检查而不运行模型：** 给上面的命令加`--dry_run`。该模式不导入Habitat、不创建结果目录、不请求API，也不会打印API key。

**多个案例：** 将`--episode_ids 7`改成`--episode_ids 7,100`，或用`--episode_range 7 10`。注意range表示连续编号，不是每三条指令取第一条。

**增加预算：** 使用`--max_steps 150`。该值包含回放前缀；达到上限时系统另执行一个STOP，所以最多会记录151个total_steps。模型提前STOP时不再继续。

固定前缀要求源episode正常完成、由步数上限停止，而且源配置和当前policy匹配。模型主动早停、API异常或缺少必要动作审计的源条目会被拒绝。已知旧`new_baseline`/`eval_spatial`跑次没有保存上限时按50推断；其他来源需要meta明确记录`max_steps`或`max_navigation_steps`。

## 从起点完整重跑

```bash
python topics/step_budget_test/run.py \
  --mode fresh \
  --episode_ids 7,100 \
  --max_steps 100 \
  --tag fresh_max100
```

可同时提供`--source_run`作为只读指标参考；此时默认继承源模型参数，但不回放源动作。没有source时，模型和API地址使用`.env`里的`API_MODEL`/`API_URL`或默认值。API key沿用项目`.env`。

完整重跑会从起点重新请求模型；前50步可能与原跑次不同，应同时对比路径，避免把模型输出波动全部归因于步数。固定前缀测试则直接回答“同一原轨迹多给步数后会怎样”，不能视为一次独立的完整模型评测。

## 输出与判断

```text
topics/step_budget_test/results/<时间>_<tag>/
  meta.json                 # 预算、模式、模型、选定EP、源哈希等
  source_snapshot.json      # 有参考跑次时：选定源记录的冻结快照
  episodes.jsonl            # 每条当前指标与停止来源
  summary.json              # 选定案例汇总、主动STOP成功数等
  comparison.json           # 源结果与测试结果的逐条对比
  failure.json              # 发生回放不一致/中断等异常时
  episodes/<scene>_<ep>/
    episode_summary.json    # 完整逐步位置、距离、位移、碰撞、动作来源
    navigation.mp4
    steps/step_050/
      frame.jpg
      turn/                 # 本次真正调用模型的审计
      source_turn/          # 回放阶段复制的源审计，非本次API请求
```

`termination_source`区分`model_stop`、`step_limit`、`api_error`、`environment_limit`。`action_origin`区分`source_replay`、`source_pending_batch`、`model`、`system_stop`、`api_error`。`model_calls`只统计本次策略调用，不含回放的历史请求或HTTP层重试。

`min_distance_to_goal`、`first_reach_after_step`、逐步距离用于分析到过成功范围后是否漏停。真实目标距离和碰撞数据仅作为诊断保存；本topic没有把这些信息加入模型输入，也没有改变policy。

只允许输出到本topic的`results/`下，并拒绝已有目录和源跑次目录。没有自动resume：中断后再次运行会创建新跑次，原中断结果保留。`--repeat 2`可重复测试所选案例；`--source_repeat`选择源跑次中的重复编号。

EP7原来success=1，但STOP来自50步系统上限。加长测试应检查是否正确主动STOP、是否继续走出3m成功范围，或是否仍耗尽预算，不能仅凭原SR判断步数不足。

## 验证

```bash
python3 -m unittest discover -s topics/step_budget_test/tests -v
```

这些检查不用GPU或模型API，覆盖源数据只读、输出隔离、多episode选择、可变步数、固定前缀一致性、未执行批次恢复和停止来源。真实评测需要可运行Habitat的GPU环境。
