# -*- coding: utf-8 -*-
"""测试: 框选截图(任意位置可点 + SetCapture) + 窗口匹配。"""
import sys
import os
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from types import SimpleNamespace

import tkinter as tk
import config as config_mod
import window_utils

cfg = config_mod.load_config()

# ---- 1) RegionPicker 框选逻辑 ----
from region_select import RegionPicker
root = tk.Tk()

# 1a) 在"任意位置"(远离提示文字)框选
picker = RegionPicker(root, cfg)
res = []
picker.pick(lambda r: res.append(r))
picker._on_press(SimpleNamespace(x=120, y=300))   # 任意位置, 非文字区
picker._on_drag(SimpleNamespace(x=600, y=520))
picker._on_release(SimpleNamespace(x=600, y=520))
ok1a = res == [(120, 300, 600, 520)]
print(f"[{'PASS' if ok1a else 'FAIL'}] 任意位置框选 120,300->600,520 : {res}")

# 1b) 小于20px 取消
picker2 = RegionPicker(root, cfg)
res2 = []
picker2.pick(lambda r: res2.append(r))
picker2._on_press(SimpleNamespace(x=10, y=10))
picker2._on_release(SimpleNamespace(x=25, y=25))
ok1b = res2 == [None]
print(f"[{'PASS' if ok1b else 'FAIL'}] 小于20px取消 : {res2}")

# 1c) Esc 取消
picker3 = RegionPicker(root, cfg)
res3 = []
picker3.pick(lambda r: res3.append(r))
picker3._cancel()
ok1c = res3 == [None]
print(f"[{'PASS' if ok1c else 'FAIL'}] Esc 取消 : {res3}")

# 1d) SetCapture 框选流程不抛异常
picker4 = RegionPicker(root, cfg)
res4 = []
picker4.pick(lambda r: res4.append(r))
ok1d = True
try:
    picker4._on_press(SimpleNamespace(x=50, y=50))
    picker4._on_release(SimpleNamespace(x=300, y=200))
    ok1d = res4 == [(50, 50, 300, 200)]
except Exception as e:
    ok1d = False
    print("  SetCapture 异常:", e)
print(f"[{'PASS' if ok1d else 'FAIL'}] SetCapture 框选流程 : {res4}")

# ---- 2) find_game_window 不匹配自己 ----
hwnd = window_utils.find_game_window(cfg)
if hwnd is not None:
    ok2 = window_utils._pid_of(hwnd) != os.getpid()
    print(f"[{'PASS' if ok2 else 'FAIL'}] 游戏窗口(pid={window_utils._pid_of(hwnd)})不是自己(pid={os.getpid()})")
else:
    ok2 = True
    print("[PASS] 无游戏窗口")

print("=" * 50)
allok = all([ok1a, ok1b, ok1c, ok1d, ok2])
print("结果:", "全部通过" if allok else "有失败项")
root.destroy()
sys.exit(0 if allok else 1)
