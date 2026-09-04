"""Base VLM policy: build_turn + execute_turn share prompt/image order with API payload."""
from __future__ import annotations

import io
import re
import json
import base64
import time
import traceback
from abc import ABC, abstractmethod
from typing import Any, List

import numpy as np
import requests
from PIL import Image

from src.model_turn import ImageSlot, ModelTurn


class BaseVLNPolicy(ABC):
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

    @abstractmethod
    def build_turn(
        self,
        instruction: str,
        rgb: np.ndarray,
        action_history,
        step_id: int,
        **ctx,
    ) -> ModelTurn:
        """Build ModelTurn: text + ordered images (single source of truth)."""

    def execute_turn(self, turn: ModelTurn) -> ModelTurn:
        payload = {
            "model": self.api_model,
            "messages": [{
                "role": "user",
                "content": turn.to_api_content(self.rgb2base64),
            }],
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
                    self.api_url, headers=headers, json=payload, timeout=self.timeout,
                )
                if not response.ok:
                    body = (response.text or "")[:800]
                    print(
                        f"[{self.__class__.__name__}] HTTP {response.status_code} "
                        f"attempt={attempt} body={body}",
                        flush=True,
                    )
                response.raise_for_status()
                data = response.json()
                action_texts, reason, parse_method = self.parse_api_response(data)
                turn.action_ids = self.actions2ids(action_texts)
                turn.reason = reason
                turn.raw_response = data
                turn.parse_method = parse_method
                return turn
            except Exception as e:
                last_error = e
                print(f"[{self.__class__.__name__}] API failed attempt={attempt}: {e}", flush=True)
                time.sleep(1.0)

        print(f"[{self.__class__.__name__}] All retries failed. STOP.", flush=True)
        print(traceback.format_exc(), flush=True)
        turn.action_ids = [0]
        turn.reason = ""
        turn.raw_response = {"error": str(last_error)}
        turn.parse_method = "api_error"
        return turn

    def predict_turn(
        self,
        instruction: str,
        rgb: np.ndarray,
        action_history,
        step_id: int,
        **ctx,
    ) -> ModelTurn:
        turn = self.build_turn(instruction, rgb, action_history, step_id, **ctx)
        return self.execute_turn(turn)

    def predict(self, instruction: str, rgb: np.ndarray, action_history, step_id: int, **ctx):
        turn = self.predict_turn(instruction, rgb, action_history, step_id, **ctx)
        return (
            turn.action_ids or [0],
            turn.reason,
            turn.text,
            turn.raw_response,
            turn.parse_method,
        )

    @staticmethod
    def image_legend(images: List[ImageSlot]) -> str:
        if not images:
            return ""
        lines = ["\n\nImage inputs:"]
        for i, slot in enumerate(images, start=1):
            lines.append(f"Image {i} ({slot.slot_id}): {slot.label}")
        return "\n".join(lines)

    def normalize_action(self, action: str) -> str:
        if action is None:
            return ""
        action = str(action).strip().upper()
        mapping = {
            "STOP": "STOP", "FINISH": "STOP", "END": "STOP", "DONE": "STOP",
            "MOVE_FORWARD": "MOVE_FORWARD", "FORWARD": "MOVE_FORWARD",
            "MOVE": "MOVE_FORWARD", "GO_FORWARD": "MOVE_FORWARD",
            "MOVE FORWARD": "MOVE_FORWARD", "↑": "MOVE_FORWARD",
            "TURN_LEFT": "TURN_LEFT", "LEFT": "TURN_LEFT",
            "TURN LEFT": "TURN_LEFT", "←": "TURN_LEFT",
            "TURN_RIGHT": "TURN_RIGHT", "RIGHT": "TURN_RIGHT",
            "TURN RIGHT": "TURN_RIGHT", "→": "TURN_RIGHT",
        }
        return mapping.get(action, "")

    def parse_api_response(self, data):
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
        if text is None:
            return [], "", "regex"
        text = str(text).strip()
        md_match = re.search(r'```(?:json)?\s*\n?(.*?)\n?```', text, re.DOTALL)
        if md_match:
            text = md_match.group(1).strip()
        try:
            obj = json.loads(text)
            actions, reason, _ = self.parse_api_response(obj)
            return actions, reason, "json"
        except Exception:
            pass
        pattern = (
            r"STOP|MOVE_FORWARD|TURN_LEFT|TURN_RIGHT|MOVE FORWARD|TURN LEFT|"
            r"TURN RIGHT|FORWARD|LEFT|RIGHT|FINISH|END|DONE|↑|←|→"
        )
        return re.findall(pattern, text.upper()), "", "regex"

    def actions2ids(self, actions):
        action_ids = []
        for action in actions:
            normalized = self.normalize_action(action)
            if normalized in self.actions2idx:
                action_ids.append(self.actions2idx[normalized])
        if not action_ids:
            action_ids = [0]
        return action_ids[: self.max_actions]
