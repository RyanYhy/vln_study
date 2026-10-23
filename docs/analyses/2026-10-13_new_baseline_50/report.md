# New Baseline：50个episode原始数据分析报告

跑次：2026-10-13_1720_first_instruction_50；数据快照：2026-10-13T20:30:19.862113+08:00（北京时间）；模型：qwen3-vl-plus；val_unseen；每个任务组三条指令只取第一条。

结论：当前50个episode均已正常完成，6个导航成功、44个导航失败。主要问题是路线/阶段跟踪不足、受阻后重复动作及停止判断失准。成功6个中仅EP85主动STOP；其余5个成功依靠50步上限强制STOP。3个失败到过成功范围但继续走开，4个失败提前主动STOP，37个失败从未进入成功范围并耗尽步数。

## 1. 数据口径与验证方法

本报告分析最新补跑后的有效结果：episodes.jsonl 50行、50个唯一episode，execution_status均为completed、api_failures均为0。EP130旧的9步格式错误跑次保留在attempts/，没有重复计入本次50条结果。EP115另有一个0步中断历史，也不计入当前结果。

成功条件来自config/vln_r2r.yaml与本地Habitat代码：执行STOP且到目标的可行路径距离严格小于3.0m；oracle_success=1表示途中至少一次进入该范围，并不表示精确经过目标坐标，也不保证完成全部指令。早停定义为模型在50个导航动作前主动STOP且success=0。51个total_steps表示50个导航动作加1个系统STOP；不能把这种STOP算作模型主动停止。

逐条检查了汇总指标、episode_summary.json、全部1217条保存的模型调用回复及关键图像。另用保存动作做无模型调用的CPU离线回放，恢复位置、逐步距离、碰撞和移动量；为无渲染环境加载静态碰撞网格并按原半径/高度构建navmesh。50条回放的success、SPL、oracle_success和最终距离均与原记录完全相等（最大误差0）。回放轨迹是恢复诊断数据，不是原始运行时保存的逐步坐标。

日志step从0计数。表中“进入范围step”指执行该编号动作之后的状态；图中横轴为已执行动作数，比日志编号加1。前进受阻定义为MOVE_FORWARD后3D位置变化小于0.02m；重度受阻指至少一半前进动作满足该条件。碰撞可能伴随侧滑和部分前进，因此不能把collision直接等同于完全卡住。失败机制说明中，“疑似/可能”是结合回复、图像和轨迹的解释，不是人工标注的因果证明。

## 2. 总体指标与结果分布

| 指标 | 结果 |
| --- | --- |
| 正常完成 / 预期 | 50 / 50（100%） |
| 导航成功 / 失败 | 6 / 44（12% / 88%） |
| Oracle Success | 9 / 50（18%） |
| 平均SPL | 0.116413 |
| 平均终点距离 | 8.803m |
| 平均执行步数 | 48.92（含STOP） |
| 系统50步强制停止 | 45 / 50（90%）；其中成功5、失败40 |
| 模型主动停止 | 5 / 50（10%）；其中成功1、失败4 |
| 范围内漏停损失 | 3个episode，SR相对同轨迹Oracle上限少6个百分点 |
| 当前有效记录API/无效动作错误 | 0；旧EP130错误已由补跑替换 |
| 保存的模型调用回复 | 1217条；不代表包括HTTP重试在内的请求总数 |

| 互斥分类 | 数量 | episode编号 |
| --- | --- | --- |
| 主动停止成功 | 1 | 85 |
| 系统停止成功 | 5 | 7、58、106、127、136 |
| 提前停止失败 | 4 | 16、37、112、118 |
| 到过目标但漏停 | 3 | 1、10、121 |
| 未到目标且耗尽步数 | 37 | 4、13、19、22、25、28、31、34、40、43、46、49、52、55、61、64、67、70、73、76、79、82、88、91、94、97、100、103、109、115、124、130、133、139、142、145、148 |

![左：互斥分类；右：途中最近距离与停止时距离，虚线为3m。](overview.png)

左：互斥分类；右：途中最近距离与停止时距离，虚线为3m。

同一条已保存轨迹上，如果用真实目标距离选择理想停止时刻，最多能把9个Oracle成功转成成功，即18%。这只是评估上界，不是可部署策略，也不能证明只修STOP就一定能提升到18%；仍有41条轨迹未到成功范围，需要改善导航本身。

## 3. 成功的是哪6个episode

| EP | 场景 | 步数 | 最近/最终距离m | SPL | 停止来源 | 进入范围后step |
| --- | --- | --- | --- | --- | --- | --- |
| 7 | x8F5xyUWy9e | 51 | 0.886 / 0.886 | 1.000 | 系统上限 | 41–50 |
| 58 | TbHJrupSAjP | 51 | 1.841 / 2.810 | 0.970 | 系统上限 | 33–50 |
| 85 | zsNo4HB9uLZ | 29 | 2.517 / 2.517 | 1.000 | 模型主动 | 25–28 |
| 106 | TbHJrupSAjP | 51 | 2.069 / 2.069 | 1.000 | 系统上限 | 40–50 |
| 127 | EU6Fwq7SyZv | 51 | 2.928 / 2.928 | 1.000 | 系统上限 | 42–50 |
| 136 | zsNo4HB9uLZ | 51 | 0.386 / 1.173 | 0.851 | 系统上限 | 27–50 |

EP85（29步、2.52m）是最完整的停止判断正例：模型识别“浅米色沙发和多个枕头”，主动停止。EP7、58、106、127、136最后的模型回复仍要求移动或转向，随后被系统强制STOP。因此这些指标成功不能直接证明模型掌握了终点确认。EP127最近也仅2.93m，且有22次连续转向，属于阈值范围内的指标成功，路径语义仍有明显问题。

![成功episode的起点、中段、停止前图像；5/6成功来自系统停止。](successful.jpg)

成功episode的起点、中段、停止前图像；5/6成功来自系统停止。

## 4. 哪些是提前停止

| EP | STOP日志step / 总步数 | 最近/最终距离m | 原始回复和判断 |
| --- | --- | --- | --- |
| 16 | 2 / 3 | 8.607 / 8.607 | 只转左两次，没有前进；看到窗户即判断“stop by the window已达成”。忽略先转身、经过台球桌。 |
| 37 | 36 / 37 | 5.200 / 5.260 | 宣称已站在卧室门口；最终图像仍大面积贴墙，仅局部可见卧室/床。可能选错门或未真正走到目标门。 |
| 112 | 32 / 33 | 3.978 / 3.978 | 看见餐桌和椅子就称已到餐区；此前有门框受阻，视觉可见不等于进入目标位置。 |
| 118 | 48 / 49 | 3.329 / 4.362 | 宣称已进入第二卧室门口；实际曾更接近后又走远。可能混淆第一/第二卧室或门口位置。 |

共同模式：以“看到目标类型”代替“按顺序完成路线并到达目标位置”。EP16是最明显的同类物体误认；EP112是可见性与到达混淆；EP118可能涉及第二个门/第二个房间的计数记忆。EP118虽然只差2个导航动作就到上限，仍属于模型主动早停，而非系统停止。延长预算本身不会挽救已经主动STOP的病例。

![4个早停失败的起点、中段和停止前图像。](early_stop.jpg)

4个早停失败的起点、中段和停止前图像。

## 5. 哪些到过成功范围却没有停下来

| EP | 首次进入/最后在范围的动作step | 最近距离 / 对应动作step | 范围内模型观察次数 | 最终距离m |
| --- | --- | --- | --- | --- |
| 1 | 39–46 | 2.868 / 41 | 4 | 3.373 |
| 10 | 16–42 | 0.115 / 27 | 13 | 4.333 |
| 121 | 15–39 | 0.454 / 27 | 13 | 5.475 |

EP1：step39执行后进入范围，step41执行后最近2.868m；step47执行后离开，最终3.373m。范围内的4次模型观察（step40、42、44、46）仍在对齐长桌/玻璃门并前进。它是轻微越过3m边界的漏停，不能表述为精确经过目标坐标。

EP10：step16执行后进入范围，step27执行后最近0.115m；step43执行后离开，最终4.333m。在step28看到的状态已离目标约0.12m，原始回复仍说“路径对称、前方开阔”，输出两次MOVE_FORWARD。范围内有13次模型观察，远多于一次两动作批次的观察间隔。

EP121：step15执行后进入范围，step27执行后最近0.454m；step40执行后离开，最终5.475m。step28回复继续将对称拱廊解释成“朝厨房前进”；范围内13次观察均未STOP。指令后半段“左转、离开厨房并停止”缺少阶段确认。

共同模式：局部通道对齐和“前方可走”压过了到达判断；模型反复把已经走过的路线阶段解释成尚未完成。全部3条都在范围内多次收到新图像，所以漏停不能主要归因于单次执行2动作导致没有观察到成功点。

![3条漏停轨迹的逐步距离曲线；橙点是在成功范围内仍请求模型的时刻。](missed_stop_distances.png)

3条漏停轨迹的逐步距离曲线；橙点是在成功范围内仍请求模型的时刻。

![3条漏停轨迹：首次范围内模型观察、最近点、最终停止位置。](missed_stop_examples.jpg)

3条漏停轨迹：首次范围内模型观察、最近点、最终停止位置。

## 6. 共同失败模式：受阻、转向循环和路线阶段混淆

