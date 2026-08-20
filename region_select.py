# -*- coding: utf-8 -*-
"""全屏框选: 点击截图后, 鼠标变十字准星, 拖拽框选区域, 松开截图。

注意: 不用 -transparentcolor(其透明像素在 Windows 上会点击穿透, 导致只有
文字区域能选点); 改用整体半透明遮罩(-alpha), 整个屏幕区域都能接收鼠标,
并在按下左键后用 SetCapture 强制捕获鼠标, 框选期间无视游戏对鼠标的占用。
"""
import ctypes
import tkinter as tk

import mss

user32 = ctypes.windll.user32


class RegionPicker:
    """全屏半透明框选覆盖层。

    使用: pick(callback), 框选完成后回调 rect=(left,top,right,bottom) 屏幕坐标;
    取消(Esc 或框太小)时回调 None。
    """

    def __init__(self, master, cfg):
        self.cfg = cfg
        self.root = tk.Toplevel(master)
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        # 整体半透明遮罩: 所有像素都能接收鼠标
        alpha = float(cfg["overlay"].get("pick_alpha", 0.25))
        try:
            self.root.attributes("-alpha", alpha)
        except tk.TclError:
            pass
        self.root.configure(bg="#000000")
        self.canvas = tk.Canvas(self.root, bg="#000000", highlightthickness=0,
                                cursor="crosshair")
        self.canvas.pack(fill="both", expand=True)

        self._ox = self._oy = 0
        self._start = None
        self._rect_item = None
        self._size_item = None
        self._tip_item = None
        self._callback = None

        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.root.bind("<Escape>", lambda e: self._cancel())

    def pick(self, callback):
        """进入框选模式, 覆盖整个虚拟屏幕。"""
        mon = mss.MSS().monitors[0]
        self._ox, self._oy = mon["left"], mon["top"]
        w, h = mon["width"], mon["height"]
        self.root.geometry(f"{w}x{h}+{self._ox}+{self._oy}")
        self.canvas.config(width=w, height=h)
        self._callback = callback
        tip = "按住左键拖拽框选小地图区域, 松开截图, Esc 取消"
        self._tip_item = self.canvas.create_text(
            w // 2, 34, anchor="n", text=tip, fill="#FFFF00",
            font=(self.cfg["overlay"]["font"], 15))
        self.root.after(60, self.root.focus_force)

    # ------------------------------------------------------------ 鼠标捕获
    def _capture_mouse(self):
        """SetCapture: 框选期间所有鼠标消息强制发到覆盖层(无视游戏占用)。"""
        try:
            hwnd = self.root.winfo_id()
            user32.SetCapture(hwnd)
        except Exception:
            pass

    def _release_mouse(self):
        try:
            user32.ReleaseCapture()
        except Exception:
            pass

    # ------------------------------------------------------------ 鼠标
    def _on_press(self, e):
        self._start = (e.x, e.y)
        self._capture_mouse()
        self._update(e.x, e.y)

    def _on_drag(self, e):
        if self._start is not None:
            self._update(e.x, e.y)

    def _update(self, cx, cy):
        x1, y1 = self._start
        x0, y0 = min(x1, cx), min(y1, cy)
        x2, y2 = max(x1, cx), max(y1, cy)
        if self._rect_item is not None:
            self.canvas.delete(self._rect_item)
        if self._size_item is not None:
            self.canvas.delete(self._size_item)
        self._rect_item = self.canvas.create_rectangle(
            x0, y0, x2, y2, outline="#FF4444", width=2,
            fill="#404040")  # 框内比遮罩稍亮, 便于看清范围
        self._size_item = self.canvas.create_text(
            (x0 + x2) / 2, max(8, y0 - 10),
            text=f"{x2 - x0} x {y2 - y0}", fill="#FF4444",
            font=(self.cfg["overlay"]["font"], 12))

    def _on_release(self, e):
        self._release_mouse()
        if self._start is None:
            return
        x1, y1 = self._start
        x2, y2 = e.x, e.y
        self._start = None
        x0, y0 = min(x1, x2), min(y1, y2)
        xa, ya = max(x1, x2), max(y1, y2)
        if (xa - x0) < 20 or (ya - y0) < 20:
            self._cancel()  # 误点击
            return
        rect = (self._ox + x0, self._oy + y0, self._ox + xa, self._oy + ya)
        self._finish(rect)

    # ------------------------------------------------------------ 结束
    def _finish(self, rect):
        self._release_mouse()
        self.root.destroy()
        cb = self._callback
        self._callback = None
        if cb:
            cb(rect)

    def _cancel(self):
        self._release_mouse()
        self.root.destroy()
        cb = self._callback
        self._callback = None
        if cb:
            cb(None)
