# History 跑次里存下的 observe

跑次：`topics/v1_subinstruction/results/2026-09-23_1405_history`（episode 1、8、17）。

每一句是该步 `steps/step_XXX/turn/extra.json` 里的 `progress.observe`。代码把句子截到 240 个字符，所以有的停在单词中间。`passed` 这三台全程是 0。句子按步号全部保留，下一步的 `[History]` 会把此前每一句都列出来。

## Ep17 `2azQ1b91cZZ`（只有 step 0）

| step | observe |
|------|---------|
| 0 | The current view shows a large window overlooking a garden with green trees and foliage, next to a wooden cabinet and a cushioned bench; since there is no earlier history, nothing is yet confirmed to be behind the agent. |

## Ep1 `zsNo4HB9uLZ`

| step | observe |
|------|---------|
| 0 | The view shows a hallway with an open doorway ahead leading to a room with double wooden doors, and to the right is an open closet with shelves and hanging clothes; nothing from history is visible behind since there is no prior view. |
| 2 | The view shows a narrow hallway with an open doorway ahead leading into a room with double wooden doors, and to the right is an open closet with shelves and hanging clothes; no prior scene elements are visible behind since this is the first |
| 4 | The current view shows a narrow hallway with an open doorway ahead leading to a room with double wooden doors, and to the right is an open closet with shelves and hanging clothes; no prior scene elements are visible behind since this is the |
| 6 | The current view shows a close-up of hanging white garments and shelves in a closet, with distorted ceiling details; no hallway, doorway, or double wooden doors from earlier views are visible, indicating the agent has moved into or deeper w |
| 8 | The current view shows the interior of a closet with hanging white garments and shelves holding folded items, while the earlier hallway, open doorway, and double wooden doors are no longer visible. |
| 10 | The current view shows the interior of a closet with hanging white garments, shelves holding folded items and a patterned pillow, while the earlier hallway, open doorway, and double wooden doors are no longer visible. |
| 12 | The current view shows a distorted close-up of hanging white garments and closet shelves, with ceiling details visible above; the earlier hallway, open doorway, and double wooden doors are no longer in view. |
| 14 | The current view shows a close-up of hanging white garments and closet shelves with a patterned pillow visible above, while the earlier hallway, open doorway, and double wooden doors are no longer in view. |
| 16 | The current view shows a close-up of hanging white garments and closet shelves with a zebra-patterned item on an upper shelf, while the earlier hallway, open doorway, and double wooden doors are no longer visible. |
| 18 | The current view shows a close-up of hanging white garments and closet shelves with a zebra-patterned item visible above, while the earlier hallway, open doorway, and double wooden doors are no longer in view. |
| 20 | The current view shows a distorted close-up of hanging white garments and closet shelves, with ceiling details above and a brown door frame on the right; the earlier hallway, open doorway, and double wooden doors are no longer visible. |
| 22 | The current view shows a close-up of hanging white garments and closet shelves with a zebra-patterned item visible above, while the earlier hallway, open doorway, and double wooden doors are no longer in view. |
| 24 | The current view shows a distorted close-up of hanging white garments and closet shelves with ceiling details above and a brown door frame on the right; the earlier hallway, open doorway, and double wooden doors are no longer visible. |
| 26 | The current view shows a close-up of hanging white garments and closet shelves with a zebra-patterned item visible above, while the earlier hallway, open doorway, and double wooden doors are no longer in view. |
| 28 | The current view shows a distorted close-up of hanging white garments and closet shelves with ceiling details above and a brown door frame on the right; the earlier hallway, open doorway, and double wooden doors are no longer visible. |
| 30 | The current view shows a close-up of hanging white garments and a zebra-patterned item on an upper shelf inside a closet, with ceiling details and a brown door frame visible; the earlier hallway, open doorway, and double wooden doors are no |
| 32 | The current view shows the interior of a closet with hanging white garments, shelves, and a zebra-patterned item above, while the earlier hallway, open doorway, and double wooden doors are no longer visible. |
| 34 | The current view shows a close-up of hanging white garments and a zebra-patterned item on an upper shelf inside a closet, with ceiling details and a brown door frame visible; the earlier hallway, open doorway, and double wooden doors are no |
| 36 | The current view shows a distorted close-up of hanging white garments and closet shelves with ceiling details and a brown door frame on the right; the earlier hallway, open doorway, and double wooden doors are no longer visible. |
| 38 | The current view shows a close-up of hanging white garments and a zebra-patterned item on an upper shelf inside a closet, with ceiling details and a brown door frame visible; the earlier hallway, open doorway, and double wooden doors are no |
| 40 | The current view shows a distorted close-up of hanging white garments and closet shelves with ceiling details and a brown door frame on the right; the earlier hallway, open doorway, and double wooden doors are no longer visible. |
| 42 | The current view shows a close-up of hanging white garments and a zebra-patterned item on an upper shelf inside a closet, with ceiling details and a brown door frame visible; the earlier hallway, open doorway, and double wooden doors are no |
| 44 | The current view shows a distorted close-up of hanging white garments and closet shelves with ceiling details and a brown door frame on the right; the earlier hallway, open doorway, and double wooden doors are no longer visible. |
| 46 | The current view shows a close-up of hanging white garments and a zebra-patterned item on an upper shelf inside a closet, with ceiling details and a brown door frame visible; the earlier hallway, open doorway, and double wooden doors are no |
| 48 | The current view shows the interior of a closet with hanging white garments, shelves, and a zebra-patterned item above, while the earlier hallway, open doorway, and double wooden doors are no longer visible. |

