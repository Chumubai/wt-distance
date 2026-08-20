# -*- coding: utf-8 -*-
"""配置。"""
import copy
import json
import os

DEFAULT_CONFIG = {
    "window": {
        "title_keyword": "War Thunder",   # 备用: 按窗口标题找游戏(当前版本仅用于提示)
        "process_name": "aces.exe"
    },
    "overlay": {
        "scale_color": "#FF00FF",         # 标尺线颜色(品红)
        "measure_color": "#00FF00",       # 测量线颜色(绿)
        "text_color": "#FFFFFF",          # 文字颜色
        "help_color": "#FFFF00",          # 提示文字
        "line_width": 3,                  # 线宽(像素)
        "font": "Microsoft YaHei UI",
        "font_size": 15,                  # 距离标注字号
        "status_font_size": 13,           # 状态栏字号
        "pick_alpha": 0.25                # 框选遮罩不透明度(0-1)
    },
    "live": {
        "refresh_ms": 400                 # 实时监控刷新间隔(毫秒)
    }
}


def _deep_update(base, override):
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _deep_update(base[k], v)
        else:
            base[k] = v


def load_config(path="config.json"):
    """加载配置; 文件不存在则返回默认配置。"""
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                user_cfg = json.load(f)
            _deep_update(cfg, user_cfg)
        except Exception as e:
            print(f"[警告] 读取配置失败({e}), 使用默认配置")
    return cfg


def save_config(cfg, path="config.json"):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