| 重度受阻EP | 几乎不动 / 前进次数 | 实际累计移动m | 最长连续受阻前进次数 | 最终距离m |
| --- | --- | --- | --- | --- |
| 22 | 33/40 | 1.173 | 29 | 9.313 |
| 31 | 42/50 | 2.217 | 42 | 7.928 |
| 40 | 37/49 | 2.712 | 37 | 13.922 |
| 61 | 22/26 | 0.717 | 1 | 7.819 |
| 70 | 20/25 | 0.995 | 1 | 15.889 |
| 79 | 19/24 | 1.104 | 1 | 6.173 |
| 115 | 29/36 | 0.953 | 23 | 5.845 |

7个重度受阻episode：22、31、40、61、70、79、115，全部失败。全批1485次MOVE_FORWARD中253次移动不足2cm（17.0%），620次被标为碰撞（41.8%，可能仍有侧滑）。EP31从step8起42次连续无效前进；EP40从step13起37次；EP115把窗帘亮缝当出口，step6–28连续23次无效前进。EP61、70、79则在“转向一次＋前进一次”循环中反复受阻。

重要输入限制：policy.py每轮只给当前一张RGB图和最近10个动作，没有历史图像、实际位移、碰撞结果或独立路线进度状态。虽然提示词要求“连续前进图像没变化就转向”，模型无法直接比较上一轮图像。因此重复说“路径通畅”不是可靠的运动成功反馈。已有模拟器碰撞指标可以用于脱困，但当前未输入模型。

| 连续转向≥8次的EP | 总转向次数 | 最长连续转向 | 结果 |
| --- | --- | --- | --- |
| 4 | 21 | 9 | 未到目标且耗尽步数 |
| 13 | 22 | 12 | 未到目标且耗尽步数 |
| 28 | 35 | 11 | 未到目标且耗尽步数 |
| 46 | 39 | 28 | 未到目标且耗尽步数 |
| 52 | 34 | 17 | 未到目标且耗尽步数 |
| 55 | 19 | 8 | 未到目标且耗尽步数 |
| 115 | 14 | 8 | 未到目标且耗尽步数 |
| 127 | 37 | 22 | 系统停止成功 |

8条出现至少8次连续原地转向，其中7条失败，EP127虽指标成功也有22次连续转向。EP46在step22–49连续28次转向，几乎只围绕墙面寻找开口；EP145没有长连续转向，却25次重复右转＋前进，累计转375度，形成绕圈。EP109累计移动7.46m而净位移仅0.28m，体现路线回绕。转向次数本身不能证明失败原因，需结合轨迹与原始图像。

14条失败的最终距离比起点增加超过1m：25、28、31、43、55、67、73、82、91、94、130、133、142、145。EP91增加6.93m、EP82增加5.54m，是明显走远病例。EP100最近3.36m、EP118最近3.33m、EP112最近3.98m是未进入3m范围的近失误，应与“到过目标但漏停”分开。

提示词将强制空间对齐放在首位，却没有显式保存“当前执行第几个子指令、已经经过哪个门/房间”。原始回复中，EP127到step49仍重新要求最初的180度转身；EP10/121贴近目标时仍认为要继续进入目标区域；EP16直接跳过前置路径。这共同支持“阶段跟踪不足”的解释。单轮两动作批次里常含TURN+FORWARD，前进发生在转向后的新图像尚未观察时，也会放大局部纠偏错误，但本报告未用对照实验量化该影响。

![EP31持续受阻、EP46原地转向、EP115窗帘误判、EP145右转前进绕圈的图像证据。](failure_examples.jpg)

EP31持续受阻、EP46原地转向、EP115窗帘误判、EP145右转前进绕圈的图像证据。

## 7. 场景差异与输出格式

| 场景 | 样本数 | 成功/总数 | Oracle个数 | 平均终距m | 成功EP |
| --- | --- | --- | --- | --- | --- |
| 2azQ1b91cZZ | 11 | 0/11 | 2 | 9.20 | — |
| EU6Fwq7SyZv | 1 | 1/1 | 1 | 2.93 | 127 |
| QUCTc6BB5sX | 9 | 0/9 | 0 | 11.35 | — |
| TbHJrupSAjP | 7 | 2/7 | 2 | 8.17 | 58、106 |
| X7HyMhZNoso | 3 | 0/3 | 0 | 5.47 | — |
| oLBMNvg9in8 | 4 | 0/4 | 0 | 9.17 | — |
| x8F5xyUWy9e | 3 | 1/3 | 1 | 4.16 | 7 |
| zsNo4HB9uLZ | 12 | 2/12 | 3 | 9.26 | 85、136 |

zsNo4HB9uLZ成功2/12，TbHJrupSAjP成功2/7；2azQ1b91cZZ为0/11但有2条Oracle成功，凸显漏停/阶段问题；QUCTc6BB5sX为0/9且无Oracle成功，导航路径问题更突出。场景样本少、任务长度与指令复杂度不同，不能据此断言场景本身具有普遍难度排序。

当前1217条保存回复中1206条按JSON解析，11条由正则兜底恢复，涉及EP25、40、58、73、76、91、118；常见问题是多写一个右花括号。兜底仍恢复有效动作，因此最新记录没有API错误。旧EP130的TURN_LEFT!被转成STOP确实是格式问题，但最新EP130已重跑到51步仍失败，不能用旧格式问题解释当前44个导航失败。

## 8. 建议的改进与下一轮验证

| 优先级 | 改进 | 对应证据与验证 |
| --- | --- | --- |
| P0 | 在评估输出中直接保存逐步位置、距离、碰撞、位移、停止来源及最小距离。 | 本次需要离线重建；下一轮可直接统计卡住、漏停、回绕，并保留原始动作/回复。 |
| P1 | 维护明确的子指令进度与已经过的门/房间，STOP前确认终点类型和已完成路径。 | 重点复测早停16/37/112/118、漏停1/10/121与阶段重置127；记录SR、OSR及主动STOP成功率。 |
| P1 | 提供前一轮图像/近期多帧以及实际前进成功或碰撞反馈，连续受阻时触发脱困。 | 复测22/31/40/61/70/79/115；评价无效前进占比和最长受阻段，不只看最终success。 |
| P2 | 转向后先观察再决定前进；识别周期性转向与右转前进绕圈，保留有限方向记忆。 | 复测46/52/109/145/148；与当前2动作批次做对照，检查是否改善而非仅变慢。 |
| P2 | 把步数上限作为单独实验变量，比较50与100/150步。 | 当前90%由上限停止，但卡住和错路会浪费更长预算；需同时比较距离改善与重复动作。 |
| P2 | 对无效动作做明确校验、受控清洗或重请求；保留STOP的来源。 | 旧130说明标点会触发STOP；不要让格式失败被当作模型主动完成。 |

以上均为待验证建议，本次未修改策略或调用模型重评。调试图中真实目标距离和Oracle信息仅用于离线评估；把这些真实终点信息直接用于在线STOP会改变任务设定，不能当作正常策略改进。当前数据只支持解释性假设，具体提升需保持同一50条指令和环境做对照，并报告重复运行波动。

## 9. 50个episode逐条报表

表内“受阻F”是移动不足2cm的前进次数/总前进次数；最近距离来自已验证回放；分析为观测证据与可能原因。全部记录当前均正常completed。