step 0–4 写门还在前方，并说没有更早的画面。step 6 起改口：人在衣帽间，走廊和双扇木门已经不在画面里。后面 20 句都是这个衣帽间近景的重复。

## Ep8 `x8F5xyUWy9e`

| step | observe |
|------|---------|
| 0 | The current view shows a long corridor with blue-lit stone walls, a tiled floor, and a bar-like counter on the right; no prior views exist, so nothing is yet out of sight. |
| 2 | The current view shows a long corridor with blue-lit stone walls, a tiled floor, and a bar-like counter on the right; there are no prior views, so nothing is yet out of sight. |
| 4 | The current view shows a long corridor with blue-lit stone walls, tiled floor, and a bar-like counter on the right, extending toward lounge chairs and a pool area; no prior views exist, so nothing is yet out of sight. |
| 6 | The current view shows a long corridor with blue-lit stone walls, tiled floor, lounge chairs, and a pool on the right, with a bar-like counter extending along the pool edge; no prior views exist, so nothing is yet out of sight. |
| 8 | The current view shows a long corridor with blue-lit stone walls, tiled floor, lounge chairs, and a pool on the right, with a bar-like counter extending along the pool edge; no prior views exist, so nothing is yet out of sight. |
| 10 | The current view shows a long corridor with blue-lit stone walls, tiled floor, lounge chairs, and a pool on the right, with a bar-like counter extending along the pool edge; no prior views exist, so nothing is yet out of sight. |
| 12 | The current view shows a long corridor with blue-lit stone walls, tiled floor, lounge chairs, and a pool on the right, with a bar-like counter extending along the pool edge; no prior views exist, so nothing is yet out of sight. |
| 14 | The current view shows a long corridor with blue-lit stone walls, tiled floor, lounge chairs, and a pool on the right, with a bar-like counter extending along the pool edge; no prior views exist, so nothing is yet out of sight. |
| 16 | The current view shows a long corridor with blue-lit stone walls, tiled floor, lounge chairs, and a pool on the right, with a bar-like counter extending along the pool edge; nothing from earlier views is out of sight yet since no prior move |
| 18 | The current view shows a spacious lounge area with blue-lit stone walls, tiled flooring, lounge chairs, a pool on the right, and a bar counter extending along the pool edge; no prior scene elements are out of sight since the agent has not y |
| 20 | The current view shows a spacious lounge area with blue-lit stone walls, tiled flooring, lounge chairs, a pool on the right, and a bar counter extending along the pool edge; no prior scene elements are out of sight since the agent has not y |
| 22 | The current view shows a lounge area with a bar counter on the left, lounge chairs and a pool on the right, blue-lit stone walls, and tiled flooring; no prior scene elements are out of sight since the agent has not yet moved forward from th |
| 24 | The current view shows a lounge area with a bar counter on the left, lounge chairs and a pool on the right, blue-lit stone walls, and tiled flooring; no prior scene elements are out of sight since the agent has not yet moved forward from th |
| 26 | The current view shows a lounge area with a bar counter on the left, armchairs and lounge chairs in the center and right, a pool visible further right, blue-lit stone walls, and tiled flooring; no prior scene elements are out of sight since |
| 28 | The current view shows a lounge area with a long bar counter on the left, armchairs and lounge chairs in the center and right, a pool further to the right, blue-lit stone walls, and tiled flooring; no earlier scene elements are out of sight |
| 30 | The current view shows a modern lounge with a long bar counter on the left, armchairs and a coffee table in the center, and lounge chairs near a pool area on the right, under blue ambient lighting; no earlier scene elements are out of sight |
| 32 | The current view shows a modern lounge with a long bar counter on the left, armchairs and a coffee table in the center, and lounge chairs near a pool area on the right under blue ambient lighting; no earlier scene elements are out of sight |
| 34 | The current view shows a modern lounge with a long bar counter on the left, a single armchair in the foreground, lounge chairs to the right, and an open doorway ahead; no earlier scene elements are out of sight since the agent has not yet m |
| 36 | The current view shows a bar counter on the left, a bathtub in the foreground right, and an open doorway ahead leading to another room; earlier views of the long corridor, pool, lounge chairs, and extended bar along the pool edge are no lon |
| 38 | The current view shows a bar counter on the left, a bathtub in the foreground right, and an open doorway ahead leading to another room; earlier views of the long corridor, pool, lounge chairs, and extended bar along the pool edge are no lon |
| 40 | The current view shows a room with light wood-paneled walls, a wooden cabinet on the left, and two open doorways ahead leading to other spaces; earlier elements such as the long corridor, pool, lounge chairs, extended bar along the pool edg |
| 42 | The current view shows a room with light wood-paneled walls, a wooden cabinet on the left, and two open doorways ahead; earlier elements such as the long corridor, pool, lounge chairs, and extended bar along the pool edge are no longer in v |
| 44 | The current view shows a room with light wood-paneled walls, a refrigerator on the left, and two open doorways ahead leading to tiled interior spaces; earlier elements such as the long blue-lit corridor, pool, lounge chairs, and extended ba |
| 46 | The current view shows a hallway with light wood-paneled walls, tiled flooring, and two open doorways ahead; earlier elements such as the long blue-lit corridor, pool, lounge chairs, and extended bar along the pool edge are no longer in vie |
| 48 | The current view shows a hallway with light-colored brick-textured walls, tiled flooring, and two open doorways ahead; earlier elements such as the long blue-lit corridor, pool, lounge chairs, and extended bar along the pool edge are no lon |

step 0–34 一直写没有更早画面、人或还没往前走。step 36 起才写走廊、泳池、长吧台已经不在画面里，人到了另一侧的门口和木墙走廊。
