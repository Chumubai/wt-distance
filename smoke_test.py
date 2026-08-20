# -*- coding: utf-8 -*-
"""冒烟测试: 截图模块 + MapView 画布 + 实时刷新(在 wt_distance 目录运行)。"""
import sys
import os
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cv2

import config as config_mod
import capture

cfg = config_mod.load_config()

# ---- 1) mss 截屏 ----
shot = capture.grab_region((0, 0, 200, 150))
ok1 = shot is not None and shot.shape == (150, 200, 3)
print(f"[{'PASS' if ok1 else 'FAIL'}] grab_region 截屏 -> {None if shot is None else shot.shape}")

# ---- 2) clamp_bbox ----
cb = capture.clamp_bbox((-50, -50, 1000, 1000))
ok2 = cb[0] >= 0 and cb[1] >= 0
print(f"[{'PASS' if ok2 else 'FAIL'}] clamp_bbox -> {cb}")

# ---- 3) MapView 显示 + 画线 + 实时刷新保留画线 ----
import tkinter as tk
from mapview import MapView

root = tk.Tk()
mv = MapView(root, cfg)
mv.pack()
img = cv2.imread(os.path.join(HERE, "..", "map2.png"))
if img is None:
    print("[SKIP] map2.png 不存在, 跳过画布测试")
    ok3 = True
else:
    mv.show_map(img)
    mv.set_mode("scale")
    mv.pending_scale = ((50, 50), (250, 50), 200)
    ok3a = mv.apply_scale(200, 500)
    mv.set_mode("measure")
    mv._add_measure((100, 100), (300, 100), 200)
    n_lines_before = len(mv._measure_items)
    # 实时刷新: 换一张图, 画线应保留
    img2 = img[:, ::-1].copy()   # 水平翻转模拟画面变化
    mv.update_map(img2)
    ok3b = len(mv._measure_items) == n_lines_before and mv.map_size == (img.shape[1], img.shape[0])
    print(f"[{'PASS' if ok3a and ok3b else 'FAIL'}] MapView 显示+画线+实时刷新保留画线 -> scale={mv.scale}")

results = [ok1, ok2, ok3a and ok3b]
print("=" * 50)
print("冒烟结果:", f"{sum(results)}/{len(results)} 通过")
root.destroy()
sys.exit(0 if all(results) else 1)