| EP | 分类 | 步数 | 最近m | 最终m | 受阻F | 主要观察/可能原因 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 到过目标但漏停 | 51 | 2.87 | 3.37 | 3/35 | 到过成功范围但漏停；后段把玻璃门/长桌当作继续前进方向，离开地毯目标区域。 |
| 4 | 未到目标且耗尽步数 | 51 | 9.45 | 9.91 | 7/29 | 楼梯/栏杆附近回绕：累计移动3.89m，净位移0.63m；29次前进中7次几乎不动，最后仍在讨论上楼。 |
| 7 | 系统停止成功 | 51 | 0.89 | 0.89 | 7/49 | 直行路径有效，最后进入成功范围；模型始终要求继续前进，成功依赖第50步系统STOP。 |
| 10 | 到过目标但漏停 | 51 | 0.12 | 4.33 | 0/47 | 从目标0.12m处继续直行，错过入口的停止机会；进入范围后有13次模型观察机会仍未停。 |
| 13 | 未到目标且耗尽步数 | 51 | 7.02 | 7.02 | 0/28 | 有明显向目标推进，但20次左转、2次右转占用动作预算；最终距水槽7.02m，路径/阶段选择仍不足。 |
| 16 | 提前停止失败 | 3 | 8.61 | 8.61 | 0/0 | 起点窗户误认成终点窗户：只左转两次、没有前进，就宣称到达；忽略转身和经过台球桌的前置步骤。 |
| 19 | 未到目标且耗尽步数 | 51 | 11.10 | 13.35 | 0/32 | 没有完成绕沙发—厨房—楼梯旁拱门的路线；最接近仍11.10m，最后比起点更远，疑似错误走廊/房间。 |
| 22 | 未到目标且耗尽步数 | 51 | 8.32 | 9.31 | 33/40 | 门口受阻仍持续前进：40次前进33次不足2cm；step21–49连续29次几乎不动，却反复说路径通畅。 |
| 25 | 未到目标且耗尽步数 | 51 | 12.71 | 16.93 | 0/26 | 路线方向偏离：终点比起点远4.22m；没有抵达厨房另一端的长木桌，局部对齐未保证全局路线。 |
| 28 | 未到目标且耗尽步数 | 51 | 11.02 | 12.05 | 0/15 | 35/50个导航动作是转向；在墙角/门口反复调整，未能完成出门、经过楼梯和浴室的路径。 |
| 31 | 未到目标且耗尽步数 | 51 | 6.36 | 7.93 | 42/50 | 全程50次前进、零转向；step8–49连续42次移动不足2cm，图像几乎不变，楼梯通行受阻后没有脱困。 |
| 34 | 未到目标且耗尽步数 | 51 | 6.07 | 7.71 | 1/27 | 床/床头柜附近反复纠偏：27次前进13次碰撞或侧滑，23次转向；未能进入另一卧室门口。 |
| 37 | 提前停止失败 | 37 | 5.20 | 5.26 | 0/20 | 提前把局部可见的卧室门认成目标位置；停止时仍距目标5.26m，之前有多次贴墙/遮挡和12次前进碰撞。 |
| 40 | 未到目标且耗尽步数 | 51 | 13.92 | 13.92 | 37/49 | 厨房附近持续撞住：49次前进37次不足2cm；step13–49连续37次几乎不动，未完成后续走廊和卧室路线。 |
| 43 | 未到目标且耗尽步数 | 51 | 9.51 | 15.07 | 0/36 | 厨房—餐厅分支选择疑似错误；虽累计移动8.58m，却最终比目标初距多4.11m，未定位到灯旁终点。 |
| 46 | 未到目标且耗尽步数 | 51 | 8.08 | 8.08 | 0/11 | 39/50动作是转向，step22–49连续28次原地转向；墙面/控制面板视野循环，未定位浴室入口。 |
| 49 | 未到目标且耗尽步数 | 51 | 9.59 | 9.59 | 1/39 | 有向目标推进但不充分；39次前进22次碰撞或侧滑，路径效率偏低，最终仍距目标9.59m。 |
| 52 | 未到目标且耗尽步数 | 51 | 13.26 | 13.65 | 1/16 | 34/50动作是转向，最长连续17次；净位移不足1m，厨房/钟表附近方向搜索消耗预算。 |
| 55 | 未到目标且耗尽步数 | 51 | 12.72 | 17.63 | 4/31 | 没有保持厨房—小房间—卧室的阶段顺序；终点比起点远4.65m，表现为走错分支而非单纯漏停。 |
| 58 | 系统停止成功 | 51 | 1.84 | 2.81 | 0/34 | 已进入成功范围后仍进行空间纠偏；最终2.81m，靠系统STOP判成功，模型未主动确认终点。 |
| 61 | 未到目标且耗尽步数 | 51 | 7.82 | 7.82 | 22/26 | 浴室/走廊入口严重受阻：26次前进22次不足2cm，累计移动0.72m；转一下再前进的循环未脱困。 |
| 64 | 未到目标且耗尽步数 | 51 | 4.46 | 5.68 | 0/29 | 楼梯任务有推进但没有到平台；最接近4.46m，最终退回5.68m，疑似楼梯方向/分支理解偏差。 |
| 67 | 未到目标且耗尽步数 | 51 | 12.07 | 14.67 | 1/34 | 厨房吧台—餐桌—休息区路线未完成；最接近12.07m，最终比起点远2.03m，局部开阔方向选择偏离目标。 |
| 70 | 未到目标且耗尽步数 | 51 | 15.48 | 15.89 | 20/25 | 入口附近严重受阻：25次前进20次不足2cm，实际累计移动不足1m；多房间任务未真正展开。 |
| 73 | 未到目标且耗尽步数 | 51 | 7.30 | 12.12 | 0/25 | 前进与转向各25次，位置不断调整但路线偏离；最终比起点远4.82m，未落实餐厅—沙发—客厅阶段。 |
| 76 | 未到目标且耗尽步数 | 51 | 6.61 | 9.03 | 0/42 | 走了10.35m但最终距离几乎等于起点；没有识别室外门右转及第二餐区，表现为阶段/分支混淆。 |
| 79 | 未到目标且耗尽步数 | 51 | 6.04 | 6.17 | 19/24 | 浴室出口附近严重受阻：24次前进19次不足2cm，累计移动1.10m，未走到第二个左侧门。 |
| 82 | 未到目标且耗尽步数 | 51 | 13.15 | 18.69 | 0/37 | 持续沿错误路线走远：最终18.69m，比起点远5.54m；右转后的卧室分支或床目标未识别。 |
| 85 | 主动停止成功 | 29 | 2.52 | 2.52 | 0/26 | 唯一模型主动STOP并成功的案例；正确识别等待区浅米色沙发及枕头，step28停止。 |
| 88 | 未到目标且耗尽步数 | 51 | 8.98 | 9.86 | 4/28 | 餐桌/多重门口附近路径选择和碰撞影响推进：28次前进15次碰撞或侧滑，未到第二餐区门口。 |
| 91 | 未到目标且耗尽步数 | 51 | 5.70 | 12.63 | 0/34 | 进入卧室后没有正确转入浴室；累计移动7.75m但离目标增加6.93m，是本批走远最明显的案例。 |
| 94 | 未到目标且耗尽步数 | 51 | 13.20 | 17.27 | 0/32 | 有少量接近后又走远；18次左转却未完成走廊尽头卧室门定位，最终比起点远3.34m。 |
| 97 | 未到目标且耗尽步数 | 51 | 4.01 | 6.11 | 0/31 | 曾接近到4.01m但未进3m范围，随后走远到6.11m；厨房转角/目标桌定位不足。 |
| 100 | 未到目标且耗尽步数 | 51 | 3.36 | 3.66 | 0/33 | 接近但没有达到成功阈值：最近3.36m、最终3.66m；转向较多，50步预算结束前未完成台阶/植物附近定位。 |
| 103 | 未到目标且耗尽步数 | 51 | 6.94 | 6.94 | 2/28 | 床和门口附近反复左转；28次前进15次碰撞或侧滑，未定位浴室内厕所，最近仍6.93m。 |
| 106 | 系统停止成功 | 51 | 2.07 | 2.07 | 1/34 | 路线推进后最终位于成功范围内；最后仍试图对齐卧室/走廊，STOP由系统触发。 |
| 109 | 未到目标且耗尽步数 | 51 | 5.70 | 8.25 | 1/38 | 楼梯/走廊路线发生回绕：累计移动7.46m，净位移仅0.28m；曾到5.70m后又回到8.25m。 |
| 112 | 提前停止失败 | 33 | 3.98 | 3.98 | 5/15 | 把“看见餐桌和椅子”当作“已经进入餐区”；step32提前STOP，仍距目标3.98m，门框附近曾有受阻。 |
| 115 | 未到目标且耗尽步数 | 51 | 5.63 | 5.85 | 29/36 | 将窗帘/亮缝当可穿行出口；36次前进29次不足2cm，step6–28连续23次几乎不动，始终没离开起点附近。 |
| 118 | 提前停止失败 | 49 | 3.33 | 4.36 | 1/21 | 提前把当前卧室/门口认成“第二个卧室门口”；最近3.33m后又走远到4.36m，27次左转说明路线阶段可能混淆。 |
| 121 | 到过目标但漏停 | 51 | 0.45 | 5.47 | 0/44 | 从目标0.45m处继续直行；进入范围后有13次模型观察机会仍未停，一直把拱廊方向解释为朝厨房前进。 |
| 124 | 未到目标且耗尽步数 | 51 | 9.03 | 9.03 | 2/23 | 27/50动作是左转，实际累计移动3.97m；卧室—办公室—走廊两次右转的阶段顺序未落实。 |
| 127 | 系统停止成功 | 51 | 2.93 | 2.93 | 0/13 | 最终2.93m依靠系统STOP成功，但37次转向且最长连续22次；后期重新要求执行最初180度转身，暴露阶段遗忘。 |
| 130 | 未到目标且耗尽步数 | 51 | 5.85 | 10.70 | 0/26 | 最新补跑无API错误，但未走到楼下左侧门；最终10.70m，比起点远4.64m。旧跑次TURN_LEFT!格式错误另行归档。 |
| 133 | 未到目标且耗尽步数 | 51 | 8.40 | 12.74 | 0/22 | 28/50动作是转向，路线偏离楼梯后的走廊尽头右转目标；最终比起点远4.34m。 |
| 136 | 系统停止成功 | 51 | 0.39 | 1.17 | 0/46 | 沿走廊直行有效，最近0.39m；持续前进到第50步仍在1.17m范围内，系统STOP判成功。 |
| 139 | 未到目标且耗尽步数 | 51 | 12.08 | 13.14 | 1/24 | 26次转向、24次前进，拱门/餐桌附近纠偏多；最接近仍12.08m，未完成镜子旁走廊路线。 |
| 142 | 未到目标且耗尽步数 | 51 | 5.22 | 6.53 | 0/34 | 34次前进28次碰撞或侧滑，实际累计移动仅3.31m；虽非完全原地卡住，门口/柜台通行效率明显偏低。 |
| 145 | 未到目标且耗尽步数 | 51 | 7.16 | 8.49 | 3/25 | 25组TURN_RIGHT+MOVE_FORWARD重复，累计右转375度；移动4.60m、净位移1.25m，局部纠偏形成绕圈而非路线推进。 |
| 148 | 未到目标且耗尽步数 | 51 | 8.75 | 8.97 | 6/16 | 34/50动作是转向，16次前进15次碰撞或侧滑，累计移动不足1m；床旁/墙角重复纠偏未能脱困。 |

## 10. 数据文件与复核方式

episodes_analysis.csv：50条可筛选明细，包括开始/最小/最终距离、进入范围步号、前进/转向/受阻/碰撞计数、路线长度、净位移、原始指令与分析。steps_replay.csv：2446条逐步回放记录。source_snapshot.json：本次50条原始指标与1217条回复的冻结快照；replay.json：恢复轨迹和原始指标对照误差。

