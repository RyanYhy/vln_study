"""ModelTurn: single source of truth for one VLM API call (prompt + images + response)."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any, Callable, List, Optional

import numpy as np
from PIL import Image


@dataclass
class ImageSlot:
    slot_id: str
    image: np.ndarray
    label: str


@dataclass
class ModelTurn:
    text: str
    images: List[ImageSlot]
    step_id: int = 0
    action_ids: Optional[List[int]] = None
    reason: str = ""
    raw_response: Any = None
    parse_method: str = ""
    extra: Optional[dict] = None

    def to_api_content(self, encode_fn: Callable[[np.ndarray], str]) -> List[dict]:
        blocks: List[dict] = [{"type": "text", "text": self.text}]
        for slot in self.images:
            blocks.append({
                "type": "image_url",
                "image_url": {"url": f"data:image/jpeg;base64,{encode_fn(slot.image)}"},
            })
        return blocks

    def api_content_order(self) -> List[str]:
        return ["text"] + ["image"] * len(self.images)


def save_turn_audit(turn_dir: str, turn: ModelTurn, id_to_action_name: dict) -> None:
    os.makedirs(os.path.join(turn_dir, "inputs"), exist_ok=True)

    with open(os.path.join(turn_dir, "prompt.txt"), "w", encoding="utf-8") as f:
        f.write(turn.text)

    manifest_images = []
    for i, slot in enumerate(turn.images):
        fname = f"{i:02d}_{slot.slot_id}.jpg"
        rel_path = f"inputs/{fname}"
        Image.fromarray(slot.image.astype(np.uint8)).save(
            os.path.join(turn_dir, rel_path)
        )
        manifest_images.append({
            "index": i,
            "slot_id": slot.slot_id,
            "file": rel_path,
            "label": slot.label,
        })

    action_names = [
        id_to_action_name.get(a, str(a)) for a in (turn.action_ids or [])
    ]
    manifest = {
        "step": turn.step_id,
        "text_file": "prompt.txt",
        "images": manifest_images,
        "api_content_order": turn.api_content_order(),
        "parsed_action_ids": turn.action_ids or [],
        "parsed_actions": action_names,
        "reason": turn.reason or "",
        "parse_method": turn.parse_method or "",
    }
    extra = getattr(turn, "extra", None)
    if extra:
        extra_path = os.path.join(turn_dir, "extra.json")
        with open(extra_path, "w", encoding="utf-8") as f:
            json.dump(extra, f, ensure_ascii=False, indent=2)
        manifest["extra_file"] = "extra.json"
    with open(os.path.join(turn_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)

    with open(os.path.join(turn_dir, "response.json"), "w", encoding="utf-8") as f:
        json.dump({
            "step": turn.step_id,
            "action_ids": turn.action_ids or [],
            "actions": action_names,
            "reason": turn.reason,
            "parse_method": turn.parse_method,
            "raw_response": turn.raw_response,
        }, f, ensure_ascii=False, indent=2)
