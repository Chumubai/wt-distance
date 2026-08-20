# -*- coding: utf-8 -*-
"""屏幕截图 (mss)。"""
import numpy as np
import mss

_sct = None


def _get_sct():
    global _sct
    if _sct is None:
        _sct = mss.mss()
    return _sct


def grab_region(bbox):
    """抓取屏幕区域 (left, top, right, bottom) -> BGR numpy 数组。"""
    left, top, right, bottom = (int(v) for v in bbox)
    if right <= left or bottom <= top:
        return None
    shot = _get_sct().grab({"left": left, "top": top,
                            "width": right - left, "height": bottom - top})
    img = np.array(shot, dtype=np.uint8)  # BGRA
    return img[:, :, :3].copy()


def virtual_screen_bounds():
    m = _get_sct().monitors[0]
    return (m["left"], m["top"], m["left"] + m["width"], m["top"] + m["height"])


def clamp_bbox(bbox):
    """把矩形裁剪到虚拟屏幕范围内。"""
    l, t, r, b = bbox
    vl, vt, vr, vb = virtual_screen_bounds()
    return (max(l, vl), max(t, vt), min(r, vr), min(b, vb))