源episodes.jsonl SHA256：663869f9034003f68d76ac3b55f4fd28777aa84155a7accc129cb7231e7d4484。报告生成前已冻结数据；之后如再次强制重跑，本报告不自动改变。复现：在仓库根目录运行 python docs/analyses/2026-10-13_new_baseline_50/replay_actions.py，再运行 python3 docs/analyses/2026-10-13_new_baseline_50/build_report.py。回放不调用模型接口。

## 附录：逐条指令、停止依据与原始数据链接

### EP 1 · 到过目标但漏停

指令：Exit the bedroom and turn left. Walk straight passing the gray couch and stop near the rug.

判断：到过成功范围但漏停；后段把玻璃门/长桌当作继续前进方向，离开地毯目标区域。

最后模型调用：step48，MOVE_FORWARD, MOVE_FORWARD。回复理由：Viewpoint is roughly centered: the long wooden table runs down the middle of the frame, walls on left and right are symmetric, and the distant glass doors are centered. The path ahead is clear with no immediate obstacles, so moving forward twice is appropriate to progress toward the rug area beyond the couch.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/zsNo4HB9uLZ_1/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/zsNo4HB9uLZ_1/steps/step_048/turn/response.json)

关键原始证据：step42模型观察时距目标2.868m；[回复文件](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/zsNo4HB9uLZ_1/steps/step_042/turn/response.json)。

```json
{"actions": ["TURN_LEFT", "MOVE_FORWARD"], "reason": "The current viewpoint is biased to the right: the large mirrored wall and glass doors dominate the right side of the frame, while the left side shows a long white cabinet and framed pictures. The central path (toward the distant glass doors) is not centered — it's shifted left of image center, indicating we are angled rightward. To realign toward the center of the corridor leading to the exit, a 15-degree left turn is needed first. After turning, the path should be more centered, allowing forward movement toward the exit."}
```

### EP 4 · 未到目标且耗尽步数

指令：Walk up the flight of stairs to the top. Turn and follow the railing into the bedroom area. Walk towards the closet.

判断：楼梯/栏杆附近回绕：累计移动3.89m，净位移0.63m；29次前进中7次几乎不动，最后仍在讨论上楼。

最后模型调用：step48，MOVE_FORWARD, MOVE_FORWARD。回复理由：Viewpoint is roughly centered with the staircase and hallway ahead clearly visible; the railing is on the left and the open hallway extends straight ahead, indicating alignment with the path. Moving forward will continue ascending the stairs toward the upper level as instructed.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/TbHJrupSAjP_4/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/TbHJrupSAjP_4/steps/step_048/turn/response.json)

### EP 7 · 系统停止成功

指令：Go straight past the pool. Walk between the bar and chairs.  Stop when you get to the corner of the bar.  That's where you will wait.

判断：直行路径有效，最后进入成功范围；模型始终要求继续前进，成功依赖第50步系统STOP。

最后模型调用：step48，MOVE_FORWARD, MOVE_FORWARD。回复理由：Viewpoint is roughly centered: the bar counter is on the left, and a textured wall with a radiator is on the right; the central hallway ahead is open and aligned with the image center. No significant bias left or right, and the path forward is clear toward the doorway in the distance. Proceeding forward to approach the bar area as instructed.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/x8F5xyUWy9e_7/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/x8F5xyUWy9e_7/steps/step_048/turn/response.json)

### EP 10 · 到过目标但漏停

指令：Walk into the living room and keep walking straight past the living room. Then walk into the entrance under the balcony. Wait in the entrance to the other room.

判断：从目标0.12m处继续直行，错过入口的停止机会；进入范围后有13次模型观察机会仍未停。

最后模型调用：step48，MOVE_FORWARD, MOVE_FORWARD。回复理由：Viewpoint is centered within the arched doorway, with the path ahead (including the rug and bookshelves) symmetrically framed. The corridor is clear and leads directly into the living room as per the instruction; moving forward is safe and aligned with the goal.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/2azQ1b91cZZ_10/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/2azQ1b91cZZ_10/steps/step_048/turn/response.json)

关键原始证据：step28模型观察时距目标0.115m；[回复文件](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/2azQ1b91cZZ_10/steps/step_028/turn/response.json)。

```json
{"actions": ["MOVE_FORWARD", "MOVE_FORWARD"], "reason": "Viewpoint is centered: the arched entryway and circular floor pattern are symmetrically framed, with equal wall visibility on left and right. The path ahead is open toward the central doorway, and no obstacles block forward movement. Continuing forward aligns with the instruction to walk straight through the living room area."}
```

### EP 13 · 未到目标且耗尽步数

指令：Walk passed the dining table and continue towards the kitchen. Walk through the kitchen passed the counters and stove and stop near the sink.

判断：有明显向目标推进，但20次左转、2次右转占用动作预算；最终距水槽7.02m，路径/阶段选择仍不足。

最后模型调用：step48，MOVE_FORWARD, MOVE_FORWARD。回复理由：Viewpoint is roughly centered: the kitchen island and counters are symmetrically positioned on left and right, and the distant kitchen area (including sink region) lies along the central axis of the image; the path ahead is clear with no immediate obstacles, so moving forward is safe and aligned with the goal of progressing through the kitchen toward the sink.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/zsNo4HB9uLZ_13/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/zsNo4HB9uLZ_13/steps/step_048/turn/response.json)

### EP 16 · 提前停止失败

指令：turn round and walk past the billiard table, walk straight on, stop by the window.

判断：起点窗户误认成终点窗户：只左转两次、没有前进，就宣称到达；忽略转身和经过台球桌的前置步骤。

最后模型调用：step2，STOP。回复理由：The current viewpoint shows a window on the right with a clear outdoor view, and the instruction says to 'stop by the window'. The window is directly in view and occupies a large portion of the right side of the frame, indicating we have reached the target location. No further movement is needed.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/2azQ1b91cZZ_16/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/2azQ1b91cZZ_16/steps/step_002/turn/response.json)

关键原始证据：step2模型观察时距目标8.607m；[回复文件](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/2azQ1b91cZZ_16/steps/step_002/turn/response.json)。

```json
{"actions": ["STOP"], "reason": "The current viewpoint shows a window on the right with a clear outdoor view, and the instruction says to 'stop by the window'. The window is directly in view and occupies a large portion of the right side of the frame, indicating we have reached the target location. No further movement is needed."}
```

### EP 19 · 未到目标且耗尽步数

指令：Walk through the living room around the backside of the couches. Walk into the kitchen area and walk along the barstools and countertop. Continue ahead towards the arched entryway that leads to a hall beside the stairs.

判断：没有完成绕沙发—厨房—楼梯旁拱门的路线；最接近仍11.10m，最后比起点更远，疑似错误走廊/房间。

最后模型调用：step48，TURN_RIGHT, MOVE_FORWARD。回复理由：The current viewpoint is biased to the left: the ornate mirror and dining table dominate the left side of the frame, while the right side shows more open space with curtains and a decorative plant. The distant arched window/entryway is not centered—it appears shifted right, indicating we are angled leftward. To align toward the center path leading toward the arched entryway (per instruction), a 15-degree right turn is needed first. After turning, the path ahead (toward the arched opening) should be clearer for forward movement.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/QUCTc6BB5sX_19/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/QUCTc6BB5sX_19/steps/step_048/turn/response.json)

### EP 22 · 未到目标且耗尽步数

指令：Walk past the bed, through the doorway.  You'll go past the top of the stairs and a mirror.  Keep going, through the white door.  You'll be in a bedroom.  Stop and wait just inside that room.

判断：门口受阻仍持续前进：40次前进33次不足2cm；step21–49连续29次几乎不动，却反复说路径通畅。

最后模型调用：step49，MOVE_FORWARD, MOVE_FORWARD。回复理由：Viewpoint is roughly centered with the doorway visible in the middle of the frame; the path ahead is clear into the bedroom, and we are still approaching the white door per instruction. Moving forward to enter the room.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/TbHJrupSAjP_22/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/TbHJrupSAjP_22/steps/step_049/turn/response.json)

### EP 25 · 未到目标且耗尽步数

指令：Walk through the small room with a lounge chair and dresser. Turn the corner and walk passed the sink. Walk into the kitchen area through the door on the other end. Stop near the long wooden dining table with pictures on the wall next to it.

判断：路线方向偏离：终点比起点远4.22m；没有抵达厨房另一端的长木桌，局部对齐未保证全局路线。

最后模型调用：step48，TURN_LEFT, MOVE_FORWARD。回复理由：Viewpoint is biased to the right — the right wall (with blinds) occupies significantly more of the frame than the left wall, and the corridor opening is not centered. Turning left 15 degrees will help align with the centerline of the path; after correction, moving forward is safe as the hallway appears open ahead.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/zsNo4HB9uLZ_25/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/zsNo4HB9uLZ_25/steps/step_048/turn/response.json)

### EP 28 · 未到目标且耗尽步数

指令：Exit the room through the door on the right. Walk past the stairs and the bathroom and enter the room with the cardboard boxes. Stop by the doorway on the left that leads to the living room.

判断：35/50个导航动作是转向；在墙角/门口反复调整，未能完成出门、经过楼梯和浴室的路径。

最后模型调用：step49，TURN_LEFT, TURN_LEFT。回复理由：The current viewpoint shows a very narrow, almost edge-on view of a corner or wall junction, with the right side dominating the frame and minimal visible path ahead — indicating severe bias to the right. No clear corridor or doorway is visible, so two consecutive left turns (30 degrees total) are needed to reorient toward an open path and locate the intended route (door on the right, then past stairs/bathroom).

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/oLBMNvg9in8_28/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/oLBMNvg9in8_28/steps/step_049/turn/response.json)

