"""Planner briefing and reply parser for v2-2-2_escape.

Same as v2-2-2, plus a forced escape phase when the walker is blocked forward:
±60° views only, left|right only, then program turns 60° and walks one step.
"""
import json
import re

from leg import ACTION_BUDGET, REASON_TEXT
from views import (
    CAPTION, ESCAPE_CAPTION, ESCAPE_LABEL, ESCAPE_ORDER, LABEL, VIEW_ORDER,
)

SMALL = ("forward", "turn_left", "turn_right")
TURN_AROUND = "turn_around"
MOTIONS = SMALL + (TURN_AROUND,)
ESCAPE_SIDES = ("left", "right")

# Original-instruction gate for the one-shot 180°.
TURN_AROUND_PATTERNS = (
    r"turn\s*around",
    r"turn\s*back",
    r"turn\s*about",
    r"about[\s-]*face",
    r"face\s+the\s+other\s+way",
    r"180\s*(?:degrees|degree|deg|°)",
    r"turn\s*180",
)

ALIASES = {
    "forward": "forward",
    "turn_left": "turn_left", "turnleft": "turn_left",
    "turn_right": "turn_right", "turnright": "turn_right",
    "turn_around": TURN_AROUND, "turnaround": TURN_AROUND,
    "180": TURN_AROUND, "face_back": TURN_AROUND,
    "look_around": "look_around", "lookaround": "look_around",
}


def instruction_allows_turn_around(text: str) -> bool:
    lowered = str(text or "").lower()
    return any(re.search(pattern, lowered) for pattern in TURN_AROUND_PATTERNS)


def _base_role():
    return (
        "You are the planner for one vision-language navigation episode. "
        "A separate walker chooses the moves. You do not output MOVE_FORWARD, "
        "TURN_LEFT, or TURN_RIGHT. You are not given the distance to the goal."
    )


def _small_motion_rules():
    return (
        "next_motion is the only field that moves the body on this front view, "
        "except turn_around when it is listed below.\n"
        "forward: the passage you want is in front of you and can be walked into, "
        "even if it is left or right of the vertical midline. The walker then moves.\n"
        "turn_left or turn_right: a 30° heading adjustment only. The body turns 30° "
        "that way, then you see the new front view before the walker moves.\n"
        "Do not use turn_left or turn_right to explore a new direction; they only "
        "center a passage that is already nearly in front.\n"
        "target names the thing in this image. target does not choose the motion.\n"
        "If reason says to move forward, next_motion must be forward.\n"
        "A mention in reason does not move the body unless next_motion says the same "
        "action. On continue, instruction replaces only the walker's instruction "
        "sentence. Leave instruction empty to keep the current sentence.\n"
        "stop ends the episode immediately."
    )


def _turn_around_rules(available: bool) -> str:
    if available:
        return (
            "turn_around is available once in this episode because the original "
            "instruction asks to face the opposite way (for example \"turn around\" "
            "or \"180 degrees\").\n"
            '{"decision":"turn_around","reason":"why"}\n'
            "or continue with next_motion turn_around. The body turns 180° (12 of the "
            "50 action steps), then you see the new front view. After it succeeds, "
            "turn_around is no longer available.\n"
            "Use turn_around only to carry out that instruction clause. Do not use it "
            "to explore, look behind for a better landmark, or recover from being stuck."
        )
    return (
        "turn_around is not available now: either the original instruction does not "
        "ask for a 180° reorientation, or it was already used once in this episode. "
        "Do not output turn_around or next_motion 180."
    )


def front_rules(allow_look: bool, allow_turn_around: bool) -> str:
    look = ""
    if allow_look:
        look = (
            "The image is the front view. You may ask for the other views without moving:\n"
            '{"decision":"look_around","reason":"why"}\n'
            "look_around does not move the body and does not use a navigation step. "
            "The next reply shows front, left, back, and right from this same position. "
            "After look_around you still only choose forward, turn_left, or turn_right "
            "(or stop / turn_around when listed). It does not unlock 90° or 180° turns.\n\n"
        )
    else:
        look = (
            "The image is the front view. look_around was already used since the last "
            "move. It is not available again until the body moves.\n\n"
        )
    return (
        f"{_base_role()}\n\n{look}"
        "Return only JSON:\n"
        '{"decision":"look_around","reason":"why"}\n'
        '{"decision":"continue","target":"the thing you are going to",'
        '"next_motion":"forward","instruction":"instruction sentence for the walker","reason":"why"}\n'
        '{"decision":"continue","target":"the thing you are going to",'
        '"next_motion":"turn_left","instruction":"instruction sentence for the walker","reason":"why"}\n'
        '{"decision":"continue","target":"the thing you are going to",'
        '"next_motion":"turn_right","instruction":"instruction sentence for the walker","reason":"why"}\n'
        '{"decision":"turn_around","reason":"why"}\n'
        '{"decision":"stop","reason":"why"}\n\n'
        f"{_small_motion_rules()}\n"
        f"{_turn_around_rules(allow_turn_around)}"
    )


