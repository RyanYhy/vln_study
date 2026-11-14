"""Planner briefing and reply parser. The walker prompt is not built here."""
import json
import re

from leg import ACTION_BUDGET, REASON_TEXT
from views import CAPTION, LABEL, VIEW_ORDER

FRONT_RULES = """You are the planner for one vision-language navigation episode. A separate walker chooses the moves. You do not output MOVE_FORWARD, TURN_LEFT, or TURN_RIGHT. You are not given the distance to the goal.

The image is the front view. Ask for the other views before a large turn:
{"decision":"look_around","reason":"why"}
look_around does not move the body and does not use a navigation step. The next reply shows front, left, back, and right from this same position. Use it when the passage you want is not the one in this front view. Words such as "turn around" or "180 degrees" in the instruction do not by themselves request a turn.

Return only JSON:
{"decision":"look_around","reason":"why"}
{"decision":"continue","target":"the thing you are going to","next_motion":"forward","instruction":"instruction sentence for the walker","reason":"why"}
{"decision":"continue","target":"the thing you are going to","next_motion":"turn_left","instruction":"instruction sentence for the walker","reason":"why"}
{"decision":"continue","target":"the thing you are going to","next_motion":"turn_right","instruction":"instruction sentence for the walker","reason":"why"}
{"decision":"stop","reason":"why"}

next_motion is the only field that moves the body on this front view.
forward: the passage you want is in front of you and can be walked into, even if it is left or right of the vertical midline. The walker then moves.
turn_left or turn_right: a 30° adjustment. The body turns 30° that way, then you see the new front view before the walker moves.
90, 180, and -90 are not available until the four views are shown.
target names the thing in this image. target does not choose the motion.
If reason says to move forward, next_motion must be forward.
A mention in reason does not move the body unless next_motion says the same action. On continue, instruction replaces only the walker's instruction sentence. Leave instruction empty to keep the current sentence. A stop from this front view is not final: four views are shown next, and only the following reply can end the episode."""

FRONT_NO_LOOK = """You are the planner for one vision-language navigation episode. A separate walker chooses the moves. You do not output MOVE_FORWARD, TURN_LEFT, or TURN_RIGHT. You are not given the distance to the goal.

The image is the front view. look_around was already used since the last move. It is not available again until the body moves.

Return only JSON:
{"decision":"continue","target":"the thing you are going to","next_motion":"forward","instruction":"instruction sentence for the walker","reason":"why"}
{"decision":"continue","target":"the thing you are going to","next_motion":"turn_left","instruction":"instruction sentence for the walker","reason":"why"}
{"decision":"continue","target":"the thing you are going to","next_motion":"turn_right","instruction":"instruction sentence for the walker","reason":"why"}
{"decision":"stop","reason":"why"}

next_motion is the only field that moves the body on this front view.
forward: the passage you want is in front of you and can be walked into, even if it is left or right of the vertical midline. The walker then moves.
turn_left or turn_right: a 30° adjustment. The body turns 30° that way, then you see the new front view before the walker moves.
90, 180, and -90 are not available on this front view.
target names the thing in this image. target does not choose the motion.
If reason says to move forward, next_motion must be forward.
A mention in reason does not move the body unless next_motion says the same action. On continue, instruction replaces only the walker's instruction sentence. Leave instruction empty to keep the current sentence. A stop from this front view is not final."""

FOUR_RULES = """You are the planner for one vision-language navigation episode. A separate walker chooses the moves. You do not output MOVE_FORWARD, TURN_LEFT, or TURN_RIGHT. You are not given the distance to the goal.

The four images just added are front, left, back, and right from the same position. The body has not turned for this look. Left is 90° left of front, back is 180° from front, and right is 90° right of front.

Return only JSON:
{"decision":"continue","target":"the thing you are going to","next_motion":"forward","instruction":"instruction sentence for the walker","reason":"why"}
{"decision":"continue","target":"the thing you are going to","next_motion":"turn_left","instruction":"instruction sentence for the walker","reason":"why"}
{"decision":"continue","target":"the thing you are going to","next_motion":"turn_right","instruction":"instruction sentence for the walker","reason":"why"}
{"decision":"continue","target":"the thing you are going to","next_motion":"90","instruction":"instruction sentence for the walker","reason":"why"}
{"decision":"continue","target":"the thing you are going to","next_motion":"180","instruction":"instruction sentence for the walker","reason":"why"}
{"decision":"continue","target":"the thing you are going to","next_motion":"-90","instruction":"instruction sentence for the walker","reason":"why"}
{"decision":"stop","reason":"why"}

next_motion is the only field that moves the body.
forward: the passage you want is in the front image and can be walked into, even if it is left or right of the vertical midline. The walker then moves.
turn_left or turn_right: a 30° adjustment when the passage is already near the front. The body turns 30°, then you see the new front view.
90: the thing you want is in the left image. The body turns 90° left so that image becomes the front view. This uses 6 of the 50 action steps. You then see the new front view before the walker moves.
180: the thing you want is in the back image. The body turns 180°. This uses 12 of the 50 action steps. You then see the new front view before the walker moves.
-90: the thing you want is in the right image. The body turns 90° right. This uses 6 of the 50 action steps. You then see the new front view before the walker moves.
Choose 90, 180, or -90 only because the target is in that image. Do not choose 180 only because the instruction says "turn around" or "180 degrees".
look_around is not available in this reply.
target names the thing in the image you chose. target does not choose the motion.
If reason says to move forward, next_motion must be forward.
A mention in reason does not move the body unless next_motion says the same action. On continue, instruction replaces only the walker's instruction sentence. Leave instruction empty to keep the current sentence."""

STOP_CHECK = """The previous reply said stop. That stop has not been accepted. The four images are from the same position. Stop only if these views show that the original instruction's endpoint has been reached. If it has not, continue and choose the next motion, including 90, 180, or -90 when the target is in the left, back, or right image. A second stop, with no move in between, ends the episode."""

FACE = ("90", "180", "-90")
SMALL = ("forward", "turn_left", "turn_right")
MOTIONS = SMALL + FACE

ALIASES = {
    "90": "90", "+90": "90", "face_left": "90",
    "180": "180", "face_back": "180",
    "-90": "-90", "face_right": "-90",
    "forward": "forward",
    "turn_left": "turn_left", "turnleft": "turn_left",
    "turn_right": "turn_right", "turnright": "turn_right",
    "look_around": "look_around", "lookaround": "look_around",
}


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
    if isinstance(value, (int, float)) and int(value) == value and int(value) in (90, 180, -90):
        return str(int(value))
    token = str(value or "").strip().lower().replace(" ", "").replace("−", "-")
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
    if decision == "lookaround":
        decision = "look_around"
    if motion == "look_around":
        decision = "look_around"
    if decision not in ("continue", "stop", "look_around"):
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
    if decision != "continue":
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


def image_block(policy, image):
    return {
        "type": "image_url",
        "image_url": {"url": "data:image/jpeg;base64," + policy.rgb2base64(image)},
    }


def four_content(policy, original, views, stop_check):
    text = FOUR_RULES
    if stop_check:
        text += "\n\n" + STOP_CHECK
    text += f"\n\nOriginal instruction: {original}\nThe four images follow, each with its own label."
    content = [{"type": "text", "text": text}]
    labels = []
    for name in VIEW_ORDER:
        content.append({"type": "text", "text": CAPTION[name]})
        content.append(image_block(policy, views[name]))
        labels.append({"slot_id": f"view_{name}", "label": LABEL[name]})
    return content, labels