### EP 31 · 未到目标且耗尽步数

指令：Go to the plant
Go to the rope
Go to the steamroom door
Go to the table.

判断：全程50次前进、零转向；step8–49连续42次移动不足2cm，图像几乎不变，楼梯通行受阻后没有脱困。

最后模型调用：step48，MOVE_FORWARD, MOVE_FORWARD。回复理由：Viewpoint is basically centered—the corridor and distant doorway are aligned with the image center, and walls on both sides appear roughly symmetrical. The path ahead is clear with visible steps leading upward toward the doorway, so moving forward is safe and appropriate to progress toward the target.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/x8F5xyUWy9e_31/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/x8F5xyUWy9e_31/steps/step_048/turn/response.json)

关键原始证据：step48模型观察时距目标7.928m；[回复文件](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/x8F5xyUWy9e_31/steps/step_048/turn/response.json)。

```json
{"actions": ["MOVE_FORWARD", "MOVE_FORWARD"], "reason": "Viewpoint is basically centered—the corridor and distant doorway are aligned with the image center, and walls on both sides appear roughly symmetrical. The path ahead is clear with visible steps leading upward toward the doorway, so moving forward is safe and appropriate to progress toward the target."}
```

### EP 34 · 未到目标且耗尽步数

指令：Move past the bed into the hallway. Go past the bookcase and wait in the doorway of the other bedroom.

判断：床/床头柜附近反复纠偏：27次前进13次碰撞或侧滑，23次转向；未能进入另一卧室门口。

最后模型调用：step48，TURN_RIGHT, MOVE_FORWARD。回复理由：The current viewpoint is biased to the left — the bed and wall occupy the left side of the frame, while the right side shows open space and a hallway entrance. To align with the center of the path leading into the hallway, a 15-degree right turn is needed first. After realigning, moving forward will progress toward the hallway past the bed.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/TbHJrupSAjP_34/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/TbHJrupSAjP_34/steps/step_048/turn/response.json)

### EP 37 · 提前停止失败

指令：Turn right and walk straight until you are standing in a bedroom door, then stop.

判断：提前把局部可见的卧室门认成目标位置；停止时仍距目标5.26m，之前有多次贴墙/遮挡和12次前进碰撞。

最后模型调用：step36，STOP。回复理由：The current view shows a partially open doorway with a bedroom visible inside (bed and window in background), indicating we are standing at the bedroom door as instructed. No further movement is needed.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/zsNo4HB9uLZ_37/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/zsNo4HB9uLZ_37/steps/step_036/turn/response.json)

关键原始证据：step36模型观察时距目标5.260m；[回复文件](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/zsNo4HB9uLZ_37/steps/step_036/turn/response.json)。

```json
{"actions": ["STOP"], "reason": "The current view shows a partially open doorway with a bedroom visible inside (bed and window in background), indicating we are standing at the bedroom door as instructed. No further movement is needed."}
```

### EP 40 · 未到目标且耗尽步数

指令：Walk into the kitchen area. Walk by the sink and oven. Walk straight into the hallway. turn right into the little room. Turn left and walk into the bedroom. Stop by the corner of the bed.

判断：厨房附近持续撞住：49次前进37次不足2cm；step13–49连续37次几乎不动，未完成后续走廊和卧室路线。

最后模型调用：step48，MOVE_FORWARD, MOVE_FORWARD。回复理由：正则兜底未保留reason；见原始回复。

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/zsNo4HB9uLZ_40/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/zsNo4HB9uLZ_40/steps/step_048/turn/response.json)

关键原始证据：step48模型观察时距目标13.922m；[回复文件](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/zsNo4HB9uLZ_40/steps/step_048/turn/response.json)。

```json
{"actions": ["MOVE_FORWARD", "MOVE_FORWARD"], "reason": "Viewpoint is roughly centered: the kitchen counter and hallway entrance are symmetrically positioned on the right, and the living area (sofa, TV) occupies the left side evenly. The path into the hallway is clear and directly ahead. Continuing forward aligns with the instruction to walk straight into the hallway after passing the sink and oven (which are visible on the right kitchen counter)."}}
```

### EP 43 · 未到目标且耗尽步数

指令：Go into the kitchen area. Turn left. Take the first right into the dining area. Walk past the dining table. Stop left of the tall lamp with a white lampshade.

判断：厨房—餐厅分支选择疑似错误；虽累计移动8.58m，却最终比目标初距多4.11m，未定位到灯旁终点。

最后模型调用：step48，MOVE_FORWARD, MOVE_FORWARD。回复理由：Viewpoint is roughly centered: the arched corridor ahead is symmetrically framed, with walls on left and right occupying similar proportions; the distant wooden door is centered in the frame. The path is clear and leads toward the kitchen area as per instruction, so moving forward is appropriate.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/2azQ1b91cZZ_43/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/2azQ1b91cZZ_43/steps/step_048/turn/response.json)

### EP 46 · 未到目标且耗尽步数

指令：Finish climbing the stairs and walk straight through the doorway in front of you.  You'll be a bedroom at that point.  Turn right and walk across the room next to the bed to the doorway on your right.  Turn right and walk though the closet into the bathroom.  Stop in front of the toilet in the bathroom.

判断：39/50动作是转向，step22–49连续28次原地转向；墙面/控制面板视野循环，未定位浴室入口。

最后模型调用：step48，TURN_RIGHT, TURN_RIGHT。回复理由：The current viewpoint shows a plain wall with a control panel on the left side, indicating the camera is facing almost directly into a wall and is severely biased to the left (no path visible ahead). To find the open path—likely the doorway to the bathroom as per instruction—we need to turn right. Since the wall dominates the frame and no corridor or doorway is visible, two consecutive right turns (30 degrees total) are required to reorient toward the likely direction of the bathroom entrance.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/X7HyMhZNoso_46/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/X7HyMhZNoso_46/steps/step_048/turn/response.json)

### EP 49 · 未到目标且耗尽步数

指令：Walk through the kitchen passed the sink and around the corner out into the hallway. Walk into the arched entry well to the left of the stairwell. Continue into the room with the armchair and bed.

判断：有向目标推进但不充分；39次前进22次碰撞或侧滑，路径效率偏低，最终仍距目标9.59m。

最后模型调用：step48，MOVE_FORWARD, MOVE_FORWARD。回复理由：Viewpoint is roughly centered: the arched entryway on the left and the glass-paned doors on the right are symmetrically positioned, and the distant hallway extends straight ahead. The path is clear with no immediate obstacles, so moving forward is safe and aligns with progressing toward the arched entry well to the left of the stairwell.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/QUCTc6BB5sX_49/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/QUCTc6BB5sX_49/steps/step_048/turn/response.json)

### EP 52 · 未到目标且耗尽步数

指令：Take a right at the large clock and travel straight through the kitchen, when you see the thermostat on the wall you are right next to the washroom.

判断：34/50动作是转向，最长连续17次；净位移不足1m，厨房/钟表附近方向搜索消耗预算。

最后模型调用：step48，TURN_RIGHT, MOVE_FORWARD。回复理由：The current viewpoint is biased to the left — the left side shows a window with blinds and curtain occupying significant frame width, while the right side is mostly wall with a framed picture; the path ahead is not centered. To align toward the center of the corridor/path (likely continuing rightward per instruction), a 15-degree right turn is needed first. After turning, the path should open up for forward movement toward the kitchen.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/zsNo4HB9uLZ_52/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/zsNo4HB9uLZ_52/steps/step_048/turn/response.json)

### EP 55 · 未到目标且耗尽步数

指令：Walk between the two counters in the kitchen and into another small room off the kitchen. Exit that room and make a slight right then another right. and wait in the bedroom.

判断：没有保持厨房—小房间—卧室的阶段顺序；终点比起点远4.65m，表现为走错分支而非单纯漏停。

最后模型调用：step48，TURN_LEFT, TURN_LEFT。回复理由：The current image is extremely blurred and shows a narrow vertical slit—likely a partially open door or tight passage—with the left side dominated by a dark surface and the right by a bright wall, indicating severe right bias. To recenter toward the path (likely the doorway), two consecutive left turns (30 degrees total) are needed to face the opening properly before any forward movement.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/zsNo4HB9uLZ_55/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/zsNo4HB9uLZ_55/steps/step_048/turn/response.json)

### EP 58 · 系统停止成功

指令：In the entry way go up the stairs and in the hallway at the top take a left and go past the dining room into the entry way with the stairs on the right side and stop right between the bottom of the first stair and the console table on the left.

判断：已进入成功范围后仍进行空间纠偏；最终2.81m，靠系统STOP判成功，模型未主动确认终点。

最后模型调用：step48，TURN_RIGHT, MOVE_FORWARD。回复理由：The current viewpoint is biased to the left — the white-framed glass door and shelving unit dominate the left side of the frame, while the right side shows more open space with a potted plant, dining table, and distant double doors. To align with the center of the path (toward the double doors), a 15-degree right turn is needed first. After realigning, moving forward will progress toward the hallway beyond the dining area, consistent with the instruction to go past the dining room into the entryway with stairs on the right.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/TbHJrupSAjP_58/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/TbHJrupSAjP_58/steps/step_048/turn/response.json)

### EP 61 · 未到目标且耗尽步数

