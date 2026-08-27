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
        num_history_images: int = 0,
    ) -> str:
        img_desc = ""
        if num_history_images > 0:
            img_desc = (
                f"\n        Image 1 is your current first-person view. "
                f"Images 2-{1 + num_history_images} show your recent surroundings "
                f"from previous steps (most recent first). Use them to understand "
                f"your movement context, avoid repeating mistakes, and maintain "
                f"a consistent turning direction when blocked."
            )

        prompt = f"""You are a visual semantic navigation agent in a 3D indoor environment.
        I will give you a navigation instruction and a sequence of images.
        Your goal is to follow the instruction and stop at the target location.{img_desc}

        First, analyze the images: identify walkable paths (hallways, doorways, open spaces),
        obstacles (walls, furniture), and landmarks relevant to the instruction.

        Available actions:
        - MOVE_FORWARD: move forward 0.25 meters
        - TURN_LEFT: turn left 15 degrees
        - TURN_RIGHT: turn right 15 degrees
        - STOP: arrive at the target, task complete

        You can output up to 2 actions at once, for example:
        {{"actions": ["MOVE_FORWARD", "MOVE_FORWARD"], "reason": "clear hallway ahead"}}
        {{"actions": ["TURN_LEFT", "MOVE_FORWARD"], "reason": "turn to face doorway, then enter"}}
        The system will execute up to 2 actions before showing you the next images.

        Rules:
        1. Before moving forward, check if the path ahead is clear and centered.
        If the camera is facing a wall or obstacle up close, do NOT move forward —
        turn first until open space is visible. Think: will this step take me somewhere
        walkable, or straight into a wall?
        2. When you need to turn (blocked, intersection, or reorienting), pick ONE
        direction and stick with it for several turns. Check your action history:
        if you just turned left and are still blocked, keep turning left. Do NOT
        alternate left-right-left-right — this gets you stuck.
        3. Compare your current view with the history images (Images 2-N). If they look
        nearly identical across multiple steps, you are likely stuck — either walking
        straight past the target or blocked without noticing. STOP moving forward and
        turn left or right to scan your surroundings. Only resume moving forward once
        you see a clearly different view or locate the target landmark.
        4. The environment is static: closed doors, glass walls, and furniture cannot
        be moved or opened. If a doorway appears blocked, treat it as a wall and
        find another route.
        5.Respond with ONLY the JSON. Include a brief "reason" field (one sentence) explaining
        what you see and why you chose this action.

        Instruction: {instruction}
        Step: {step_id}
        Action history: {action_history}

        Return format:
        {{"actions": ["MOVE_FORWARD", "MOVE_FORWARD"], "reason": "the doorway is centered and clear ahead, moving forward twice to approach it"}}
        """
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
        image_history=None,
    ):
        if image_history is None:
            image_history = []

        current_base64 = self.rgb2base64(rgb)
        hist_base64_list = [self.rgb2base64(img) for img in image_history]

        prompt = self.build_prompt(
            instruction=instruction,
            action_history=action_history,
            step_id=step_id,
            num_history_images=len(hist_base64_list),
        )

        # 拼 content: text → 当前图 → 历史图 (最近→最久)
        content = [{"type": "text", "text": prompt}]
        content.append({
            "type": "image_url",
            "image_url": {"url": f"data:image/jpeg;base64,{current_base64}"},
        })
        for b64 in hist_base64_list:
            content.append({
                "type": "image_url",
                "image_url": {"url": f"data:image/jpeg;base64,{b64}"},
            })

        payload = {
            "model": self.api_model,
            "messages": [{"role": "user", "content": content}],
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
