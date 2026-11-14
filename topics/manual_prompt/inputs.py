"""Input plugins compile the ordered messages used by preview and recorded transport."""
import copy
import ast
import re

ACTIONS = {"STOP", "MOVE_FORWARD", "TURN_LEFT", "TURN_RIGHT"}


def text(value, name, limit=100000):
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError(f"{name} 必须是文本，且不超过 {limit} 个字符")
    return value


class InputPlugin:
    id, title, version = "", "", 1

    def manifest(self):
        return dict(id=self.id, title=self.title, version=self.version, module=f"/static/plugins/{self.id}.mjs")

    def defaults(self, context):
        return {}

    def apply(self, value, context, bundle):
        raise NotImplementedError


class InstructionPlugin(InputPlugin):
    id, title = "instruction", "本轮 instruction"

    def defaults(self, context):
        return {"text": context["instruction"]}

    def apply(self, value, context, bundle):
        bundle["instruction"] = text(value.get("text"), "instruction", 50000)


class PromptPlugin(InputPlugin):
    id, title = "prompt", "完整 prompt"

    def defaults(self, context):
        return {"template": context["template"]}

    def apply(self, value, context, bundle):
        bundle["template"] = text(value.get("template"), "prompt")
        if set(value) != {"template"}:
            raise ValueError("完整正文只接受 template；System prompt 已移除")
        if not bundle["template"].strip():
            raise ValueError("prompt 不能为空")


class ImagesPlugin(InputPlugin):
    id, title = "images", "输入图片与含义"

    def defaults(self, context):
        return {"items": [dict(asset_id=context["current_asset"], description="Current first-person observation.")]}

    def apply(self, value, context, bundle):
        items = value.get("items")
        if not isinstance(items, list) or len(items) > 24:
            raise ValueError("每轮最多选择 24 张图片")
        blocks, labels = [], []
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                raise ValueError("图片卡片格式无效")
            asset_id = item.get("asset_id")
            asset = context["assets"].get(asset_id) if isinstance(asset_id, str) else None
            if asset is None:
                raise ValueError("图片不存在或不属于本次 episode")
            description = text(item.get("description", ""), "图片含义", 5000).strip()
            if not description:
                raise ValueError("每张图片都需要填写给模型的含义说明")
            if asset["source_kind"] == "observation":
                source = f"Observation before action at step {asset['step']}."
            elif asset["source_kind"] == "replay_input":
                source = "Image copied from the source request."
                if asset.get("step") is not None:source += f" Original source step {asset['step']}."
            else:
                source = "User-uploaded reference image; no simulator step is implied."
            label = f"Image {index + 1} [{asset_id}]. {source} {description}"
            blocks.extend([{"type": "text", "text": label},
                           {"type": "image_url", "image_url": {"url": context["image_url"](asset_id)}}])
            labels.append(dict(slot_id=asset_id, label=label, description=description, source_kind=asset["source_kind"],
                               source_step=asset.get("step"), source_sha256=asset["sha256"]))
        bundle["image_blocks"], bundle["image_labels"] = blocks, labels


PLUGINS = {}


def register_plugin(plugin):
    if not re.fullmatch(r"[a-z][a-z0-9_-]*", plugin.id) or plugin.id in PLUGINS:
        raise ValueError("插件 ID 无效或重复")
    PLUGINS[plugin.id] = plugin


for _plugin in (InstructionPlugin(), PromptPlugin(), ImagesPlugin()):
    register_plugin(_plugin)


def defaults(context):
    return {key: plugin.defaults(context) for key, plugin in PLUGINS.items()}


def compile_input(editor, context):
    if not isinstance(editor, dict) or set(editor) != set(PLUGINS):
        raise ValueError("编辑数据的插件字段不完整或包含未知插件")
    bundle = {}
    for key, plugin in PLUGINS.items():
        if not isinstance(editor[key], dict):
            raise ValueError(f"{key} 插件输入必须是对象")
        plugin.apply(copy.deepcopy(editor[key]), context, bundle)
    replacements = {"instruction": bundle["instruction"], "history": repr(context["history"]), "step": str(context["step"])}
    # One substitution pass: placeholders inside instruction stay literal.
    body = re.sub(r"\{\{(instruction|history|step)\}\}", lambda m: replacements[m[1]], bundle["template"])
    messages = [{"role": "user", "content": [{"type": "text", "text": body}] + bundle["image_blocks"]}]
    history, source = [], "not_structured"
    match = re.search(r"(?:Action History|History|动作历史)\s*[:：]\s*(\[[^\n]*\])", body, re.I)
    if match:
        try:
            parsed = ast.literal_eval(match[1])
            if isinstance(parsed, list) and len(parsed) <= 1000 and all(isinstance(a, str) and a in ACTIONS for a in parsed):
                history, source = parsed, "body"
        except (ValueError, SyntaxError, RecursionError):
            pass
    elif "{{history}}" in bundle["template"]:
        history, source = list(context["history"]), "actual_placeholder"
    return dict(messages=messages, image_labels=bundle["image_labels"], input_history=history,
                input_history_source=source, instruction_used="{{instruction}}" in bundle["template"],
                instruction=bundle["instruction"])


def preview(compiled):
    result = copy.deepcopy(compiled["messages"])
    labels = iter(compiled["image_labels"])
    for message in result:
        if isinstance(message["content"], list):
            for block in message["content"]:
                if block["type"] == "image_url":
                    label = next(labels)
                    block["image_url"] = dict(asset_id=label["slot_id"], sha256=label["source_sha256"])
    return result
