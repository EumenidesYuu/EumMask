import win32gui as g, win32con as C, win32api
import ctypes as ct

u = ct.windll.user32


class Mask:
    def __init__(self):
        self.handles = []
        self.color = None
        self.state = None
        wc = g.WNDCLASS()
        wc.lpszClassName = "ChatMaskLayer" + str(id(self))
        wc.hInstance = win32api.GetModuleHandle(None)
        wc.lpfnWndProc = self.proc
        self.atom = g.RegisterClass(wc)
        self.instance = wc.hInstance

    def proc(self, h, msg, w, l):
        if msg == C.WM_NCHITTEST:
            return C.HTTRANSPARENT
        if msg == C.WM_MOUSEACTIVATE:
            return C.MA_NOACTIVATE
        if msg == C.WM_PAINT:
            dc, ps = g.BeginPaint(h)
            brush = g.CreateSolidBrush(self.color)
            try:
                g.FillRect(dc, g.GetClientRect(h), brush)
            finally:
                g.DeleteObject(brush)
                g.EndPaint(h, ps)
            return 0
        return g.DefWindowProc(h, msg, w, l)

    def clear(self):
        if self.state is not None:
            for h in self.handles:
                g.ShowWindow(h, C.SW_HIDE)
            self.state = None

    def anchor(self, host):
        # Remain immediately above Weixin but behind overlapping applications.
        if not host:
            return C.HWND_TOPMOST
        above = g.GetWindow(host, C.GW_HWNDPREV)
        while above in self.handles:
            above = g.GetWindow(above, C.GW_HWNDPREV)
        pinned = g.GetWindowLong(host, C.GWL_EXSTYLE) & C.WS_EX_TOPMOST
        if pinned:
            return above or C.HWND_TOPMOST
        if above and not g.GetWindowLong(above, C.GWL_EXSTYLE) & C.WS_EX_TOPMOST:
            return above
        return C.HWND_TOP

    def aligned(self, host, count):
        if not host:
            return True
        other = host
        remaining = set(self.handles[:count])
        while remaining:
            other = g.GetWindow(other, C.GW_HWNDPREV)
            if other not in self.handles:
                return False
            remaining.discard(other)
        return True

    def draw(self, view, boxes, color, host=None):
        if not boxes:
            self.clear()
            return
        anchor = self.anchor(host)
        state = (view, boxes, color, host, anchor)
        if state == self.state and self.aligned(host, len(boxes)):
            return
        self.state = state
        self.color = color
        for i, (l, t, r, b) in enumerate(boxes):
            if i >= len(self.handles):
                ex = (
                    C.WS_EX_TOOLWINDOW
                    | C.WS_EX_NOACTIVATE
                    | C.WS_EX_TRANSPARENT
                    | C.WS_EX_LAYERED
                )
                h = g.CreateWindowEx(
                    ex, self.atom, "", C.WS_POPUP, 0, 0, 1, 1, 0, 0, self.instance, None
                )
                self.handles.append(h)
                g.SetLayeredWindowAttributes(h, 0, 255, C.LWA_ALPHA)
            h = self.handles[i]
            if (
                host
                and not g.GetWindowLong(host, C.GWL_EXSTYLE) & C.WS_EX_TOPMOST
                and g.GetWindowLong(h, C.GWL_EXSTYLE) & C.WS_EX_TOPMOST
            ):
                g.SetWindowPos(
                    h,
                    C.HWND_NOTOPMOST,
                    0,
                    0,
                    0,
                    0,
                    C.SWP_NOMOVE | C.SWP_NOSIZE | C.SWP_NOACTIVATE,
                )
            g.SetWindowPos(
                h,
                anchor,
                l + view[0],
                t + view[1],
                r - l,
                b - t,
                C.SWP_NOACTIVATE | C.SWP_SHOWWINDOW,
            )
            g.InvalidateRect(h, None, True)
            g.UpdateWindow(h)
        for h in self.handles[len(boxes) :]:
            g.ShowWindow(h, C.SW_HIDE)

    def safe(self, h, box, view, check_overlap=False):
        if not g.IsWindowVisible(h) or g.IsIconic(h) or g.GetWindowRect(h) != box:
            return False
        cloaked = ct.c_int()
        ct.windll.dwmapi.DwmGetWindowAttribute(h, 14, ct.byref(cloaked), 4)
        if cloaked.value:
            return False
        if not check_overlap:
            return True
        l, t, r, b = view
        above = g.GetWindow(h, C.GW_HWNDPREV)
        for _ in range(200):
            if not above:
                return True
            if (
                above not in self.handles
                and g.IsWindowVisible(above)
                and not g.IsIconic(above)
            ):
                x, y, a, z = g.GetWindowRect(above)
                if max(x, l) < min(a, r) and max(y, t) < min(z, b):
                    cloaked = ct.c_int()
                    ct.windll.dwmapi.DwmGetWindowAttribute(
                        above, 14, ct.byref(cloaked), 4
                    )
                    if not cloaked.value:
                        return False
            above = g.GetWindow(above, C.GW_HWNDPREV)
        return False

    def close(self):
        for h in self.handles:
            g.DestroyWindow(h)
        g.UnregisterClass(self.atom, self.instance)
