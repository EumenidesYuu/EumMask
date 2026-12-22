import visual_mode as visual
import wechat as w
from wechat import g, u
import detector as d
from overlay import Mask
import threading, queue, time, sys
import win32event, win32api
import tkinter as tk
from tkinter import ttk, messagebox
import pystray, comtypes
from PIL import Image, ImageTk, ImageDraw


def worker(tasks, results):
    comtypes.CoInitializeEx(0)
    cache = {}
    tracker = d.Tracker()
    version = None
    try:
        while True:
            ticket, h, rule = tasks.get()
            if (ticket, h) != version:
                cache.clear()
                tracker = d.Tracker()
                version = (ticket, h)
            start = time.monotonic()
            frame = None
            try:
                frame = visual.read(h,rule)
                if frame is None:
                    tracker = d.Tracker()
                    results.put((ticket, start, None, "等待目标群"))
                elif rule is None:
                    results.put((ticket, start, frame, ""))
                else:
                    boxes = visual.detect(frame, rule)
                    data = (
                        frame.box,
                        frame.view,
                        boxes,
                        d.background(frame.img),
                    )
                    results.put((ticket, start, data, ""))
            except ValueError as e:
                cache.clear()
                tracker = d.Tracker()
                msg = str(e)
                results.put(
                    (
                        ticket,
                        start,
                        None,
                        msg
                        if msg.startswith(("请", "未", "等待", "缩放", "窗口", "消息"))
                        else "识别暂停",
                    )
                )
            except Exception:
                cache.clear()
                tracker = d.Tracker()
                results.put((ticket, start, None, "微信界面暂不可用"))
            finally:
                frame = None
    finally:
        comtypes.CoUninitialize()


