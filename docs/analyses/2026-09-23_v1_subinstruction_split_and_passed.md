# v1_subinstruction：开局拆出来的名单，和每步进度返回值

原始跑次仍在 `topics/v1_subinstruction/results/`。这里只把拆分和切换从 `extra.json` 里抽出来。

- 卧室三条：`topics/v1_subinstruction/results/2026-09-23_0012_v1`（当时对不上原文会整份丢掉）
- 诊断集 4/5/8/10–12/16–18：`topics/v1_subinstruction/results/2026-09-23_1300_ep4-18`（已经不去掉名单）

每步进度调用的完整提示词在该步 `steps/step_XXX/turn/extra.json` 的 `progress.prompt`。同目录 `inputs/00_current.jpg` 是这一帧的前视 RGB。走路那一次的 `prompt.txt` 是居中再前进正文，不是进度提示词。例外是 Ep17 step 0：走路被跳过，`prompt.txt` 里存的就是进度提示词。

## 进度调用发给模型的东西

代码：`topics/v1_subinstruction/policy.py` 的 `_build_progress_prompt`（约 195–211 行），由 `_run_progress`（约 170–174 行）拼上图注再发出。

文本是固定说明，加上当时的名单（哪几条 passed / not passed，以及 Between 那一行）。图注固定接在文本末尾：

```
Image inputs:
Image 1 (current): current first-person view
```

图本身是另一块：当前这一帧 RGB，JPEG，经 `ModelTurn.to_api_content` 跟在文本后面。不另给动作历史、不另给整句 instruction、不给上一帧、不给深度。整句只出现在各条 span 里。`last_passed_number` 的下限写成「must be at least {当前已走过条数}」。

Ep1 step 0 的进度原文（`.../zsNo4HB9uLZ_1/steps/step_000/turn/extra.json` → `progress.prompt`）就是：

```
You mark how much of a navigation instruction is already behind the agent.
Look at the current first-person view and the sub-instruction list.
Do not output movement actions.

The list numbers are 1 to 4.
last_passed_number is the number of the last sub-instruction that is already behind the agent.
Use 0 if the agent is still before sub-instruction 1.
Earlier numbers are passed as well. Do not leave a gap.
The value must be an integer from 0 to 4, and must be at least 0.

[Sub-instructions]
Exact copies of the instruction, in order. passed = already behind you. not passed = not behind you yet.
1. Exit the bedroom | nouns: the bedroom | not passed
2. and turn left | nouns: (none) | not passed
3. Walk straight passing the gray couch | nouns: the gray couch | not passed
4. and stop near the rug | nouns: the rug | not passed
Between: no sub-instruction is passed yet. Next is 1. Exit the bedroom

Return only JSON:
{"last_passed_number": <integer>}
```

后面再加上面的 Image inputs 两行，以及这一帧的图。

## 走路调用

居中再前进的正文在同一文件 `_spatial_body`（约 73–129 行），和 `topics/eval_spatial/policy.py` 的 `_build_prompt_body` 是同一段：四个离散动作、先居中再前进、`Instruction` / `Step` / `Action History`、三个返回示例。

发给走路模型的整段并不等于 `eval_spatial`。`_build_walk_turn`（约 64–70 行）在 `Return format examples:` 之前插入当时的 `[Sub-instructions]` 和 Between 行，末尾同样有当前图。这一段先不动，当作低层局部规划。

## 开局拆出来的名单

span 后的 exact 表示这段字是否原样出现在 instruction 里。`0012` 的 Ep2 模型其实写出了四段，代码当时整份丢掉，所以进度一次都没调用。

| Ep | 跑次 | 进度返回 | 名单 |
|----|------|----------|------|
| 1 | `0012` | 25 次全是 0 | 1 Exit the bedroom（exact，nouns: the bedroom） 2 and turn left（exact，无名词） 3 Walk straight passing the gray couch（exact，the gray couch） 4 and stop near the rug（exact，the rug） |
| 2 | `0012` | 没有进度调用 | 模型写了四段，第 3 段把 `walk  into` 收成 `walk into` 并加了句号，整份被丢掉。留下的原文在 step 0 `extra.json` 的 `parse.raw_response`：出门进走廊 / 转弯进餐厅 / 过餐桌走向电视 / 停在椅子和推拉门 |
| 3 | `0012` | 25 次全是 0 | 1 Go out of the room you're in.（exact） 2 Turn left.（exact） 3 Go poast the dining room and into the living room.（exact，含 poast） 4 Wait right by the coffee table.（exact） |
| 4 | `1300` | 25 次全是 0 | 1 Walk up the flight of stairs to the top. 2 Turn and follow the railing into the bedroom area. 3 Walk towards the closet. 三段都 exact |
| 5 | `1300` | 25 次全是 0 | 1 Go up the stairs 2 and then turn around and go through the door past the stairs 3 Walk up to the bed 4 then turn to the right and walk into the doorway 5 Stop there 五段都 exact。第 2 段里有 turn around 和 go through；第 4 段里有 turn right 和 walk into |
| 8 | `1300` | 25 次全是 0 | 1 Walk across the room 2 and wait at the far end of the bar 都 exact。结束时 NE 1.37 m，passed 仍是 0/2 |
| 10 | `1300` | 25 次全是 0 | 1 Walk into the living room 2 and keep walking straight past the living room 3 Then walk into the entrance under the balcony 4 Wait in the entrance to the other room 都 exact |
| 11 | `1300` | 25 次全是 0 | 1 Walk across the floor 2 and wait the archway 都 exact。Oracle=1，passed 仍是 0/2 |
| 12 | `1300` | 24 次全是 0 | 1 Move forward to the doorway on the opposite side of the hall. 2 Stop in the archway. 都 exact。第 46 步是走路模型自己 STOP，当时 passed 仍是 0/2 |
| 16 | `1300` | 25 次全是 0 | 1 turn round 2 and walk past the billiard table 3 walk straight on 4 stop by the window 都 exact |
| 17 | `1300` | step 0 返回 1，接受，不再走路 | 只有 1 段，就是整句 Travel to the window overlooking the garden on the opposite end of the billiard room. nouns: the window overlooking the garden / the opposite end / the billiard room。exact。系统 STOP，NE 8.61 m |
| 18 | `1300` | 25 次全是 0 | 1 Walk across the room, past the pool table on your left side as you walk. 2 Stop in front of the television mounted on the wall across from the couch. 都 exact。第 1 段里同时有 across the room 和 past the pool table |

12 条里，进度数字离开 0 的只有 Ep17 那一次。其余每次 `candidate=0`、`accepted=true`，没有拒收。
