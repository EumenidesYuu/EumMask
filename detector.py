from pathlib import Path
import os
import numpy as np

import sys
FILE=Path(sys.executable).parent/"visual-rule.npz"


def save(rule):
    temp = FILE.with_suffix(".tmp")
    try:
        with temp.open("wb") as out:
            np.savez_compressed(out, **rule)
        os.replace(temp, FILE)
    finally:
        temp.unlink(missing_ok=True)


def load():
    if FILE.exists():
        with np.load(FILE, allow_pickle=False) as data:
            return {k: v.item() if v.ndim == 0 else v for k, v in data.items()}


def cut(img, x, y, w, h):
    if x < 0 or y < 0:
        raise ValueError("请选完整的头像和昵称")
    a = img[y : y + h, x : x + w]
    if a.shape != (h, w, 3) or a.std() < 6:
        raise ValueError("选区不完整或特征太少")
    return a.copy()


def calibrate(f, avatar, nick):
    x, y, w, h = avatar
    a, b, c, d = nick
    scale = f.dpi / 96
    if not (
        0 < x < 55 * scale
        and 19 * scale <= min(w, h) <= max(w, h) <= 48 * scale
        and abs(w - h) < 10 * scale
        and x + w - 3 <= a <= x + w + 50 * scale
        and y - 6 * scale <= b
        and b + d <= y + 22 * scale
        and 5 * scale <= d <= 21 * scale
        and c >= 8
    ):
        raise ValueError("先紧贴左侧头像框选，再只框右上方昵称")
    matches = [
        t for _, t, _, e in f.rows if 0 <= t <= y and y + h <= e and y - t <= 23 * scale
    ]
    if len(matches) != 1:
        raise ValueError("请选顶部完整的一条群消息")
    return dict(
        group=f.group,
        dpi=f.dpi,
        x=x,
        y=y - matches[0],
        nx=a,
        ny=b - matches[0],
        avatar=cut(f.img, *avatar),
        nick=cut(f.img, *nick),
    )


def similar(img, x, y, ref, limit):
    h, w = ref.shape[:2]
    if min(x, y) < 0 or x + w > img.shape[1] or y + h > img.shape[0]:
        return False
    diff = img[y : y + h, x : x + w].astype(np.float32) - ref
    return np.mean(diff * diff) <= limit**2


def match_visible(img, x, y, ref, limit, minimum):
    start = max(0, -y)
    stop = min(len(ref), len(img) - y)
    if stop - start < min(minimum, len(ref)):
        return False
    part = ref[start:stop]
    return part.std() > 5 and similar(img, x, y + start, part, limit)


def candidates(img, rule):
    # Scan a thin stripe first, then verify both full templates at the same shift.
    h = len(img)
    x = rule["x"]
    ref = rule["avatar"]
    if x + ref.shape[1] > img.shape[1]:
        return []
    mid = min(13, len(ref) // 2)
    stripe = img[:, x : x + ref.shape[1] : 2, :].astype(np.float32)
    delta = stripe - ref[mid, ::2, :]
    hits = np.flatnonzero(np.mean(delta * delta, axis=(1, 2)) <= 12**2)
    result = []
    for line in hits:
        top = int(line) - mid - rule["y"]
        if match_visible(img, x, top + rule["y"], ref, 6, 19) and match_visible(
            img, rule["nx"], top + rule["ny"], rule["nick"], 3, 11
        ):
            result.append(top)
    return result


def locate(f, rule):
    if f.group != rule["group"]:
        return [], {}
    if f.dpi != rule["dpi"]:
        raise ValueError("缩放已变化，请重新校准")
    H, W = f.img.shape[:2]
    result = []
    prev = -100000
    positions = {}
    for l, t, r, b in f.rows:
        if t < prev or t >= b or l != 0 or r != W:
            raise ValueError("消息边界异常")
        prev = b
    before = getattr(f, "before", None) or {}
    for top in candidates(f.img, rule):
        options = []
        for i, (_, t, _, b) in enumerate(f.rows):
            if b <= 0 or t >= H or b - t < rule["y"] + len(rule["avatar"]):
                continue
            first, last = before.get(f.ids[i], (t, b)) if before else (t, b)
            if last - first != b - t:
                continue
            # Match only within this row's measured travel. For a stale Qt
            # position allow a few extra pixels, never a whole neighbouring row.
            gap = max(min(first, t) - top, top - max(first, t), 0)
            if gap <= (12 if before else 1):
                options.append((gap, i))
        if len(options) != 1:
            continue
        _, i = options[0]
        _, t, _, b = f.rows[i]
        if i in positions:
            continue
        positions[i] = top
        result.append((0, max(0, t), W, min(H, b)))
    return sorted(result), positions


def detect(f, rule):
    return locate(f, rule)[0]


def background(img):
    b, g, r = np.median(img[:, 3:9], axis=(0, 1)).astype(int)
    return int(r + 256 * g + 65536 * b)


class Tracker:
    """Retain compact row signatures only for confirmed targets, never chat pixels."""

    def __init__(self):
        self.previous = {}

    def detect(self, f, rule):
        from zlib import crc32

        boxes, positions = locate(f, rule)
        old, self.previous = self.previous, {}
        if f.group != rule["group"]:
            return []
        H, W = f.img.shape[:2]
        for idx, (uid, (l, t, r, b)) in enumerate(zip(f.ids, f.rows)):
            start, end = max(0, t), min(H, b)
            if end <= start or not uid or f.ids.count(uid) != 1:
                continue
            key = (uid, b - t, W, f.group)
            rect = (0, start, W, end)
            confirmed = rect in boxes
            if not confirmed and (key not in old or t >= 0):
                continue
            # Hash individual horizontal strips at row-relative offsets. Ignore
            # empty background and the scrollbar, and discard on any mismatch.
            image_top = positions.get(idx, t)
            start, end = max(0, image_top), min(H, image_top + b - t)
            roi = f.img[start:end, rule["nx"] : min(W - 16, rule["nx"] + 320) : 2, 1]
            if not roi.size:
                continue
            marks = {
                i + start - image_top: crc32(roi[i].tobytes())
                for i in np.flatnonzero(np.ptp(roi, axis=1) > 14)
            }
            if not confirmed:
                # A smooth scroll may advance between PrintWindow and UIA.
                # Align only within this control's measured displacement.
                first = (getattr(f, "before", None) or {}).get(uid, (t, b))[0]
                for offset in sorted(
                    range(
                        max(-96, min(0, t - first) - 4),
                        min(96, max(0, t - first) + 4) + 1,
                    ),
                    key=abs,
                ):
                    overlap = [y for y in marks if y + offset in old[key]]
                    if len(overlap) >= 4 and all(
                        marks[y] == old[key][y + offset] for y in overlap
                    ):
                        marks = {
                            y + offset: v
                            for y, v in marks.items()
                            if 0 <= y + offset < b - t
                        }
                        break
                else:
                    continue
                boxes.append(rect)
            self.previous[key] = marks
        return sorted(boxes)