指令：Walk out of the bathroom passed the sink and shower. Walk down the hallway through the arch ed entry and circular tiled room. Turn and walk into the bedroom with hanging curtains wooden bed frame.

判断：浴室/走廊入口严重受阻：26次前进22次不足2cm，累计移动0.72m；转一下再前进的循环未脱困。

最后模型调用：step48，TURN_RIGHT, MOVE_FORWARD。回复理由：The current viewpoint is heavily biased to the left — the mirror and sink occupy most of the left side, while the right side shows a narrow passage with a wall edge close to the camera. This indicates we are too far left relative to the path center. To align toward the hallway exit (past sink and shower), a 15-degree right turn is needed first; then, once aligned, move forward into the opening.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/2azQ1b91cZZ_61/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/2azQ1b91cZZ_61/steps/step_048/turn/response.json)

### EP 64 · 未到目标且耗尽步数

指令：Go forward and make a left to the bottom of the stairs. Head up the steps and go left to head up the second set of steps. Wait near the stair landing.

判断：楼梯任务有推进但没有到平台；最接近4.46m，最终退回5.68m，疑似楼梯方向/分支理解偏差。

最后模型调用：step48，TURN_LEFT, MOVE_FORWARD。回复理由：The current viewpoint is biased to the right: the left side shows a staircase and wall edge occupying less frame width, while the right side shows more open room (rug, fireplace, lamp) and the doorway ahead is shifted left of center. To align with the central path toward the stairs and doorway, a left turn is needed first. After turning left 15°, the path toward the stairs should become more centered, allowing forward movement.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/oLBMNvg9in8_64/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/oLBMNvg9in8_64/steps/step_048/turn/response.json)

### EP 67 · 未到目标且耗尽步数

指令：Face the walkway with a kitchen counter with bar stools on the right and large windows on the other side and walk past them towards a large dining table  Turn to the sitting area and stop.

判断：厨房吧台—餐桌—休息区路线未完成；最接近12.07m，最终比起点远2.03m，局部开阔方向选择偏离目标。

最后模型调用：step48，TURN_RIGHT, MOVE_FORWARD。回复理由：The current viewpoint is biased to the left: the bookshelf and wall occupy the left side prominently, while the right side shows more open space with windows and a counter area. To align with the walkway described (kitchen counter with bar stools on the right, large windows on the other side), I need to turn right to center the path. After turning right 15 degrees, the view should better face the intended walkway, allowing forward movement toward the dining table.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/QUCTc6BB5sX_67/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/QUCTc6BB5sX_67/steps/step_048/turn/response.json)

### EP 70 · 未到目标且耗尽步数

指令：Go through living room, through the door on the to the right, through the den, through the dining to, to the outdoor foyer. Stop before going outside.

判断：入口附近严重受阻：25次前进20次不足2cm，实际累计移动不足1m；多房间任务未真正展开。

最后模型调用：step48，TURN_LEFT, MOVE_FORWARD。回复理由：The current viewpoint is severely biased to the right — the right side shows a dark, close wall occupying most of the frame, while the left reveals a lit interior space with visible wall features (thermostat, switches, orange light). This indicates we are facing nearly parallel to the right wall, not centered on the path. To realign toward the open passage (likely to the left), two consecutive left turns would be ideal, but per constraints we can only output up to 2 actions and must prioritize correction before forward motion; however, one TURN_LEFT is insufficient given the severity, so we do TURN_LEFT first, then MOVE_FORWARD only if after turning the path opens — but since we must output 2 actions now and the image suggests immediate need to reorient, we choose TURN_LEFT (to begin correcting) and then MOVE_FORWARD *only if* the turn reveals forward progress; however, rule 1 says do not move forward when not centered — but since we’re outputting two actions, and the first is TURN_LEFT to correct bias, the second is conditional: in practice, after TURN_LEFT, the next view may allow forward motion. Given the extreme right bias, safest is two left turns, but we are limited to 2 actions and cannot assume the second turn will be allowed without seeing result. Re-evaluating: the image shows almost no forward path — just a narrow slit between walls. That suggests we are wedged. Rule 1: if wall/obstacle very close directly ahead, do not move forward — must turn. Since the slit is narrow and likely not traversable, and right side dominates, we need to turn left. One TURN_LEFT may not suffice, but per instruction we can output two actions; alternating is prohibited, so we do TURN_LEFT, then TURN_LEFT again to get 30° correction. Yes — severe right bias warrants two left turns. So: ['TURN_LEFT', 'TURN_LEFT']

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/2azQ1b91cZZ_70/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/2azQ1b91cZZ_70/steps/step_048/turn/response.json)

### EP 73 · 未到目标且耗尽步数

指令：Turn around and go past the dining area, turn to the right and past the couch.  Then go down the hall way a little bit and then turn left into the living room.  Stop right there and wait.

判断：前进与转向各25次，位置不断调整但路线偏离；最终比起点远4.82m，未落实餐厅—沙发—客厅阶段。

最后模型调用：step49，TURN_LEFT, TURN_LEFT。回复理由：正则兜底未保留reason；见原始回复。

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/zsNo4HB9uLZ_73/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/zsNo4HB9uLZ_73/steps/step_049/turn/response.json)

### EP 76 · 未到目标且耗尽步数

指令：Walk through the doorway into the dining room and walk straight back to the door leading outside. When you get to the door make a right and walk down the hallway. Walk straight down the hall and wait in the doorway of another dining area.

判断：走了10.35m但最终距离几乎等于起点；没有识别室外门右转及第二餐区，表现为阶段/分支混淆。

最后模型调用：step48，MOVE_FORWARD, MOVE_FORWARD。回复理由：Viewpoint is roughly centered: the open doorway ahead is aligned with the image center, and left/right walls (fireplace on left, console table and wall on right) are symmetrically positioned. The corridor beyond is clear and leads toward the next doorway; continuing forward aligns with the instruction to walk straight through the doorway into the dining room.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/2azQ1b91cZZ_76/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/2azQ1b91cZZ_76/steps/step_048/turn/response.json)

### EP 79 · 未到目标且耗尽步数

指令：Exit the bathroom and walk down the hall to the second doorway on your left.  Turn left and enter the room through that doorway.

判断：浴室出口附近严重受阻：24次前进19次不足2cm，累计移动1.10m，未走到第二个左侧门。

最后模型调用：step48，TURN_RIGHT, MOVE_FORWARD。回复理由：The current viewpoint is heavily biased to the left — the bathroom mirror and vanity dominate the left side of the frame, while the right side shows a narrow sliver of wall/doorframe, indicating we are facing almost parallel to the wall on the left. To exit the bathroom, we need to turn right to align toward the hallway entrance visible in the reflection (center-right of mirror). A single 15-degree right turn is insufficient due to severe left bias, so we perform TURN_RIGHT first; after that, we expect the hallway opening to become visible and then move forward.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/2azQ1b91cZZ_79/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/2azQ1b91cZZ_79/steps/step_048/turn/response.json)

### EP 82 · 未到目标且耗尽步数

指令：Turn right, walk straight through the arched door way, continue straight stop beside the bed.

判断：持续沿错误路线走远：最终18.69m，比起点远5.54m；右转后的卧室分支或床目标未识别。

最后模型调用：step48，MOVE_FORWARD, MOVE_FORWARD。回复理由：Viewpoint is roughly centered: the arched doorway ahead is symmetrically framed, with walls and openings on left and right appearing balanced. The path through the arch is clear and leads toward the next room; continuing forward aligns with the instruction to walk straight through the arched doorway.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/QUCTc6BB5sX_82/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/QUCTc6BB5sX_82/steps/step_048/turn/response.json)

### EP 85 · 主动停止成功

指令：Go past a display case, through a hallway with an eye chart, into the waiting area, and stop in front of a light beige couch with six pillows.

判断：唯一模型主动STOP并成功的案例；正确识别等待区浅米色沙发及枕头，step28停止。

最后模型调用：step28，STOP。回复理由：(1) The viewpoint is centered on a spacious waiting area with a light beige couch visible directly ahead, featuring multiple pillows (including orange, black, and beige). (2) The instruction specifies stopping in front of a light beige couch with six pillows — the couch in view matches this description, and we are already positioned to face it directly, indicating the target has been reached.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/zsNo4HB9uLZ_85/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/zsNo4HB9uLZ_85/steps/step_028/turn/response.json)

关键原始证据：step28模型观察时距目标2.517m；[回复文件](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/zsNo4HB9uLZ_85/steps/step_028/turn/response.json)。

```json
{"actions": ["STOP"], "reason": "(1) The viewpoint is centered on a spacious waiting area with a light beige couch visible directly ahead, featuring multiple pillows (including orange, black, and beige). (2) The instruction specifies stopping in front of a light beige couch with six pillows — the couch in view matches this description, and we are already positioned to face it directly, indicating the target has been reached."}
```

### EP 88 · 未到目标且耗尽步数

指令：Go through the wooden doors to the dining area. Walk past the dining table to the glass and wood doors beyond. Turn right and go through the doors to the vestibule. Stop at the doors leading to a second dining area.

判断：餐桌/多重门口附近路径选择和碰撞影响推进：28次前进15次碰撞或侧滑，未到第二餐区门口。

最后模型调用：step48，TURN_RIGHT, MOVE_FORWARD。回复理由：The current viewpoint is severely biased to the left — the left side shows a dark wall/doorframe occupying most of the frame, while the right side reveals an open arched corridor. To align with the center of the path leading toward the dining area, a 15-degree right turn is needed first; after realigning, move forward into the visible corridor.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/2azQ1b91cZZ_88/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/2azQ1b91cZZ_88/steps/step_048/turn/response.json)