FOUR_RULES = f"""{_base_role()}

The four images just added are front, left, back, and right from the same position. The body has not turned for this look. Left is 90° left of front, back is 180° from front, and right is 90° right of front. These images are for judging where to go; they do not unlock large turns.

Return only JSON:
{{"decision":"continue","target":"the thing you are going to","next_motion":"forward","instruction":"instruction sentence for the walker","reason":"why"}}
{{"decision":"continue","target":"the thing you are going to","next_motion":"turn_left","instruction":"instruction sentence for the walker","reason":"why"}}
{{"decision":"continue","target":"the thing you are going to","next_motion":"turn_right","instruction":"instruction sentence for the walker","reason":"why"}}
{{"decision":"turn_around","reason":"why"}}
{{"decision":"stop","reason":"why"}}

next_motion may only be forward, turn_left, or turn_right. 90, 180, and -90 are never available after look_around.
forward: the passage you want is in the front image and can be walked into.
turn_left or turn_right: a 30° adjustment when the passage is already near the front.
look_around is not available in this reply.
target names the thing in the image you chose. target does not choose the motion.
If reason says to move forward, next_motion must be forward.
A mention in reason does not move the body unless next_motion says the same action. On continue, instruction replaces only the walker's instruction sentence. Leave instruction empty to keep the current sentence.
stop ends the episode immediately.
"""

ESCAPE_RULES = f"""{_base_role()}

The walker just failed three forward steps in a row (each moved under 0.02 m). Front is blocked. This is the escape phase, not ordinary navigation.

The body has not turned. The two images are fixed cameras at 60° left and 60° right of the blocked front. There is no front image here.

Return only JSON:
{{"decision":"escape","side":"left","reason":"why this side looks more open"}}
{{"decision":"escape","side":"right","reason":"why this side looks more open"}}

Rules:
- side must be left or right. That is the only choice.
- Do not output forward, stop, look_around, turn_around, turn_left, or turn_right.
- After you choose, the program turns the body 60° that way (4 of the 50 action steps) and takes one MOVE_FORWARD. Then you get a normal handback with the new front view.
- Prefer the side that shows an open passage or more free floor. If both look blocked, pick the less blocked side.
"""


def heading_text(action_names):
    left = sum(name == "TURN_LEFT" for name in action_names)
    right = sum(name == "TURN_RIGHT" for name in action_names)
    net = (left - right) * 15
    if net > 0:
        net_text = f"{net}° left"
    elif net < 0:
        net_text = f"{-net}° right"
    else:
        net_text = "0°"
    return (
        f"Heading changes in this leg: {left} left × 15°, {right} right × 15°. "
        f"Net heading change: {net_text}.\n"
        "These counts only say how the body turned. They do not by themselves show that an "
        "instruction clause such as \"turn left\" is done, or that a turn was only to center "
        "the view. Use the images for that."
    )


def format_leg(original, current, status, used):
    reasons = status["reasons"] or ["unspecified"]
    readable = "; ".join(REASON_TEXT.get(item, item) for item in reasons)
    return (
        f"Original instruction: {original}\n"
        f"Instruction used for this leg: {current}\n"
        f"Actions used: {used} / {ACTION_BUDGET}\n"
        f"{heading_text(status['action_names'])}\n"
        f"Path length: {status['path_length_m']:.2f} m\n"
        f"Net displacement: {status['net_displacement_m']:.2f} m\n"
        f"Forward steps under 0.02 m: {status['invalid_forwards']}\n"
        f"Handback: {readable}\n"
        f"Walker emitted STOP: {'yes' if status['walker_stop'] else 'no'}\n"
        "The images follow in trajectory order. The last image is the front view at this handback."
    )


def message_text(data):
    if not isinstance(data, dict):
        return str(data or "")
    if "choices" in data:
        try:
            return data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError):
            return ""
    for key in ("content", "text"):
        if isinstance(data.get(key), str):
            return data[key]
    return ""


