import io
import re
import json
import base64
import requests
import time
import traceback
import numpy as np

from PIL import Image
#Qwen3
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

    #rbg格式转化为base64编码
    def rgb2base64(self, rgb: np.ndarray)->str:
        image = Image.fromarray(rgb.astype(np.uint8)).convert("RGB")
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=85)
        return base64.b64encode(buffer.getvalue()).decode("utf-8")

    #统一API写法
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

    #创建prompt
    def build_prompt(
            self,
            instruction: str,
            action_history,
            step_id: int,
    ) -> str:
        prompt = f"""You are a visual semantic navigation agent in a 3D indoor environment.
        I will give you a navigation instruction and your current first-person view image.
        Your goal is to follow the instruction and stop at the target location.

        Available actions (choose one or more per step):
        - MOVE_FORWARD: move forward 0.25 meters
        - TURN_LEFT: turn left 15 degrees
        - TURN_RIGHT: turn right 15 degrees
        - STOP: arrive at the target, task complete

        Rules:
        1. Before moving forward, align the path to the center of the image by turning first.
        Only move forward when the path is centered.
        2. Only choose TURN_LEFT or TURN_RIGHT when you are at an intersection (multiple paths available)
        or when you are blocked by a wall/obstacle and cannot move forward. Otherwise, keep moving forward.
        3. If the image does not change after repeated MOVE_FORWARD, you are blocked.
        Turn to find another path.
        4. Respond with ONLY the JSON. Include a brief "reason" field (one sentence) explaining
        what you see and why you chose this action.

        Instruction: {instruction}
        Step: {step_id}
        Action history: {action_history}

        Return format:
        {{"actions": ["MOVE_FORWARD"], "reason": "the doorway is centered ahead, moving forward to exit the room"}}
        """
        return prompt

    #兼容API返回格式，返回 (actions, reason)
    def parse_api_response(self, data):
        reason = ""

        if isinstance(data, dict):
            # 提取 reason
            reason = data.get("reason", "") or data.get("reasoning", "")

            if "actions" in data:
                actions = data["actions"]
                if isinstance(actions, list):
                    return actions, reason
                if isinstance(actions, str):
                    return [actions], reason

            if "action" in data:
                return [data["action"]], reason

            if "text" in data:
                return self.parse_text_actions(data["text"])

            if "content" in data:
                return self.parse_text_actions(data["content"])

            if "choices" in data:
                try:
                    content = data["choices"][0]["message"]["content"]
                    return self.parse_text_actions(content)
                except Exception:
                    return self.parse_text_actions(str(data))

            return self.parse_text_actions(str(data))

        return self.parse_text_actions(str(data))

    #从返回文本中提取动作，返回 (actions, reason)
    def parse_text_actions(self, text: str):
        if text is None:
            return [], ""
        text = str(text).strip()
        # 先尝试JSON格式
        try:
            obj = json.loads(text)
            return self.parse_api_response(obj)
        except Exception:
            pass
        # 再尝试正则格式
        pattern = r"STOP|MOVE_FORWARD|TURN_LEFT|TURN_RIGHT|MOVE FORWARD|TURN LEFT|TURN RIGHT|FORWARD|LEFT|RIGHT|FINISH|END|DONE|↑|←|→"
        matches = re.findall(pattern, text.upper())
        return matches, ""

    #动作文本映射到habitatid
    def actions2ids(self, actions):
        action_ids = []

        for action in actions:
            normalized = self.normalize_action(action)
            if normalized in self.actions2idx:
                action_ids.append(self.actions2idx[normalized])

        if len(action_ids) == 0:
            # 如果模型没返回合法动作，默认 STOP，避免死循环
            action_ids = [0]

        return action_ids[: self.max_actions]

    #返回action_id和API原始response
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
                        {
                            "type": "text",
                            "text": prompt,
                        },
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

        headers = {
            "Content-Type": "application/json",
        }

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

                action_texts, reason = self.parse_api_response(data)
                action_ids = self.actions2ids(action_texts)

                return action_ids, reason, prompt, data

            except Exception as e:
                last_error = e
                print(f"[ApiVLNPolicy] API call failed, attempt={attempt}, error={e}", flush=True)
                time.sleep(1.0)

        print("[ApiVLNPolicy] All API retries failed. Use STOP.", flush=True)
        print(traceback.format_exc(), flush=True)

        return [0], "", "", {"error": str(last_error)}
