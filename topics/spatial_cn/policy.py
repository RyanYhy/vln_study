"""Spatial alignment policy with Chinese prompt."""
from src.model_turn import ImageSlot, ModelTurn
from src.policy_base import BaseVLNPolicy


class SpatialCnPolicy(BaseVLNPolicy):
    def build_turn(
        self,
        instruction: str,
        rgb,
        action_history,
        step_id: int,
        **ctx,
    ) -> ModelTurn:
        images = [
            ImageSlot("current", rgb, "当前第一人称视角"),
        ]
        text = self._build_prompt_body(instruction, action_history, step_id)
        text += self._image_legend_cn(images)
        return ModelTurn(text=text, images=images, step_id=step_id)

    @staticmethod
    def _image_legend_cn(images):
        if not images:
            return ""
        lines = ["\n\n【输入图像说明】"]
        for i, slot in enumerate(images, start=1):
            lines.append(f"Image {i} ({slot.slot_id}): {slot.label}")
        return "\n".join(lines)

    def _build_prompt_body(self, instruction, action_history, step_id) -> str:
        return f"""你是一个3D室内环境中的视觉语义导航智能体。
我会给你一条导航指令和你当前的第一人称视角图像。
你的目标是按照指令前进，并在目标位置停下。

【第一步：必须做的空间分析】

在决定任何动作之前，你必须先完成以下分析：

1. 观察图像，判断你的当前朝向是否正对道路中央。
   - 左右两侧的墙壁/障碍物在画面中是否大致对称？
   - 远端的门或通道是否位于画面正中央？
   - 如果某一侧占据了画面更多比例，说明你的视角偏向那一侧。

2. 如果视角明显偏左——你需要右转来修正。
   如果视角明显偏右——你需要左转来修正。
   如果大致居中——可以前进。

3. 估计需要修正的度数。你只有 ±15度 两种转向选项，
   即使需要修正的角度小于15度，也要选择最接近的转向动作。


【第二步：决定动作】

可用动作：
- MOVE_FORWARD: 前进 0.25 米
- TURN_LEFT:   左转 15 度
- TURN_RIGHT:  右转 15 度
- STOP:        到达目标，任务完成

一次最多输出 2 个动作。系统执行完才会给你下一张图。


【规则】

1. 视角未居中时，禁止前进。先转向、对齐道路中央后再前进。
   若正前方距离很近就是一堵墙或障碍物，禁止前进——必须先转向直到看到开阔空间。

2. 转向时，选定一个方向就连续转。如果刚转了左还是被挡住，继续左转。
   禁止左右交替转——这会让你原地卡死。

3. 连续执行 MOVE_FORWARD 后图像无变化 → 被卡住了，立刻转向找其他路。

4. 关着的门、玻璃墙、家具都不可穿越。门道被堵死就当墙处理。

5. reason 字段必须包含两部分：(1) 当前视角相对于道路中央的判断，(2) 为什么选这个动作。

指令: {instruction}
步数: {step_id}
操作历史: {action_history}

返回格式示例:
{{"actions": ["MOVE_FORWARD", "MOVE_FORWARD"], "reason": "视角基本居中，前方走廊畅通，连续前进靠近门道"}}
{{"actions": ["TURN_LEFT", "MOVE_FORWARD"], "reason": "当前视角偏右，先左转对齐走廊中线，然后前进"}}
{{"actions": ["TURN_LEFT", "TURN_LEFT"], "reason": "视角严重偏右，需要连续左转30度才能正对道路中央"}}

只返回 JSON，不要额外文字。"""