### EP 91 · 未到目标且耗尽步数

指令：enter bedroom, proceed into bathroom.

判断：进入卧室后没有正确转入浴室；累计移动7.75m但离目标增加6.93m，是本批走远最明显的案例。

最后模型调用：step48，TURN_LEFT, MOVE_FORWARD。回复理由：Viewpoint is severely biased to the right — the right side shows a large window with outdoor view dominating the frame, while the left wall is narrow and close, indicating the agent is facing too far right. To realign toward the center of the indoor path (likely toward the bedroom entrance), a 15-degree left turn is needed first; after correction, moving forward will progress toward the target.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/TbHJrupSAjP_91/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/TbHJrupSAjP_91/steps/step_048/turn/response.json)

### EP 94 · 未到目标且耗尽步数

指令：Walk forward, take a left around the corner and walk all the way to the end of the hallway, and stop at the door before the bedroom.

判断：有少量接近后又走远；18次左转却未完成走廊尽头卧室门定位，最终比起点远3.34m。

最后模型调用：step48，TURN_LEFT, MOVE_FORWARD。回复理由：Current viewpoint is biased to the right — the right wall dominates the frame and the hallway opening is shifted left of center. To align with the centerline of the path leading toward the bedroom door, a 15-degree left turn is needed first. After correction, the corridor ahead will be centered and clear for forward movement.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/QUCTc6BB5sX_94/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/QUCTc6BB5sX_94/steps/step_048/turn/response.json)

### EP 97 · 未到目标且耗尽步数

指令：Walk towards the hallway to the left of the refrigerator. Keep walking straight and wait by the wooden table with some white appliances to the right.

判断：曾接近到4.01m但未进3m范围，随后走远到6.11m；厨房转角/目标桌定位不足。

最后模型调用：step48，MOVE_FORWARD, MOVE_FORWARD。回复理由：Viewpoint is roughly centered: the hallway opening ahead is in the center of the image, with symmetrical kitchen counters on left and right. The path to the hallway (left of refrigerator, as per instruction) is clearly visible and unobstructed. Continuing forward aligns with the goal of approaching the wooden table with white appliances on the right.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/QUCTc6BB5sX_97/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/QUCTc6BB5sX_97/steps/step_048/turn/response.json)

### EP 100 · 未到目标且耗尽步数

指令：Exit massage room, turn left, go down the steps, walk to the pool, climb up to steps and stop beside the plants.

判断：接近但没有达到成功阈值：最近3.36m、最终3.66m；转向较多，50步预算结束前未完成台阶/植物附近定位。

最后模型调用：step48，TURN_LEFT, MOVE_FORWARD。回复理由：Viewpoint is severely biased to the right — the left wall dominates the frame and the open space/doorway is far to the right, indicating a significant rightward heading error. Two consecutive left turns are not allowed per rules, so we apply one TURN_LEFT (15°) to begin correcting toward center, then MOVE_FORWARD once alignment improves slightly; however, since only one TURN_LEFT is permitted before reassessing, and the path ahead is partially visible after correction, we choose TURN_LEFT followed by MOVE_FORWARD to progress while recentering.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/x8F5xyUWy9e_100/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/x8F5xyUWy9e_100/steps/step_048/turn/response.json)

### EP 103 · 未到目标且耗尽步数

指令：Exit the bedroom, enter the bathroom, wait at the toilet.

判断：床和门口附近反复左转；28次前进15次碰撞或侧滑，未定位浴室内厕所，最近仍6.93m。

最后模型调用：step48，MOVE_FORWARD, MOVE_FORWARD。回复理由：Viewpoint is roughly centered: the arched doorway ahead is symmetrically framed, and walls on left and right appear balanced. The path leads toward a visible interior space (likely the bathroom), with no immediate obstacles. Continuing forward aligns with progressing toward the toilet.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/QUCTc6BB5sX_103/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/QUCTc6BB5sX_103/steps/step_048/turn/response.json)

### EP 106 · 系统停止成功

指令：Exit the closet, turn right and Exit the bedroom, turn right,  go straight to the end of the bed, turn right, stop outside the bathroom door.

判断：路线推进后最终位于成功范围内；最后仍试图对齐卧室/走廊，STOP由系统触发。

最后模型调用：step49，TURN_LEFT, MOVE_FORWARD。回复理由：The current viewpoint is severely biased to the right — the right wall dominates the frame, and the left side shows a bedroom with a bed and cat, indicating the path continues leftward. To align with the center of the hallway/path leading out of the bedroom, a left turn is required. Since the bias is significant, one 15-degree left turn may not be sufficient to center the view, but per rules we can only output up to two actions; thus, TURN_LEFT first to begin reorientation, then MOVE_FORWARD if the next view permits.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/TbHJrupSAjP_106/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/TbHJrupSAjP_106/steps/step_049/turn/response.json)

### EP 109 · 未到目标且耗尽步数

指令：Keep walking down the stairs past several doorways and wait at the entrance to a room with a glass painting.

判断：楼梯/走廊路线发生回绕：累计移动7.46m，净位移仅0.28m；曾到5.70m后又回到8.25m。

最后模型调用：step48，MOVE_FORWARD, MOVE_FORWARD。回复理由：Viewpoint is roughly centered: the hallway extends straight ahead with symmetrical wall features and doorways on both sides; the distant passage aligns with the image center. No immediate obstacles block forward progress, and the instruction requires continuing down the stairs past doorways, so moving forward is appropriate.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/oLBMNvg9in8_109/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/oLBMNvg9in8_109/steps/step_048/turn/response.json)

### EP 112 · 提前停止失败

指令：Walk to the other side of the patio and enter the building through the sliding glass doors turn right and wait in the dining area.

判断：把“看见餐桌和椅子”当作“已经进入餐区”；step32提前STOP，仍距目标3.98m，门框附近曾有受阻。

最后模型调用：step32，STOP。回复理由：Viewpoint is centered and the dining area is clearly visible ahead, with a large table and chairs; the instruction was to 'wait in the dining area', which has been reached.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/X7HyMhZNoso_112/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/X7HyMhZNoso_112/steps/step_032/turn/response.json)

关键原始证据：step32模型观察时距目标3.978m；[回复文件](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/X7HyMhZNoso_112/steps/step_032/turn/response.json)。

```json
{"actions": ["STOP"], "reason": "Viewpoint is centered and the dining area is clearly visible ahead, with a large table and chairs; the instruction was to 'wait in the dining area', which has been reached."}
```

### EP 115 · 未到目标且耗尽步数

指令：turn around and exit the closet. walk into the bedroom through the door on the right. turn left and go into the bathroom.

判断：将窗帘/亮缝当可穿行出口；36次前进29次不足2cm，step6–28连续23次几乎不动，始终没离开起点附近。

最后模型调用：step49，TURN_RIGHT, TURN_RIGHT。回复理由：Viewpoint is severely biased to the left — the left wall and closet interior dominate the frame, while the right side shows only a narrow gap with curtains. To face the center of the path (likely the doorway ahead), two consecutive right turns (30 degrees total) are needed to reorient toward the open passage visible through the curtains.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/2azQ1b91cZZ_115/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/2azQ1b91cZZ_115/steps/step_049/turn/response.json)

关键原始证据：step49模型观察时距目标5.845m；[回复文件](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/2azQ1b91cZZ_115/steps/step_049/turn/response.json)。

```json
{"actions": ["TURN_RIGHT", "TURN_RIGHT"], "reason": "Viewpoint is severely biased to the left — the left wall and closet interior dominate the frame, while the right side shows only a narrow gap with curtains. To face the center of the path (likely the doorway ahead), two consecutive right turns (30 degrees total) are needed to reorient toward the open passage visible through the curtains."}
```

### EP 118 · 提前停止失败

指令：Turn around, turn left at closet door. Take another left at bedroom door. Stop inside the second bedroom doorway.

判断：提前把当前卧室/门口认成“第二个卧室门口”；最近3.33m后又走远到4.36m，27次左转说明路线阶段可能混淆。

最后模型调用：step48，STOP。回复理由：The current view shows the interior of a bedroom with a bed on the left, a nightstand, and two windows on the far wall. The open doorway is on the right side of the frame, and the agent appears to be positioned just inside the second bedroom doorway as instructed — i.e., stopped inside the second bedroom doorway. No further movement is needed.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/X7HyMhZNoso_118/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/X7HyMhZNoso_118/steps/step_048/turn/response.json)

关键原始证据：step48模型观察时距目标4.362m；[回复文件](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/X7HyMhZNoso_118/steps/step_048/turn/response.json)。

```json
{"actions": ["STOP"], "reason": "The current view shows the interior of a bedroom with a bed on the left, a nightstand, and two windows on the far wall. The open doorway is on the right side of the frame, and the agent appears to be positioned just inside the second bedroom doorway as instructed — i.e., stopped inside the second bedroom doorway. No further movement is needed."}
```

### EP 121 · 到过目标但漏停

指令：Walk straight into the kitchen area. Turn left and exit the kitchen and stop there.

判断：从目标0.45m处继续直行；进入范围后有13次模型观察机会仍未停，一直把拱廊方向解释为朝厨房前进。

最后模型调用：step48，MOVE_FORWARD, MOVE_FORWARD。回复理由：Viewpoint is roughly centered: the arched corridor ahead is symmetrically framed, with walls and decorative elements balanced left and right; the distant opening is aligned with the image center. The path is clear and leads toward the kitchen area as instructed, so moving forward is appropriate.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/2azQ1b91cZZ_121/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/2azQ1b91cZZ_121/steps/step_048/turn/response.json)

