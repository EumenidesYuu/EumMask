import sys, ctypes as ct

sys.coinit_flags = 0
u = ct.windll.user32
u.SetProcessDpiAwarenessContext(ct.c_void_p(-4))
import win32gui as g, win32process, win32api, win32ui
import numpy as np
from pywinauto.uia_defines import IUIA
import hashlib, os
from dataclasses import dataclass


def windows():
    result = []

    def check(h, _):
        if not g.IsWindowVisible(h) or not g.GetClassName(h).startswith(
            ("Qt", "WeChat")
        ):
            return
        try:
            if g.GetWindow(h, 4):
                return
            if g.GetWindowText(h) not in ("微信", "Weixin", "WeChat"):
                left, top, right, bottom = g.GetWindowRect(h)
                if right - left < 550 or bottom - top < 380:
                    return
            pid = win32process.GetWindowThreadProcessId(h)[1]
            p = win32api.OpenProcess(0x410, False, pid)
            exe = os.path.basename(win32process.GetModuleFileNameEx(p, 0)).lower()
            p.Close()
            if exe in ("weixin.exe", "wechat.exe"):
                result.append(h)
        except Exception:
            pass

    g.EnumWindows(check, None)
    return sorted(
        result, key=lambda h: g.GetWindowText(h) not in ("微信", "Weixin", "WeChat")
    )


def capture(h, box):
    x, y, r, b = box
    w, t = r - x, b - y
    dc = g.GetWindowDC(h)
    src = win32ui.CreateDCFromHandle(dc)
    dst = src.CreateCompatibleDC()
    bmp = win32ui.CreateBitmap()
    try:
        bmp.CreateCompatibleBitmap(src, w, t)
        old = dst.SelectObject(bmp)
        try:
            if not u.PrintWindow(h, dst.GetSafeHdc(), 2):
                raise ValueError()
            return np.frombuffer(bmp.GetBitmapBits(True), np.uint8).reshape(t, w, 4)[
                :, :, :3
            ]
        finally:
            dst.SelectObject(old)
    finally:
        dst.DeleteDC()
        src.DeleteDC()
        g.ReleaseDC(h, dc)
        g.DeleteObject(bmp.GetHandle())


def find(root, prop, value, scope=4):
    a = root.FindAll(scope, IUIA().iuia.CreatePropertyCondition(prop, value))
    return [a.GetElement(i) for i in range(a.Length)]


def rect(c):
    v = c.CurrentBoundingRectangle
    return v.left, v.top, v.right, v.bottom


@dataclass
class Frame:
    box: tuple
    view: tuple
    group: str
    dpi: int
    rows: list
    img: np.ndarray
    ids: tuple = ()
    before: dict = None


def read(h, expected=None, cache=None):
    if g.IsIconic(h) or not g.IsWindowVisible(h):
        raise ValueError("请还原微信")
    box = g.GetWindowRect(h)
    # Only reuse controls while the same host and group title remain visible.
    import time

    now = time.monotonic()
    if cache and cache.get("host") == h and now - cache["time"] < 0.75:
        title, panel = cache["pair"]
        if title.CurrentIsOffscreen or panel.CurrentIsOffscreen:
            cache.clear()
            return None
    else:
        root = IUIA().iuia.ElementFromHandle(h)
        bars = find(root, 30012, "mmui::ChatTitleBarChatRoomView")
        if len(bars) != 1:
            raise ValueError("请打开微信群聊")
        bar = bars[0]
        names = [c for c in find(bar, 30012, "mmui::XTextView") if c.CurrentName]
        if not names:
            raise ValueError("未找到群名")
        title = names[0]
        x, y, r, b = rect(bar)
        lists = [
            c
            for c in find(root, 30003, 50008)
            if abs(rect(c)[0] - x) < 6 and rect(c)[1] >= b - 4
        ]
        if len(lists) != 1:
            raise ValueError("未找到消息列表")
        panel = lists[0]
        if cache is not None:
            cache.update(host=h, time=now, pair=(title, panel))

    def identity():
        return hashlib.sha256(title.CurrentName.encode()).hexdigest()

    key = identity()
    if expected and key != expected:
        return None
    view = rect(panel)
    a = IUIA().iuia
    request = a.CreateCacheRequest()
    request.AddProperty(30001)  # BoundingRectangle
    request.AddProperty(30000)  # RuntimeId
    cond = a.CreatePropertyCondition(30003, 50007)

    def snapshot():
        nodes = panel.FindAllBuildCache(2, cond, request)
        result = {}
        for i in range(nodes.Length):
            e = nodes.GetElement(i)
            v = e.CachedBoundingRectangle
            uid = tuple(e.GetCachedPropertyValue(30000))
            if not uid or uid in result:
                raise ValueError("消息边界异常")
            result[uid] = (v.left, v.top, v.right, v.bottom)
        return result

    initial = snapshot()
    frame = capture(h, box)
    after = snapshot()

    # Qt can recycle a row between two accessibility calls. Retry a torn
    # geometry snapshot once without repainting or covering the whole list.
    def coherent(items):
        previous = None
        for l, t, r, b in items.values():
            if (
                l != view[0]
                or r != view[2]
                or b <= t
                or (previous is not None and t < previous)
            ):
                return False
            previous = b
        return bool(items)

    if not coherent(after):
        after = snapshot()
    rows = list(after.values())
    ids = tuple(after)
    if (
        not rows
        or box != g.GetWindowRect(h)
        or view != rect(panel)
        or key != identity()
        or (expected is None and initial != after)
    ):
        raise ValueError("等待消息位置稳定")
    l, t, r, b = view
    if not (box[0] <= l < r <= box[2] and box[1] <= t < b <= box[3]):
        raise ValueError("窗口位置异常")
    img = frame[t - box[1] : b - box[1], l - box[0] : r - box[0]]
    return Frame(
        box,
        view,
        key,
        u.GetDpiForWindow(h),
        [(a - l, c - t, d - l, e - t) for a, c, d, e in rows],
        img,
        ids,
        {uid: (v[1] - t, v[3] - t) for uid, v in initial.items()},
    )
