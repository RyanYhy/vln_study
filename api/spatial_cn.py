import io
import re
import json
import base64
import requests
import time
import traceback
import numpy as np

from PIL import Image


class ApiVLNPolicy:
    def __init__(
        self,
        api_url: str,
        api_key: str,
        api_model: str,
        timeout: int = 120,
        max_actions: int = 1,
        retry: int = 3,
    ):
        self.api_url = api_url
        self.api_key = api_key
        self.api_model = api_model
        self.timeout = timeout
        self.max_actions = max_actions
        self.retry = retry

        self.actions2idx = {
            "STOP": 0,
            "MOVE_FORWARD": 1,
            "TURN_LEFT": 2,
            "TURN_RIGHT": 3,
        }

    def rgb2base64(self, rgb: np.ndarray) -> str:
        image = Image.fromarray(rgb.astype(np.uint8)).convert("RGB")
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=85)
        return base64.b64encode(buffer.getvalue()).decode("utf-8")

    def normalize_action(self, action: str) -> str:
        if action is None:
            return ""

        action = str(action).strip().upper()

        mapping = {
            "STOP": "STOP",
            "FINISH": "STOP",
            "END": "STOP",
            "DONE": "STOP",
            "MOVE_FORWARD": "MOVE_FORWARD",
            "FORWARD": "MOVE_FORWARD",
            "MOVE": "MOVE_FORWARD",
            "GO_FORWARD": "MOVE_FORWARD",
            "MOVE FORWARD": "MOVE_FORWARD",
            "↑": "MOVE_FORWARD",
            "TURN_LEFT": "TURN_LEFT",
            "LEFT": "TURN_LEFT",
            "TURN LEFT": "TURN_LEFT",
            "←": "TURN_LEFT",
            "TURN_RIGHT": "TURN_RIGHT",
            "RIGHT": "TURN_RIGHT",
            "TURN RIGHT": "TURN_RIGHT",
            "→": "TURN_RIGHT",
        }

        return mapping.get(action, "")

    def build_prompt(
        self,
        instruction: str,
        action_history,
        step_id: int,
    ) -> str:
        prompt = f"""你是一个3D室内环境中的视觉语义导航智能体。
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

#         prompt = f"""You are a visual-semantic navigation agent in a 3D indoor environment.
# I will provide you with a navigation instruction and your current first-person view image.
# Your goal is to navigate according to the instruction and stop at the target location.
# [Step 1: Mandatory Spatial Analysis]
# Before deciding on any action, you must complete the following analysis:

#     Observe the image and determine whether your current heading is aligned with the center of the path.
#         Are the walls/obstacles on the left and right roughly symmetrical in the frame?
#         Is the distant door or passage located in the exact center of the image?
#         If one side occupies a larger proportion of the frame, it means your viewpoint is biased toward that side.
#     If the viewpoint is significantly biased to the left, you need to turn right to correct it.
#     If the viewpoint is significantly biased to the right, you need to turn left to correct it.
#     If it is roughly centered, you may move forward.
#     Estimate the degrees of correction needed. You only have ±15-degree turning options.
#     Even if the required correction is less than 15 degrees, you must choose the closest turning action.

# [Step 2: Decide on Action]
# Available actions:

#     MOVE_FORWARD: Move forward 0.25 meters
#     TURN_LEFT: Turn left 15 degrees
#     TURN_RIGHT: Turn right 15 degrees
#     STOP: Reached the target, task complete

# You can output a maximum of 2 actions at a time. The system will provide the next image only after executing them.
# [Rules]

#     Do not move forward when the viewpoint is not centered. Turn first to align with the center of the path before moving forward.
#     If there is a wall or obstacle very close directly ahead, do not move forward—you must turn until open space is visible.
#     When turning, continue in the chosen direction. If you just turned left and are still blocked, continue turning left.
#     Alternating left and right turns is strictly prohibited, as it will cause you to get stuck in place.
#     If consecutive MOVE_FORWARD actions result in no change in the image, you are stuck. Immediately turn to find another path.
#     Closed doors, glass walls, and furniture cannot be traversed. If a doorway is completely blocked, treat it as a wall.
#     The reason field must include two parts: (1) your assessment of the current viewpoint relative to the center of the path, and (2) the rationale for selecting this action.

