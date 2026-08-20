# -*- coding: utf-8 -*-
"""地图画布: 显示截取的小地图, 在图上画标尺线和测量线。"""
import math
import tkinter as tk

from PIL import Image, ImageTk


def calc_distance(px, scale_meters, scale_px):
    """像素距离 x 标尺比例 -> 米。"""
    if scale_px is None or scale_px <= 0:
        return None
    return px * scale_meters / scale_px


def fmt_dist(dist):
    """距离格式化: >=1000m 显示 km。"""
    if dist >= 1000:
        return f"{dist / 1000:.2f} km"
    return f"{int(round(dist))} m"


class MapView(tk.Canvas):
    """显示地图截图, 支持在图上画线(标尺/测量)。"""

    def __init__(self, master, cfg, on_scale_drawn=None, on_measure=None):
        super().__init__(master, bg="#1e1e1e", highlightthickness=1,
                         highlightbackground="#555555", cursor="crosshair")
        self.cfg = cfg
        self.on_scale_drawn = on_scale_drawn   # fn(px)
        self.on_measure = on_measure           # fn(count, dist)

        self._photo = None
        self._img_item = None
        self.map_size = (0, 0)     # 原图尺寸(像素)
        self.mode = "scale"        # scale / measure
        self.scale = None          # (mpp, meters, px)
        self.pending_scale = None  # (p1, p2, px) 画完标尺线待应用

        self._start = None
        self._temp_line = None
        self._temp_label = None
        self._scale_item = []
        self._measure_items = []
        self._measure_count = 0

        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)

    # ------------------------------------------------------------ 地图显示
    def show_map(self, bgr):
        """显示新的地图截图(BGR), 清空所有画线。"""
        self._set_image(bgr)
        self._clear_markup()

    def update_map(self, bgr):
        """实时刷新地图画面: 只替换底图, 保留已有画线(坐标不变)。"""
        self._set_image(bgr)

    def _set_image(self, bgr):
        h, w = bgr.shape[:2]
        rgb = Image.fromarray(bgr[:, :, ::-1])  # BGR -> RGB
        self._photo = ImageTk.PhotoImage(rgb)
        if self._img_item is not None:
            self.itemconfig(self._img_item, image=self._photo)
        else:
            self._img_item = self.create_image(0, 0, anchor="nw", image=self._photo)
        self.map_size = (w, h)
        self.config(scrollregion=(0, 0, w, h))
        disp_w = min(w, 560)
        disp_h = min(h, 560)
        self.config(width=disp_w, height=disp_h)

    def has_map(self):
        return self._img_item is not None

    # ------------------------------------------------------------ 模式/状态
    def set_mode(self, mode):
        if mode in ("scale", "measure"):
            self.mode = mode

    def get_state(self):
        return (self.mode, self.scale, self._measure_count)

    def apply_scale(self, px, meters):
        """应用标尺, 若有暂存画线则画出标尺线。"""
        if px is None or meters is None or px <= 0 or meters <= 0:
            return False
        self.scale = (meters / px, float(meters), float(px))
        for it in self._scale_item:
            self.delete(it)
        self._scale_item = []
        if self.pending_scale is not None:
            p1, p2, _ = self.pending_scale
            col = self.cfg["overlay"]["scale_color"]
            w = self.cfg["overlay"]["line_width"]
            self._scale_item = [
                self.create_line(p1[0], p1[1], p2[0], p2[1], fill=col, width=w),
                self._circle(p1, col),
                self._circle(p2, col),
                self.create_text((p1[0] + p2[0]) / 2, min(p1[1], p2[1]) - 12,
                                 text=f"标尺 {meters:.0f}m / {px:.0f}px",
                                 fill=col, font=self._font()),
            ]
        self.pending_scale = None
        return True

    def reset_scale(self):
        self.scale = None
        self.pending_scale = None
        for it in self._scale_item:
            self.delete(it)
        self._scale_item = []

    def clear_all(self):
        self._clear_markup()

    def _clear_markup(self):
        # 保留底图, 删除所有画线/文字
        for it in self._scale_item + self._measure_items:
            self.delete(it)
        if self._temp_line is not None:
            self.delete(self._temp_line)
        if self._temp_label is not None:
            self.delete(self._temp_label)
        self._scale_item = []
        self._measure_items = []
        self._measure_count = 0
        self.pending_scale = None
        self._temp_line = self._temp_label = None

    # ------------------------------------------------------------ 鼠标画线
    def _on_press(self, e):
        self._start = (e.x, e.y)

    def _on_drag(self, e):
        if self._start is None:
            return
        if self._temp_line is not None:
            self.delete(self._temp_line)
        if self._temp_label is not None:
            self.delete(self._temp_label)
        x1, y1 = self._start
        px = math.hypot(e.x - x1, e.y - y1)
        color = self._mode_color()
        width = self.cfg["overlay"]["line_width"]
        self._temp_line = self.create_line(x1, y1, e.x, e.y, fill=color, width=width)
        self._temp_label = self.create_text(
            (x1 + e.x) / 2, (y1 + e.y) / 2 - 12,
            text=f"{px:.0f}px", fill=self.cfg["overlay"]["text_color"],
            font=self._font())

    def _on_release(self, e):
        if self._start is None:
            return
        p1 = self._start
        p2 = (e.x, e.y)
        self._start = None
        for it in (self._temp_line, self._temp_label):
            if it is not None:
                self.delete(it)
        self._temp_line = self._temp_label = None
        px = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
        if px < 5:
            return
        if self.mode == "scale":
            self.pending_scale = (p1, p2, px)
            if self.on_scale_drawn:
                self.on_scale_drawn(px)
        else:
            self._add_measure(p1, p2, px)

    def _add_measure(self, p1, p2, px):
        if self.scale is None:
            if self.on_scale_drawn:
                self.on_scale_drawn(0, need_scale=True)
            return
        dist = calc_distance(px, self.scale[1], self.scale[2])
        col = self.cfg["overlay"]["measure_color"]
        w = self.cfg["overlay"]["line_width"]
        self._measure_count += 1
        label = f"#{self._measure_count} {fmt_dist(dist)}" if dist is not None else f"#{self._measure_count} ?"
        self._measure_items.extend([
            self.create_line(p1[0], p1[1], p2[0], p2[1], fill=col, width=w),
            self._circle(p1, col),
            self._circle(p2, col),
            self.create_text((p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2 - 14,
                             text=label, fill=col, font=self._font()),
        ])
        if self.on_measure:
            self.on_measure(self._measure_count, dist)

    # ------------------------------------------------------------ 工具
    def _mode_color(self):
        c = self.cfg["overlay"]
        return c["scale_color"] if self.mode == "scale" else c["measure_color"]

    def _font(self, size=None):
        return (self.cfg["overlay"]["font"], size or self.cfg["overlay"]["font_size"])

    def _circle(self, pt, color, r=5):
        return self.create_oval(pt[0] - r, pt[1] - r, pt[0] + r, pt[1] + r,
                                outline=color, width=2)