关键原始证据：step28模型观察时距目标0.454m；[回复文件](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/2azQ1b91cZZ_121/steps/step_028/turn/response.json)。

```json
{"actions": ["MOVE_FORWARD", "MOVE_FORWARD"], "reason": "Viewpoint is roughly centered: the arched corridor extends symmetrically with walls and doors balanced left and right, and the distant passage aligns with the image center; no immediate obstacles ahead, so moving forward is safe and progresses toward the kitchen area."}
```

### EP 124 · 未到目标且耗尽步数

指令：Walk forward around the bed and out of the door on the left and into the office. In the office walk straight and take a right at the first hallway. In the hallway take a right into the hallway/entryway, and stop right next to the table on the right.

判断：27/50动作是左转，实际累计移动3.97m；卧室—办公室—走廊两次右转的阶段顺序未落实。

最后模型调用：step48，MOVE_FORWARD, MOVE_FORWARD。回复理由：Viewpoint is roughly centered: the hallway ahead is symmetrically framed with walls and hanging garments on both sides, and the distant doorway lies in the image center; no immediate obstacles are present, so moving forward is safe and aligns with progressing toward the office.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/zsNo4HB9uLZ_124/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/zsNo4HB9uLZ_124/steps/step_048/turn/response.json)

### EP 127 · 系统停止成功

指令：Turn around 180 degrees.  Go through the open door to the loft.  Once through the doorway, turn to the left and walk towards the far side of the loft.  Stop once you are just past the opening to the stairs.

判断：最终2.93m依靠系统STOP成功，但37次转向且最长连续22次；后期重新要求执行最初180度转身，暴露阶段遗忘。

最后模型调用：step49，TURN_LEFT, TURN_LEFT。回复理由：The current viewpoint shows the loft interior with two beds; the sloped wooden ceiling and walls indicate we are already inside the loft. However, per the instruction, we must first turn around 180 degrees and go through the open door to the loft — meaning we are currently facing *away* from the doorway we entered. The doorway is not visible in the current frame, suggesting we are oriented toward the far wall of the loft. To reorient toward the entrance/doorway, we need to turn left twice (30 degrees total) to begin rotating 180 degrees. Since alternating turns are prohibited and we need a substantial rotation, consecutive left turns are appropriate here.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/EU6Fwq7SyZv_127/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/EU6Fwq7SyZv_127/steps/step_049/turn/response.json)

关键原始证据：step49模型观察时距目标2.928m；[回复文件](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/EU6Fwq7SyZv_127/steps/step_049/turn/response.json)。

```json
{"actions": ["TURN_LEFT", "TURN_LEFT"], "reason": "The current viewpoint shows the loft interior with two beds; the sloped wooden ceiling and walls indicate we are already inside the loft. However, per the instruction, we must first turn around 180 degrees and go through the open door to the loft — meaning we are currently facing *away* from the doorway we entered. The doorway is not visible in the current frame, suggesting we are oriented toward the far wall of the loft. To reorient toward the entrance/doorway, we need to turn left twice (30 degrees total) to begin rotating 180 degrees. Since alternating turns are prohibited and we need a substantial rotation, consecutive left turns are appropriate here."}
```

### EP 130 · 未到目标且耗尽步数

指令：Walk down the stairs. When you reach the landing, turn right and continue to walk down the stairs. Walk through the doorway on your left and stop.

判断：最新补跑无API错误，但未走到楼下左侧门；最终10.70m，比起点远4.64m。旧跑次TURN_LEFT!格式错误另行归档。

最后模型调用：step48，TURN_LEFT, MOVE_FORWARD。回复理由：The current viewpoint is biased to the right: the right wall and fireplace dominate the right side of the frame, while the left side shows an open doorway and more space. The central path (toward the two green doors) is shifted left of center. To align with the centerline of the corridor leading toward the doors, a left turn is needed. After turning left 15 degrees, the path should be better centered, allowing forward movement toward the doorway on the left as instructed.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/oLBMNvg9in8_130/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/oLBMNvg9in8_130/steps/step_048/turn/response.json)

### EP 133 · 未到目标且耗尽步数

指令：Go around the stairs into the hallway. Walk down the hallway until you reach the end, take a right, and stop at the entrance to the living room.

判断：28/50动作是转向，路线偏离楼梯后的走廊尽头右转目标；最终比起点远4.34m。

最后模型调用：step48，MOVE_FORWARD, MOVE_FORWARD。回复理由：Viewpoint is roughly centered: the hallway extends straight ahead with symmetrical walls and no immediate bias left or right; the distant staircase and open area are centered in the frame. The path is clear, so moving forward twice is safe and efficient to progress toward the end of the hallway before the required right turn.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/TbHJrupSAjP_133/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/TbHJrupSAjP_133/steps/step_048/turn/response.json)

### EP 136 · 系统停止成功

指令：Turn left and head towards the hall way. Continue straight until the door is in your path.

判断：沿走廊直行有效，最近0.39m；持续前进到第50步仍在1.17m范围内，系统STOP判成功。

最后模型调用：step48，MOVE_FORWARD, MOVE_FORWARD。回复理由：Viewpoint is basically centered—the hallway walls and the distant door are symmetrically aligned in the frame, with no significant bias left or right; the path ahead is clear and leads directly to the door, so moving forward twice is appropriate to approach the target.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/zsNo4HB9uLZ_136/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/zsNo4HB9uLZ_136/steps/step_048/turn/response.json)

### EP 139 · 未到目标且耗尽步数

指令：GO slightly to the right and walk past the table.  You'll go into the other room, turn right and then past the big diadem circle tile, past the stairs, and then to the right.  Enter the hallway by the mirror and wait.

判断：26次转向、24次前进，拱门/餐桌附近纠偏多；最接近仍12.08m，未完成镜子旁走廊路线。

最后模型调用：step48，TURN_LEFT, TURN_LEFT。回复理由：Viewpoint is severely biased to the right — the left wall (wooden paneling) dominates the left side of the frame, while the right side shows only a narrow sliver of wall and no visible path ahead. This indicates we are facing nearly parallel to the right wall, not aligned with any corridor. Two consecutive left turns (30 degrees total) are needed to reorient toward the center of the path or open space.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/2azQ1b91cZZ_139/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/2azQ1b91cZZ_139/steps/step_048/turn/response.json)

### EP 142 · 未到目标且耗尽步数

指令：Walk forward with the cabinets on the left into the hallway. In the hallway take a left and walk past the console table on your right. Walk through the hallway until you enter the clearing, and stop just past the entry behind you.

判断：34次前进28次碰撞或侧滑，实际累计移动仅3.31m；虽非完全原地卡住，门口/柜台通行效率明显偏低。

最后模型调用：step48，MOVE_FORWARD, MOVE_FORWARD。回复理由：Viewpoint is roughly centered: the long hallway stretches straight ahead with symmetrical wall features (windows on right, openings on left), and the distant arched doorway is centered in the frame. Cabinets are visible along the left side as instructed, confirming correct orientation. The path is clear, so moving forward is safe and aligned with the goal of proceeding down the hallway.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/QUCTc6BB5sX_142/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/QUCTc6BB5sX_142/steps/step_048/turn/response.json)

### EP 145 · 未到目标且耗尽步数

指令：Facing the couch with the counter at your back take a right down the hallway and go straight past the sitting area and take the right right into the hallway and stop past the letter picture in front of the sliding door to the pantry.

判断：25组TURN_RIGHT+MOVE_FORWARD重复，累计右转375度；移动4.60m、净位移1.25m，局部纠偏形成绕圈而非路线推进。

最后模型调用：step48，TURN_RIGHT, MOVE_FORWARD。回复理由：Viewpoint is biased to the left — the kitchen counter and island dominate the right side of the frame, while the left hallway is more open and visible; turning right 15 degrees will better align with the intended path down the hallway (as per instruction: 'take a right down the hallway'). After correction, moving forward will progress toward the sitting area.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/zsNo4HB9uLZ_145/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/zsNo4HB9uLZ_145/steps/step_048/turn/response.json)

关键原始证据：step48模型观察时距目标8.579m；[回复文件](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/zsNo4HB9uLZ_145/steps/step_048/turn/response.json)。

```json
{"actions": ["TURN_RIGHT", "MOVE_FORWARD"], "reason": "Viewpoint is biased to the left — the kitchen counter and island dominate the right side of the frame, while the left hallway is more open and visible; turning right 15 degrees will better align with the intended path down the hallway (as per instruction: 'take a right down the hallway'). After correction, moving forward will progress toward the sitting area."}
```

### EP 148 · 未到目标且耗尽步数

指令：Turn around and walk to the chair, then take a right. Walk past the bed, and across the hallway, and stop in the doorway.

判断：34/50动作是转向，16次前进15次碰撞或侧滑，累计移动不足1m；床旁/墙角重复纠偏未能脱困。

最后模型调用：step48，TURN_RIGHT, MOVE_FORWARD。回复理由：The current viewpoint is heavily biased to the left — the bed and headboard dominate the left side of the frame, while the right side shows open wall space and a distant doorway. To align with the center of the path toward the hallway and target doorway, a 15-degree right turn is needed first. After realigning, moving forward will progress toward the hallway.

[episode_summary.json](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/QUCTc6BB5sX_148/episode_summary.json) · [最后原始回复](../../../topics/new_baseline/results/2026-10-13_1720_first_instruction_50/episodes/QUCTc6BB5sX_148/steps/step_048/turn/response.json)
