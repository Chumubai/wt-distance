# -*- coding: utf-8 -*-
"""主程序: 框选监控区域 -> 实时刷新显示 -> 窗口 UI 内画线测距。"""
import queue

import capture


class App:
    def __init__(self, cfg):
        self.cfg = cfg
        self.panel = None
        self._live_rect = None      # 当前监控的屏幕区域 (left, top, right, bottom)
        self._live_after = None     # 刷新定时器句柄

    def run(self):
        from panel import ControlPanel
        self.panel = ControlPanel(self, self.cfg)
        self.panel.root.protocol("WM_DELETE_WINDOW", self.quit)
        self.panel.root.mainloop()
        print("已退出")

    # ------------------------------------------------------------ 框选 + 实时监控
    def pick_region(self):
        """点击按钮: 全屏框选一个区域, 之后持续实时刷新该区域显示在窗口。"""
        from region_select import RegionPicker
        picker = RegionPicker(self.panel.root, self.cfg)
        picker.pick(self._on_region_picked)

    def _on_region_picked(self, rect):
        if rect is None:
            self.panel.show_msg("已取消框选")
            return
        rect = capture.clamp_bbox(rect)
        try:
            mm = capture.grab_region(rect)
        except Exception as e:
            self.panel.show_msg(f"截图失败: {e}")
            return
        if mm is None:
            self.panel.show_msg("截图失败(区域无效)")
            return
        # 首次显示(清空画线), 然后启动实时刷新
        self._live_rect = rect
        self.panel.map_view.show_map(mm)
        self.panel.on_new_map()
        self.panel.update_status()
        self.panel.show_msg(f"已开始监控 {mm.shape[1]}x{mm.shape[0]} 区域, 请画标尺线")
        self._start_live()

    def _start_live(self):
        self._stop_live()
        self._schedule_refresh()

    def _stop_live(self):
        if self._live_after is not None:
            try:
                self.panel.root.after_cancel(self._live_after)
            except Exception:
                pass
            self._live_after = None

    def _schedule_refresh(self):
        if self._live_rect is None:
            return
        try:
            mm = capture.grab_region(self._live_rect)
            if mm is not None:
                self.panel.map_view.update_map(mm)  # 只换图, 保留画线
        except Exception:
            pass
        ms = int(self.cfg["live"].get("refresh_ms", 400))
        self._live_after = self.panel.root.after(ms, self._schedule_refresh)

    # ------------------------------------------------------------ 面板操作
    def set_mode(self, mode):
        self.panel.map_view.set_mode(mode)
        self.panel.update_status()

    def apply_scale(self, px, meters):
        ok = self.panel.map_view.apply_scale(px, meters)
        self.panel.update_status()
        if ok:
            self.panel.show_msg(f"标尺已应用: {meters:.0f}m / {px:.0f}px, 切到测量模式画两点")
        return ok

    def reset_scale(self):
        self.panel.map_view.reset_scale()
        self.panel.update_status()

    def clear_all(self):
        self.panel.map_view.clear_all()
        self.panel.update_status()

    def quit(self):
        self._stop_live()
        self.panel.root.destroy()
