# -*- coding: utf-8 -*-
"""手动画线测距覆盖层(透明, 贴游戏窗口)。

交互:
  - 标尺模式: 拖动画标尺线, 像素数交给控制面板, 由用户在面板输入米数后应用
  - 测量模式: 拖动两点, 松开即按标尺比例显示距离
覆盖层自身的按键(S/M/C/R/Q)在覆盖层有焦点时可用;
游戏有焦点时用全局热键(见 hotkeys.py)或控制面板按钮。
"""
import math
import tkinter as tk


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


class MarkupOverlay:
    """master: 主窗口(Tk); 传入则覆盖层为 Toplevel, 否则自建 Tk。"""

    def __init__(self, cfg, master=None):
        self.cfg = cfg
        self._own_root = master is None
        self.root = tk.Tk() if master is None else tk.Toplevel(master)
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        bg = "#000000"
        try:
            self.root.attributes("-transparentcolor", bg)
        except tk.TclError:
            pass
        self.root.configure(bg=bg)
        self.canvas = tk.Canvas(self.root, bg=bg, highlightthickness=0, cursor="crosshair")
        self.canvas.pack(fill="both", expand=True)

        self.mode = "scale"        # scale / measure
        self.scale = None          # (mpp, meters, px)
        self.scale_item = []       # 标尺线画布对象
        self.measure_items = []    # 测量线画布对象列表
        self.measure_count = 0
        self.start_pt = None
        self.temp_line = None
        self.temp_label = None
        self.status_id = None
        self.help_id = None
        self._help_after = None
        self.closed = False

        # 画完标尺线后暂存, 等面板输入米数后 apply_scale 消费
        self.pending_scale = None   # (p1, p2, px)

        # 回调(由 app 注入)
        self.on_scale_drawn = None  # fn(px)
        self.on_scale_set = None    # fn(meters, px)
        self.on_measure = None      # fn(count, dist_m)
        self.on_cleared = None      # fn()
        self.on_mode_changed = None # fn(mode)

        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.root.bind("<Key>", self._on_key)
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(150, self.root.focus_force)
        self._draw_status()

    # ------------------------------------------------------------ 几何
    def set_geometry(self, rect):
        """rect: (left, top, right, bottom) 屏幕坐标, 覆盖层对齐该区域。"""
        w = max(10, rect[2] - rect[0])
        h = max(10, rect[3] - rect[1])
        self.root.geometry(f"{w}x{h}+{rect[0]}+{rect[1]}")
        self.canvas.config(width=w, height=h)

    def set_status_text(self, text):
        if self.status_id:
            self.canvas.delete(self.status_id)
        self.status_id = self.canvas.create_text(
            8, 8, anchor="nw", text=text, fill=self.cfg["overlay"]["text_color"],
            font=(self.cfg["overlay"]["font"], self.cfg["overlay"]["status_font_size"]))

    # ------------------------------------------------------------ 公共接口
    def set_mode(self, mode):
        if mode in ("scale", "measure"):
            self.mode = mode
            self._draw_status()
            if self.on_mode_changed:
                self.on_mode_changed(mode)

    def get_state(self):
        """返回 (mode, scale, measure_count) 供面板显示。"""
        return (self.mode, self.scale, self.measure_count)

    def apply_scale(self, px, meters):
        """应用标尺: px(像素) x meters(米)。若有暂存画线则画出标尺线。"""
        if px is None or meters is None or px <= 0 or meters <= 0:
            return False
        self.scale = (meters / px, float(meters), float(px))
        for it in self.scale_item:
            self.canvas.delete(it)
        self.scale_item = []
        if self.pending_scale is not None:
            p1, p2, _ = self.pending_scale
            col = self.cfg["overlay"]["scale_color"]
            w = self.cfg["overlay"]["line_width"]
            self.scale_item = [
                self.canvas.create_line(p1[0], p1[1], p2[0], p2[1], fill=col, width=w),
                self._circle(p1, col),
                self._circle(p2, col),
                self._label((p1[0] + p2[0]) / 2, min(p1[1], p2[1]) - 12,
                            f"标尺 {meters:.0f}m / {px:.0f}px", col),
            ]
        self.pending_scale = None
        self._draw_status()
        if self.on_scale_set:
            self.on_scale_set(meters, px)
        return True

    def reset_scale(self):
        self.scale = None
        self.pending_scale = None
        for it in self.scale_item:
            self.canvas.delete(it)
        self.scale_item = []
        self._draw_status()
        self._flash("标尺已清除, 按 S 或点面板重新设置")

    def clear_all(self):
        self.canvas.delete("all")
        self.scale_item = []
        self.measure_items = []
        self.measure_count = 0
        self.pending_scale = None
        self.status_id = self.help_id = None
        self._draw_status()
        if self.on_cleared:
            self.on_cleared()

    # ------------------------------------------------------------ 键盘(覆盖层有焦点时)
    def _on_key(self, e):
        k = e.keysym.lower()
        if k in ("s", "1"):
            self.set_mode("scale")
            self._flash("标尺模式: 拖动画标尺线, 然后到控制面板输入米数")
        elif k in ("m", "2"):
            self.set_mode("measure")
            self._flash("测量模式: 拖动两点, 松开显示距离")
        elif k == "c":
            self.clear_all()
        elif k == "r":
            self.reset_scale()
        elif k in ("escape", "q"):
            self.close()
        elif k in ("h", "slash"):
            self._flash("S=标尺  M=测量  C=清空  R=重设标尺  Q=退出")

    # ------------------------------------------------------------ 鼠标
    def _on_press(self, e):
        self.start_pt = (e.x, e.y)
        self.root.focus_force()

    def _on_drag(self, e):
        if self.start_pt is None:
            return
        if self.temp_line is not None:
            self.canvas.delete(self.temp_line)
        if self.temp_label is not None:
            self.canvas.delete(self.temp_label)
        x1, y1 = self.start_pt
        px = math.hypot(e.x - x1, e.y - y1)
        color = self._mode_color()
        width = self.cfg["overlay"]["line_width"]
        self.temp_line = self.canvas.create_line(x1, y1, e.x, e.y, fill=color, width=width)
        self.temp_label = self.canvas.create_text(
            (x1 + e.x) / 2, (y1 + e.y) / 2 - 12,
            text=f"{px:.0f}px", fill=self.cfg["overlay"]["text_color"],
            font=(self.cfg["overlay"]["font"], self.cfg["overlay"]["status_font_size"]))

    def _on_release(self, e):
        if self.start_pt is None:
            return
        p1 = self.start_pt
        p2 = (e.x, e.y)
        self.start_pt = None
        for it in (self.temp_line, self.temp_label):
            if it is not None:
                self.canvas.delete(it)
        self.temp_line = self.temp_label = None
        px = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
        if px < 5:
            self._flash("线太短, 请重新画")
            return
        if self.mode == "scale":
            self.pending_scale = (p1, p2, px)
            self._flash(f"标尺线 {px:.0f}px, 请到控制面板输入米数并点[应用标尺]")
            if self.on_scale_drawn:
                self.on_scale_drawn(px)
        else:
            self._add_measure(p1, p2, px)

    # ------------------------------------------------------------ 测量
    def _add_measure(self, p1, p2, px):
        if self.scale is None:
            self._flash("请先设置标尺(画线或手动输入)")
            self.set_mode("scale")
            return
        dist = calc_distance(px, self.scale[1], self.scale[2])
        col = self.cfg["overlay"]["measure_color"]
        w = self.cfg["overlay"]["line_width"]
        self.measure_count += 1
        label = f"#{self.measure_count} {fmt_dist(dist)}" if dist is not None else f"#{self.measure_count} ?"
        items = [
            self.canvas.create_line(p1[0], p1[1], p2[0], p2[1], fill=col, width=w),
            self._circle(p1, col),
            self._circle(p2, col),
            self._label((p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2 - 14, label, col),
        ]
        self.measure_items.append(items)
        self._flash(f"#{self.measure_count} 距离: {fmt_dist(dist)}")
        if self.on_measure:
            self.on_measure(self.measure_count, dist)

    # ------------------------------------------------------------ 工具
    def _mode_color(self):
        c = self.cfg["overlay"]
        return c["scale_color"] if self.mode == "scale" else c["measure_color"]

    def _circle(self, pt, color, r=5):
        return self.canvas.create_oval(pt[0] - r, pt[1] - r, pt[0] + r, pt[1] + r,
                                       outline=color, width=2)

    def _label(self, x, y, text, color):
        return self.canvas.create_text(x, y, text=text, fill=color,
                                       font=(self.cfg["overlay"]["font"],
                                             self.cfg["overlay"]["font_size"]))

    def _draw_status(self):
        if self.status_id:
            self.canvas.delete(self.status_id)
        mode_txt = "标尺模式 [S]" if self.mode == "scale" else "测量模式 [M]"
        scale_txt = ""
        if self.scale:
            scale_txt = f"  比例 {self.scale[0]:.2f}m/px ({self.scale[1]:.0f}m/{self.scale[2]:.0f}px)"
        self.status_id = self.canvas.create_text(
            8, 8, anchor="nw",
            text=f"{mode_txt}{scale_txt}",
            fill=self.cfg["overlay"]["text_color"],
            font=(self.cfg["overlay"]["font"], self.cfg["overlay"]["status_font_size"]))

    def _flash(self, text, ms=4000):
        if self._help_after:
            self.root.after_cancel(self._help_after)
        if self.help_id:
            self.canvas.delete(self.help_id)
        self.help_id = self.canvas.create_text(
            8, 30, anchor="nw", text=text, fill=self.cfg["overlay"]["help_color"],
            font=(self.cfg["overlay"]["font"], self.cfg["overlay"]["status_font_size"]))
        self._help_after = self.root.after(ms, self._clear_help)

    def _clear_help(self):
        if self.help_id:
            self.canvas.delete(self.help_id)
            self.help_id = None

    def close(self):
        if not self.closed:
            self.closed = True
            try:
                self.root.destroy()
            except tk.TclError:
                pass
