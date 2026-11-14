"""Ordered stages of one instruction, and the pictures each planner question receives."""
import re

import numpy as np

from leg import sample_indices
from views import LABEL, VIEW_ORDER

MOTION = re.compile(
    r"\b(go|walk|turn|enter|exit|pass|stop|continue|head|proceed|leave|cross|move)\b",
    re.IGNORECASE,
)
SUPPLEMENT = re.compile(
    r"^(that|that's|this|it's|it is|there|where you|you will wait|wait there|which is)\b",
    re.IGNORECASE,
)


def split_sentences(text):
    parts = re.split(r"(?<=[.!?])\s+", (text or "").strip())
    return [part.strip() for part in parts if part.strip()]


def split_stages(instruction):
    """Group period-separated sentences. A sentence with no new move joins the previous stage."""
    sentences = split_sentences(instruction)
    if not sentences:
        stripped = (instruction or "").strip()
        return [stripped] if stripped else []
    stages = []
    for sentence in sentences:
        if not stages or _starts_stage(sentence):
            stages.append(sentence)
        else:
            stages[-1] = (stages[-1].rstrip() + " " + sentence).strip()
    return stages


def _starts_stage(sentence):
    if SUPPLEMENT.match(sentence.strip()):
        return False
    return MOTION.search(sentence) is not None


def normalize(text):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", (text or "").lower())).strip()


def matches_later_stage(sentence, stages, index):
    """True when the walker sentence copies a stage that is still ahead."""
    written = normalize(sentence)
    if len(written) < 12:
        return False
    for later in stages[index + 1:]:
        target = normalize(later)
        if written == target or written in target:
            return True
    return False


def apply_place_sentence(stages, index, current, written, clause_done, allow_advance):
    """Keep the place sentence, or move one stage after the body has walked."""
    advanced = bool(allow_advance and clause_done and index < len(stages) - 1)
    if advanced:
        index += 1
    rejected = bool(written) and matches_later_stage(written, stages, index)
    if written and not rejected:
        sentence = written.strip()
    elif advanced:
        sentence = stages[index]
    else:
        sentence = current
    return index, sentence, advanced, rejected


class StageRoute:
    """Front views of the stage being walked, plus a first/last pair for each finished stage."""

    def __init__(self):
        self.frames = []
        self.finished = []

    def note(self, rgb):
        image = np.array(rgb, copy=True)
        if self.frames and np.array_equal(self.frames[-1], image):
            return
        self.frames.append(image)

    def sample(self, k=4):
        if not self.frames:
            return []
        return [self.frames[index] for index in sample_indices(len(self.frames), k)]

    def finish(self):
        if not self.frames:
            return
        self.finished.append((self.frames[0], self.frames[-1]))
        self.frames = []


def _front_labels(count, total):
    return [f"当前阶段前视 {number}/{total}" for number in range(1, count + 1)]


def handback_images(fronts):
    labels = _front_labels(len(fronts), len(fronts))
    return list(fronts), labels


def directional_images(fronts, views):
    """Route fronts, then the four views. The current front is sent once, as 前视."""
    earlier = list(fronts[:-1]) if fronts else []
    images = earlier
    labels = _front_labels(len(earlier), len(fronts) if fronts else 1)
    for name in VIEW_ORDER:
        images.append(views[name])
        labels.append(LABEL[name])
    return images, labels


def stop_images(finished, fronts, views):
    images, labels = [], []
    for number, (first, last) in enumerate(finished, start=1):
        images.append(first)
        labels.append(f"第 {number} 阶段的第一张前视")
        if not np.array_equal(first, last):
            images.append(last)
            labels.append(f"第 {number} 阶段判定走完时的前视")
    extra_images, extra_labels = directional_images(fronts, views)
    return images + extra_images, labels + extra_labels