def _motion_token(value):
    if isinstance(value, bool):
        return ""
    if isinstance(value, (int, float)) and int(value) == value and int(value) == 180:
        return TURN_AROUND
    # Reject other face angles explicitly so they do not slip through as empty continue.
    if isinstance(value, (int, float)) and int(value) == value and int(value) in (90, -90):
        return ""
    token = str(value or "").strip().lower().replace(" ", "").replace("−", "-")
    if token in ("90", "+90", "-90"):
        return ""
    if token.startswith("-"):
        token = "-" + token[1:].replace("-", "_")
    else:
        token = token.replace("-", "_")
    return ALIASES.get(token, "")


def parse_planner(data):
    """Return a decision dict, or None when the reply is not a usable decision."""
    text = message_text(data).strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)\s*```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1).strip()
    try:
        obj = json.loads(text)
    except (TypeError, ValueError):
        return None
    if not isinstance(obj, dict):
        return None
    decision = str(obj.get("decision", "")).strip().lower().replace("-", "_").replace(" ", "_")
    motion = _motion_token(obj.get("next_motion"))
    if decision in ("lookaround",):
        decision = "look_around"
    if decision in ("turnaround",):
        decision = TURN_AROUND
    if motion == "look_around":
        decision = "look_around"
    if decision == TURN_AROUND or motion == TURN_AROUND:
        decision = TURN_AROUND
        motion = TURN_AROUND
    if decision not in ("continue", "stop", "look_around", TURN_AROUND):
        return None
    instruction = obj.get("instruction") or ""
    reason = obj.get("reason") or ""
    target = obj.get("target") or ""
    if not isinstance(instruction, str):
        instruction = ""
    if not isinstance(reason, str):
        reason = ""
    if not isinstance(target, str):
        target = ""
    if decision == TURN_AROUND:
        motion = TURN_AROUND
    elif decision != "continue":
        motion = ""
    elif motion not in MOTIONS:
        motion = ""
    return {
        "decision": decision,
        "instruction": instruction.strip(),
        "reason": reason.strip(),
        "target": target.strip(),
        "next_motion": motion,
    }


def parse_escape(data):
    """Return {side, reason} or None. Only left/right are accepted."""
    text = message_text(data).strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)\s*```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1).strip()
    try:
        obj = json.loads(text)
    except (TypeError, ValueError):
        return None
    if not isinstance(obj, dict):
        return None
    reason = obj.get("reason") or ""
    if not isinstance(reason, str):
        reason = ""
    side = str(obj.get("side") or "").strip().lower().replace("-", "_").replace(" ", "_")
    decision = str(obj.get("decision") or "").strip().lower().replace("-", "_").replace(" ", "_")
    if side in ("escape_left", "turn_left", "left_60", "l"):
        side = "left"
    if side in ("escape_right", "turn_right", "right_60", "r"):
        side = "right"
    if decision in ("left", "escape_left"):
        side = "left"
    if decision in ("right", "escape_right"):
        side = "right"
    if side not in ESCAPE_SIDES:
        return None
    return {"side": side, "reason": reason.strip()}


def image_block(policy, image):
    return {
        "type": "image_url",
        "image_url": {"url": "data:image/jpeg;base64," + policy.rgb2base64(image)},
    }


def four_content(policy, original, views, allow_turn_around: bool):
    text = FOUR_RULES + "\n" + _turn_around_rules(allow_turn_around)
    text += f"\n\nOriginal instruction: {original}\nThe four images follow, each with its own label."
    content = [{"type": "text", "text": text}]
    labels = []
    for name in VIEW_ORDER:
        content.append({"type": "text", "text": CAPTION[name]})
        content.append(image_block(policy, views[name]))
        labels.append({"slot_id": f"view_{name}", "label": LABEL[name]})
    return content, labels


def escape_content(policy, original, current, status, used, views):
    text = ESCAPE_RULES + "\n\n" + format_leg(original, current, status, used)
    text += (
        "\n\nIgnore the usual front-view handback sentence above for this phase. "
        "Use only the two ±60° escape images that follow."
    )
    content = [{"type": "text", "text": text}]
    labels = []
    for name in ESCAPE_ORDER:
        content.append({"type": "text", "text": ESCAPE_CAPTION[name]})
        content.append(image_block(policy, views[name]))
        labels.append({"slot_id": f"view_{name}", "label": ESCAPE_LABEL[name]})
    return content, labels
