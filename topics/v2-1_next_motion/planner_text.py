"""Planner briefing and reply parser. The walker prompt is not built here."""
import json
import re

from leg import ACTION_BUDGET, REASON_TEXT

BRIEFING = """You are the planner for one vision-language navigation episode. A separate walker chooses the moves. You do not output MOVE_FORWARD, TURN_LEFT, or TURN_RIGHT.

You see the original instruction and the instruction the walker just used. Each time the walker returns, this conversation gains that leg's status and up to four front-view images sampled along the leg, including its end view. Earlier legs stay earlier in the conversation. You are not given the distance to the goal.

The walker's STOP ends only that leg. It does not finish the episode. Finish the episode only when the views and the legs so far show that the original instruction's endpoint has been reached.

Each left or right count is a 15° body turn. The count alone does not show that an instruction clause such as "turn left" is done, and it does not show that the turn was only to center the view. Use the images for that.

Return only JSON:
{"decision":"continue","target":"the thing you are going to","next_motion":"forward","instruction":"instruction sentence for the walker","reason":"why"}
{"decision":"continue","target":"the thing you are going to","next_motion":"turn_left","instruction":"instruction sentence for the walker","reason":"why"}
{"decision":"stop","reason":"why"}

next_motion is the only field that moves the body. Decide it from the last image only.
forward: the passage you want is in front of you and can be walked into, even if it is left or right of the vertical midline. The walker then moves.
turn_left or turn_right: that passage is not the one in front of you, and you cannot enter it without turning. The body turns 30° that way, then you see the new view before the walker moves.
target names the thing in the last image. Do not copy an earlier phrase such as "on the left" if the last image shows it ahead. target does not choose the motion.
If reason says to move forward, next_motion must be forward.
A mention in reason does not move the body unless next_motion says the same action. On continue, instruction replaces only the walker's instruction sentence. Leave instruction empty to keep the current sentence. On stop, the episode ends at the current position."""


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
        "The images follow in trajectory order. The last image is the view at this handback."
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
    decision = str(obj.get("decision", "")).strip().lower()
    if decision not in ("continue", "stop"):
        return None
    instruction = obj.get("instruction") or ""
    reason = obj.get("reason") or ""
    if not isinstance(instruction, str):
        instruction = ""
    if not isinstance(reason, str):
        reason = ""
    target = obj.get("target") or ""
    if not isinstance(target, str):
        target = ""
    motion = str(obj.get("next_motion") or "").strip().lower().replace("-", "_").replace(" ", "_")
    if motion not in ("forward", "turn_left", "turn_right"):
        motion = ""
    return {
        "decision": decision,
        "instruction": instruction.strip(),
        "reason": reason.strip(),
        "target": target.strip(),
        "next_motion": motion,
    }