# Instruction: {instruction}
# Step: {step_id}
# Action History: {action_history}
# Return format examples:
# {{"actions": ["MOVE_FORWARD", "MOVE_FORWARD"], "reason": "Viewpoint is basically centered, corridor ahead is clear, moving forward consecutively to approach the doorway"}}
# {{"actions": ["TURN_LEFT", "MOVE_FORWARD"], "reason": "Current viewpoint is biased to the right, turning left first to align with the corridor centerline, then moving forward"}}
# {{"actions": ["TURN_LEFT", "TURN_LEFT"], "reason": "Viewpoint is severely biased to the right, requiring two consecutive left turns (30 degrees) to face the center of the path"}}
# Return only JSON, no additional text."""

        return prompt

    # ─── 解析核心，返回 (actions, reason, parse_method) ───
    def parse_api_response(self, data):
        """parse_method: 'actions_key' | 'action_key' | 'text_json' | 'text_regex' |
                          'content_json' | 'content_regex' | 'choices_json' |
                          'choices_regex' | 'dict_json' | 'dict_regex' | 'string_regex'"""
        reason = ""

        if isinstance(data, dict):
            reason = data.get("reason", "") or data.get("reasoning", "")

            if "actions" in data:
                actions = data["actions"]
                if isinstance(actions, list):
                    return actions, reason, "actions_key"
                if isinstance(actions, str):
                    return [actions], reason, "actions_key"

            if "action" in data:
                return [data["action"]], reason, "action_key"

            if "text" in data:
                actions, _, method = self.parse_text_actions(data["text"])
                return actions, reason or _, method

            if "content" in data:
                actions, _, method = self.parse_text_actions(data["content"])
                return actions, reason or _, method

            if "choices" in data:
                try:
                    content = data["choices"][0]["message"]["content"]
                    actions, _, method = self.parse_text_actions(content)
                    return actions, reason or _, method
                except Exception:
                    actions, _, method = self.parse_text_actions(str(data))
                    return actions, reason or _, method

            actions, _, method = self.parse_text_actions(str(data))
            return actions, reason or _, method

        actions, _, method = self.parse_text_actions(str(data))
        return actions, reason or _, method

    def parse_text_actions(self, text: str):
        """返回 (actions, reason, parse_method)
        parse_method: 'json' 或 'regex'"""
        if text is None:
            return [], "", "regex"

        text = str(text).strip()

        # 剥离 markdown 代码块
        md_pattern = r'```(?:json)?\s*\n?(.*?)\n?```'
        md_match = re.search(md_pattern, text, re.DOTALL)
        if md_match:
            text = md_match.group(1).strip()

        # 先尝试 JSON
        try:
            obj = json.loads(text)
            actions, reason, _ = self.parse_api_response(obj)
            return actions, reason, "json"
        except Exception:
            pass

        # 正则兜底
        pattern = r"STOP|MOVE_FORWARD|TURN_LEFT|TURN_RIGHT|MOVE FORWARD|TURN LEFT|TURN RIGHT|FORWARD|LEFT|RIGHT|FINISH|END|DONE|↑|←|→"
        matches = re.findall(pattern, text.upper())
        return matches, "", "regex"

    def actions2ids(self, actions):
        action_ids = []
        for action in actions:
            normalized = self.normalize_action(action)
            if normalized in self.actions2idx:
                action_ids.append(self.actions2idx[normalized])
        if len(action_ids) == 0:
            action_ids = [0]
        return action_ids[:self.max_actions]

    def predict(
        self,
        instruction: str,
        rgb: np.ndarray,
        action_history,
        step_id: int,
    ):
        rgb_base64 = self.rgb2base64(rgb)

        prompt = self.build_prompt(
            instruction=instruction,
            action_history=action_history,
            step_id=step_id,
        )

        payload = {
            "model": self.api_model,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/jpeg;base64,{rgb_base64}"
                            },
                        },
                    ],
                }
            ],
            "temperature": 0,
            "max_tokens": 1280,
            "enable_thinking": False,
        }

        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        last_error = None

        for attempt in range(self.retry + 1):
            try:
                response = requests.post(
                    self.api_url,
                    headers=headers,
                    json=payload,
                    timeout=self.timeout,
                )
                response.raise_for_status()
                data = response.json()

                action_texts, reason, parse_method = self.parse_api_response(data)
                action_ids = self.actions2ids(action_texts)

                return action_ids, reason, prompt, data, parse_method

            except Exception as e:
                last_error = e
                print(f"[ApiVLNPolicy] API call failed, attempt={attempt}, error={e}", flush=True)
                time.sleep(1.0)

        print("[ApiVLNPolicy] All API retries failed. Use STOP.", flush=True)
        print(traceback.format_exc(), flush=True)

        return [0], "", "", {"error": str(last_error)}, "api_error"
