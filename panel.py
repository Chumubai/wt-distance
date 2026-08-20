# -*- coding: utf-8 -*-
"""控制面板 UI: 框选监控、地图画布、标尺设置、状态显示。所有操作通过按钮完成。"""
import tkinter as tk
from tkinter import ttk

from mapview import MapView, fmt_dist


class ControlPanel:
    def __init__(self, app, cfg):
        self.app = app
        self.cfg = cfg
        self.root = tk.Tk()
        self.root.title("WT 测距工具")
        self.root.protocol("WM_DELETE_WINDOW", app.quit)
        self.root.resizable(False, False)

        pad = {"padx": 8, "pady": 4}

        # ---- 顶部: 框选监控 + 模式 ----
        top = ttk.Frame(self.root)
        top.pack(fill="x", **pad)
        ttk.Button(top, text="🔲 框选监控区域", command=app.pick_region).pack(side="left")
        self.mode_var = tk.StringVar(value="scale")
        ttk.Radiobutton(top, text="标尺", value="scale", variable=self.mode_var,
                        command=lambda: app.set_mode("scale")).pack(side="left", padx=(16, 4))
        ttk.Radiobutton(top, text="测量", value="measure", variable=self.mode_var,
                        command=lambda: app.set_mode("measure")).pack(side="left", padx=4)

        # ---- 地图画布(实时画面) ----
        self.map_view = MapView(self.root, cfg,
                                on_scale_drawn=self.on_scale_drawn,
                                on_measure=self.on_measure)
        self.map_view.pack(padx=8, pady=(0, 4))

        # ---- 标尺设置 ----
        f2 = ttk.LabelFrame(self.root, text=" 标尺设置 ", padding=6)
        f2.pack(fill="x", **pad)
        row = ttk.Frame(f2)
        row.pack(fill="x")
        ttk.Label(row, text="像素:").pack(side="left")
        self.px_var = tk.StringVar()
        ttk.Entry(row, textvariable=self.px_var, width=12).pack(side="left", padx=4)
        ttk.Label(row, text="米:").pack(side="left")
        self.m_var = tk.StringVar()
        ttk.Entry(row, textvariable=self.m_var, width=12).pack(side="left", padx=4)
        ttk.Button(row, text="应用标尺", command=self._apply_scale).pack(side="left", padx=8)
        ttk.Label(f2, text="在实时画面上画出标尺线, 像素数自动填入; 输入米数后点[应用标尺]",
                  foreground="#666666").pack(anchor="w", pady=(4, 0))
        self.scale_info = ttk.Label(f2, text="比例: 未设置", foreground="#0000AA")
        self.scale_info.pack(anchor="w", pady=(4, 0))

        # ---- 状态 ----
        f3 = ttk.LabelFrame(self.root, text=" 状态 ", padding=6)
        f3.pack(fill="x", **pad)
        self.mode_info = ttk.Label(f3, text="模式: 标尺")
        self.mode_info.pack(anchor="w")
        self.live_info = ttk.Label(f3, text="监控: 未开始(点[框选监控区域])")
        self.live_info.pack(anchor="w")
        self.measure_info = ttk.Label(f3, text="测量线: 0 条")
        self.measure_info.pack(anchor="w")
        self.msg_info = ttk.Label(f3, text="", foreground="#AA0000")
        self.msg_info.pack(anchor="w")

        # ---- 操作 ----
        f4 = ttk.Frame(self.root)
        f4.pack(fill="x", **pad)
        ttk.Button(f4, text="重设标尺", command=app.reset_scale).pack(side="left", padx=4)
        ttk.Button(f4, text="清空画线", command=app.clear_all).pack(side="left", padx=4)
        ttk.Button(f4, text="退出", command=app.quit).pack(side="right", padx=4)

        self.root.after(100, self.root.focus_force)

    # ------------------------------------------------------------ 回调
    def on_scale_drawn(self, px, need_scale=False):
        if need_scale:
            self._set_msg("请先设置标尺: 画标尺线并输入米数")
            self.mode_var.set("scale")
            return
        self.px_var.set(f"{px:.0f}")
        self._set_msg(f"标尺线 {px:.0f}px 已填入, 请输入米数后点[应用标尺]")

    def on_measure(self, count, dist):
        self.update_status()
        self._set_msg(f"#{count} 距离: {fmt_dist(dist)}")

    def on_new_map(self):
        """新监控区域: 清空画线/标尺, 提示重新设置。"""
        self.map_view.clear_all()
        self.px_var.set("")
        self.m_var.set("")
        self.update_status()

    def _apply_scale(self):
        try:
            px = float(self.px_var.get().strip())
            meters = float(self.m_var.get().strip())
        except ValueError:
            self._set_msg("请输入有效的像素数和米数")
            return
        if px <= 0 or meters <= 0:
            self._set_msg("像素数和米数必须大于 0")
            return
        self.app.apply_scale(px, meters)

    def update_status(self):
        mode, scale, count = self.map_view.get_state()
        self.mode_var.set(mode)
        self.mode_info.config(text=f"模式: {'标尺' if mode == 'scale' else '测量'}")
        if scale:
            mpp, meters, px = scale
            self.scale_info.config(text=f"比例: {meters:.0f}m / {px:.0f}px = {mpp:.2f} m/px")
        else:
            self.scale_info.config(text="比例: 未设置")
        self.measure_info.config(text=f"测量线: {count} 条")
        rect = self.app._live_rect
        if rect:
            w = rect[2] - rect[0]
            h = rect[3] - rect[1]
            ms = int(self.cfg["live"].get("refresh_ms", 400))
            self.live_info.config(text=f"监控中: {w}x{h} @ {ms}ms")
        else:
            self.live_info.config(text="监控: 未开始(点[框选监控区域])")
        self.root.update_idletasks()

    def show_msg(self, text):
        self._set_msg(text)

    def _set_msg(self, text):
        self.msg_info.config(text=text)
