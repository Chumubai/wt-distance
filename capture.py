# -*- coding: utf-8 -*-
"""截图: 抓取屏幕指定区域(实时监控用)。"""
import numpy as np
import mss

_sct = None


def _get_sct():
    global _sct
    if _sct is None:
        _sct = mss.MSS()
    return _sct


def grab_region(bbox):
    """抓取屏幕区域 (left, top, right, bottom) -> BGR numpy 数组。"""
    left, top, right, bottom = (int(v) for v in bbox)
    if right <= left or bottom <= top:
        return None
    shot = _get_sct().grab({"left": left, "top": top,
                            "width": right - left, "height": bottom - top})
    img = np.array(shot, dtype=np.uint8)
    return img[:, :, :3].copy()


def clamp_bbox(bbox):
    """把矩形裁剪到虚拟屏幕范围内。"""
    m = _get_sct().monitors[0]
    l, t, r, b = bbox
    return (max(l, m["left"]), max(t, m["top"]),
            min(r, m["left"] + m["width"]), min(b, m["top"] + m["height"]))