class Panel:
    def __init__(self):
        self.root = r = tk.Tk()
        r.title("ChatMask  ·  群聊遮罩")
        r.resizable(False, False)
        r.configure(bg="#f4f6f7")
        self.mask = Mask()
        self.tasks, self.results, self.commands = (
            queue.Queue(),
            queue.Queue(),
            queue.Queue(),
        )
        self.rev = 0
        self.wakeup = None
        self.busy = self.cal = self.enabled = False
        self.last = self.next = self.scan = 0
        self.h = None
        self.editor = None
        self.status = tk.StringVar(value="已暂停")
        self.target = tk.StringVar()
        try:
            self.rule = d.load()
        except Exception:
            self.rule = None
        self.active = None

        def label(text="", **kw):
            return tk.Label(r, text=text, bg="#f4f6f7", anchor="w", **kw)

        label("ChatMask", font=("Segoe UI", 19, "bold"), fg="#154638").pack(
            fill="x", padx=24, pady=(15, 0)
        )
        label(
            textvariable=self.status, fg="#087652", font=("Microsoft YaHei UI", 11)
        ).pack(fill="x", padx=25, pady=(2, 18))
        self.select = ttk.Combobox(r, state="readonly", width=42)
        self.select.pack(fill="x", padx=25)
        self.select.bind("<<ComboboxSelected>>", self.choose)
        label(textvariable=self.target, fg="#324241").pack(
            fill="x", padx=25, pady=(16, 4)
        )
        self.thumb = label()
        self.thumb.pack(fill="x", padx=25, pady=(0, 14))
        self.preview()
        label("截图兼容版 0.2   ·   仅本机遮挡，不删除消息",fg="#536563").pack(pady=5)
        actions = tk.Frame(r, bg="#f4f6f7")
        actions.pack(padx=20)
        for i, (name, fun) in enumerate(
            [
                ("启用并收起", self.enable),
                ("暂停", self.pause),
                ("重新校准", self.calibrate),
                ("清除规则", self.erase),
                ("收起到托盘", self.hide),
                ("退出", self.quit),
            ]
        ):
            tk.Button(
                actions,
                text=name,
                command=fun,
                width=12,
                pady=6,
                relief="flat",
                bg="#097959" if i == 0 else "white",
                fg="white" if i == 0 else "#213b36",
            ).grid(row=i // 3, column=i % 3, padx=4, pady=4)
        label("支持后台遮挡  ·  Ctrl + Alt + F12 紧急退出", fg="#536563").pack(
            padx=24, pady=15
        )
        icon = Image.new("RGB", (64, 64), "#087652")
        ImageDraw.Draw(icon).rounded_rectangle((10, 22, 54, 42), 6, fill="white")
        item = pystray.MenuItem

        def action(name):
            return lambda icon, entry: self.commands.put(name)

        self.tray = pystray.Icon(
            "ChatMask",
            icon,
            "ChatMask",
            pystray.Menu(
                item("控制面板", action("open"), default=True),
                item("启用", action("enable")),
                item("暂停", action("pause")),
                item("退出", action("quit")),
            ),
        )
        self.tray.run_detached()
        r.protocol("WM_DELETE_WINDOW", self.hide)
        threading.Thread(
            target=worker, args=(self.tasks, self.results), daemon=True
        ).start()
        self.refresh()
        r.after(20, self.tick)

    def preview(self):
        rule = self.rule
        if rule is None:
            self.target.set("尚未选择群聊和成员")
            self.thumb.configure(image="", text="打开目标群后，点「重新校准」")
            self.thumb.image = None
            return
        self.target.set("目标群指纹  " + rule["group"][:10] + "   /   屏蔽成员")
        a, n = [Image.fromarray(rule[k][:, :, ::-1]) for k in ("avatar", "nick")]
        pic = Image.new(
            "RGB", (a.width + n.width + 10, max(a.height, n.height)), "#f4f6f7"
        )
        pic.paste(a)
        pic.paste(n, (a.width + 10, (pic.height - n.height) // 2))
        self.thumb.image = ImageTk.PhotoImage(pic)
        self.thumb.configure(image=self.thumb.image, text="")

    def refresh(self):
        self.ids = w.windows()
        self.select["values"] = ["微信窗口  #" + str(h) for h in self.ids] or [
            "未找到微信"
        ]
        if self.h not in self.ids:
            self.clear()
            self.rev += 1
            self.cal = False
            self.h = self.ids[0] if self.ids else None
        self.select.current(self.ids.index(self.h) if self.h else 0)
        self.scan = time.monotonic() + 3

    def choose(self, event):
        self.pause()
        if self.ids:
            self.h = self.ids[self.select.current()]

    def open(self):
        self.root.deiconify()
        self.root.lift()

    def hide(self):
        if self.tray.visible:
            self.root.withdraw()
        else:
            self.root.iconify()

    def clear(self):
        self.active = None
        self.mask.clear()

    def pause(self):
        self.rev += 1
        self.enabled = self.cal = False
        self.clear()
        self.status.set("已暂停")
        if self.editor:
            self.editor.destroy()
            self.editor = None
        self.tray.title = "ChatMask · 已暂停"

    def enable(self):
        self.pause()
        self.refresh()
        if self.rule is None:
            self.open()
            self.status.set("请先打开微信并校准")
            return
        self.enabled = True
        self.status.set("已启用 · 等待微信窗口")
        self.tray.title = "ChatMask · 已启用"
        self.hide()

    def erase(self):
        self.pause()
        if messagebox.askyesno("清除规则", "删除本地群名小图、头像和昵称模板？"):
            d.FILE.unlink(missing_ok=True)
            self.rule = None
            self.preview()

    def quit(self):
        self.pause()
        self.mask.close()
        self.tray.stop()
        self.root.destroy()

    def calibrate(self):
        self.pause()
        self.refresh()
        if not self.h:
            self.status.set("请先打开微信")
            return
        self.cal = True
        self.status.set("正在读取选中窗口的群聊…")

    def edit(self, f):
        win = self.editor = tk.Toplevel(self.root)
        win.title("重新校准 · Esc 取消")
        win.transient(self.root)
        win.protocol("WM_DELETE_WINDOW", self.pause)
        win.bind("<Escape>", lambda e: self.pause())
        win.grab_set()
        img = Image.fromarray(f.img[:, :, ::-1])
        scale = min(
            1,
            (win.winfo_screenwidth() - 100) / img.width,
            (win.winfo_screenheight() - 200) / img.height,
        )
        img = img.resize((int(img.width * scale), int(img.height * scale)))
        prompt = tk.StringVar(value="① 框选顶部群名文字，不含人数")
        tk.Label(win, textvariable=prompt, pady=10).pack()
        cv = tk.Canvas(
            win,
            width=img.width,
            height=img.height,
            highlightthickness=0,
            cursor="cross",
        )
        cv.pack()
        cv.pic = ImageTk.PhotoImage(img)
        cv.create_image(0, 0, anchor="nw", image=cv.pic)
        picked = []

        def start(e):
            cv.delete("rect")
            cv.start = e.x, e.y

        def move(e):
            cv.delete("rect")
            cv.create_rectangle(
                *cv.start, e.x, e.y, outline="#00b981", width=2, tags="rect"
            )

        def finish(e):
            x, y = cv.start
            coords = [
                round(v / scale)
                for v in (min(x, e.x), min(y, e.y), abs(e.x - x), abs(e.y - y))
            ]
            if len(picked)<3:
                picked.append(coords)
                prompt.set(["② 框选整个消息区，含左侧头像列，不含标题和输入框","③ 紧贴框选目标成员完整头像","④ 框选头像右方的昵称，不含正文"][len(picked)-1])
                return
            try:
                rule=visual.calibrate(f,*picked,coords)
                d.save(rule)
            except (ValueError, OSError) as err:
                picked.clear()
                prompt.set(
                    ("保存失败" if isinstance(err, OSError) else str(err))
                    + "，请从群名重新框选"
                )
                return
            self.rule = rule
            self.pause()
            self.preview()
            self.status.set("校准完成 · 点击启用")

        cv.bind("<Button-1>", start)
        cv.bind("<B1-Motion>", move)
        cv.bind("<ButtonRelease-1>", finish)

    def tick(self):
        try:
            if self.wakeup and win32event.WaitForSingleObject(self.wakeup, 0) == 0:
                if not self.editor:
                    self.enable()
            if all(u.GetAsyncKeyState(k) & 0x8000 for k in (17, 18, 123)):
                return self.quit()
            if not self.commands.empty():
                name = self.commands.get()
                if name == "quit":
                    return self.quit()
                getattr(self, name)()
            self.update()
            caption = "ChatMask · " + self.status.get()
            if self.root.title() != caption:
                self.root.title(caption)
            if self.enabled:
                title="ChatMask · "+self.status.get()
                if self.tray.title != title:
                    self.tray.title = title
        except Exception:
            self.clear()
            self.status.set("正在等待微信恢复")
        self.root.after(4 if self.enabled and self.busy else 12, self.tick)

    def update(self):
        now = time.monotonic()
        if now >= self.scan and not self.editor:
            self.refresh()
        visible = self.h and g.IsWindowVisible(self.h) and not g.IsIconic(self.h)
        if not self.results.empty():
            rev, start, data, msg = self.results.get()
            self.busy = False
            if rev == self.rev:
                if self.cal:
                    self.cal = False
                    if data:
                        self.edit(data)
                    else:
                        self.status.set(msg)
                elif self.enabled:
                    self.clear_if_needed(data, visible, start, now, msg)
        if self.active and (
            not visible
            or now - self.last > 0.28
            or not self.mask.safe(self.h, *self.active)
        ):
            self.clear()
        if self.enabled and not visible:
            self.status.set(
                "已启用 · 等待微信还原" if self.h else "已启用 · 等待微信窗口"
            )
        if not self.busy and (
            self.cal or (self.enabled and visible and now >= self.next)
        ):
            self.tasks.put(
                (
                    self.rev,
                    self.h,
                    None if self.cal else self.rule,
                )
            )
            self.busy = True
            self.next = now + (0.016 if self.active else 0.04)

    def clear_if_needed(self, data, visible, start, now, msg):
        if not data or not visible or now - start > 0.25:
            self.clear()
            self.status.set(msg or "等待界面稳定")
            return
        box, view, boxes, color = data
        if not boxes:
            self.mask.clear()
            self.active = None
            self.status.set("目标群 · 未见匹配的完整头像和昵称")
            return
        bounds = (view[0], view[1] + boxes[0][1], view[2], view[1] + boxes[-1][3])
        if not self.mask.safe(self.h, box, bounds):
            self.clear()
            self.status.set("窗口被遮挡或移动")
            return
        self.active = (box, bounds)
        self.last = start
        self.mask.draw(view, boxes, color, self.h)
        prefix = "后台" if g.GetForegroundWindow() != self.h else ""
        self.status.set(f"{prefix}已遮挡 {len(boxes)} 条")
if __name__=="__main__" and "--self-test" in sys.argv:
    import tempfile
    from pathlib import Path
    import numpy as np
    p=Panel()
    p.root.withdraw()
    def test():
        ok=False
        try:
            a=w.IUIA().iuia
            assert a.ElementFromHandle(g.GetDesktopWindow())
            assert p.tray.visible
            with tempfile.TemporaryDirectory(dir=d.FILE.parent) as tmp:
                d.FILE=Path(tmp)/"sample.npz"
                d.save(dict(group="demo",dpi=96))
                assert d.load()["group"]=="demo"
            img=np.zeros((120,240,3),np.uint8)
            img[10:46,20:56]=np.random.default_rng(3).integers(0,255,(36,36,3))
            img[13:25,70:120]=img[10:22,10:60]
            f=w.Frame((0,0,240,120),(0,0,240,120),"demo",96,[(0,0,240,120)],img,((1,),))
            rule=d.calibrate(f,(20,10,36,36),(70,13,50,12))
            assert d.detect(f,rule)==f.rows
            p.mask.draw((-30000,-30000,-29760,-29880),f.rows,0xfafafa)
            ok=True
        finally:
            p.quit()
            sys.exit(0 if ok else 3)
    p.root.after(900,test)
    p.root.mainloop()
    sys.exit(3)
if __name__ == "__main__":
    wakeup = win32event.CreateEvent(None, False, False, r"Local\ChatMaskVisualEnable")
    if win32api.GetLastError() == 183:
        win32event.SetEvent(wakeup)
    else:
        panel = Panel()
        panel.wakeup = wakeup
        if "--enable" in sys.argv or panel.rule is not None:
            panel.root.withdraw()
            panel.enable()
            panel.root.after(600, lambda: panel.hide() if panel.enabled else None)
        panel.root.mainloop()