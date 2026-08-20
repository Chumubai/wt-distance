# -*- coding: utf-8 -*-
"""自检: 用合成小地图 + 真实 map.png 验证识别管线, 不依赖游戏。"""
import copy
import math
import os

import cv2
import numpy as np

import config as config_mod
import vision
from ocr import parse_scale_text

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok)))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name} {detail}")


def make_synthetic(size=400):
    """画一张带噪声的"小地图": 黄色载具矩形 + 红色圆环感叹号目标 + 500m 标尺。"""
    rng = np.random.default_rng(7)
    base = np.array([110, 135, 120], np.uint8)  # BGR 灰绿
    noise = rng.integers(-12, 13, (size, size, 1))
    mm = np.clip(base.reshape(1, 1, 3).astype(np.int16) + np.repeat(noise, 3, axis=2),
                 0, 255).astype(np.uint8)
    # 水域
    cv2.circle(mm, (90, 300), 40, (160, 140, 90), -1)
    # 道路
    cv2.line(mm, (0, 80), (400, 120), (150, 170, 160), 2)
    cv2.line(mm, (120, 0), (260, 400), (140, 160, 150), 2)
    # 分区网格
    for i in range(1, 4):
        cv2.line(mm, (i * size // 4, 0), (i * size // 4, size), (200, 210, 200), 1)
        cv2.line(mm, (0, i * size // 4), (size, i * size // 4), (200, 210, 200), 1)
    # 己方载具: 黄色小矩形
    cv2.rectangle(mm, (95, 145), (111, 161), (40, 220, 230), -1)
    # 目标: 红色圆环 + 白色感叹号
    cx, cy, r = 285, 235, 12
    cv2.circle(mm, (cx, cy), r, (50, 50, 220), 2)
    cv2.line(mm, (cx, cy - 9), (cx, cy + 3), (255, 255, 255), 2)
    cv2.circle(mm, (cx, cy + 7), 2, (255, 255, 255), -1)
    # 标尺: 200px 线段 + "500 m" 文字
    y = size - 18
    cv2.line(mm, (60, y), (260, y), (255, 255, 255), 3)
    cv2.line(mm, (60, y - 6), (60, y + 6), (255, 255, 255), 2)
    cv2.line(mm, (260, y - 6), (260, y + 6), (255, 255, 255), 2)
    cv2.putText(mm, "500 m", (60, y - 12), cv2.FONT_HERSHEY_SIMPLEX, 0.5,
                (255, 255, 255), 1, cv2.LINE_AA)
    return mm


def test_ocr():
    print("OCR 文本解析:")
    cases = [("500 m", 500), ("500m", 500), ("500", 500), ("1 km", 1000),
             ("1km", 1000), ("1.5km", 1500), ("2000", 2000), ("", None), ("abc", None)]
    ok = True
    for text, want in cases:
        got = parse_scale_text(text)
        if got != want:
            ok = False
            print(f"    {text!r} -> {got} (期望 {want})")
    check("parse_scale_text", ok)


def test_synthetic():
    print("合成小地图识别:")
    mm = make_synthetic()
    cfg = copy.deepcopy(config_mod.DEFAULT_CONFIG)
    cfg["scale_bar"]["manual_scale_meters"] = 500
    cfg["target"]["icon"] = "exclaim"

    player = vision.detect_player(mm, cfg)
    target = vision.detect_target(mm, cfg, exclude=player)
    bar = vision.measure_scale_bar(mm, cfg)

    check("载具(黄)识别", player is not None, f"-> {player}")
    if player:
        check("载具位置~(103,153)", abs(player[0] - 103) <= 8 and abs(player[1] - 153) <= 8,
              f"got {player}")
    check("目标(!)识别", target is not None, f"-> {target}")
    if target:
        check("目标位置~(285,235)", abs(target[0] - 285) <= 10 and abs(target[1] - 235) <= 10,
              f"got {target}")
    check("标尺线测量", bar is not None, f"-> {bar}")
    if bar:
        check("标尺线长度~200px", abs(bar[0] - 200) <= 8, f"got {bar[0]}")
        m = vision.read_scale_value(mm, cfg, bar)
        print(f"    标尺 OCR 结果: {m} (未装 OCR 时为 None 属正常)")
        if player and target:
            px = math.hypot(target[0] - player[0], target[1] - player[1])
            d = px * (cfg["scale_bar"]["manual_scale_meters"] / bar[0])
            check("距离~499m", 430 <= d <= 560, f"got {d:.0f}m (px={px:.0f})")


def make_red_desert(size=420):
    """合成红土地形(模拟 map.png 左半的橙红主色 + 噪声)。"""
    rng = np.random.default_rng(3)
    base = np.array([74, 97, 151], np.uint8)  # map.png 橙红主色 BGR
    noise = rng.integers(-15, 16, (size, size, 1))
    img = np.clip(base.reshape(1, 1, 3).astype(np.int16) + np.repeat(noise, 3, axis=2),
                  0, 255).astype(np.uint8)
    cv2.circle(img, (80, 300), 60, (60, 80, 130), -1)   # 深色地形
    cv2.line(img, (0, 200), (size, 260), (90, 110, 165), 3)  # 地形带
    return img


def _paste(base, icon_path, tx, ty):
    t = cv2.imread(icon_path, cv2.IMREAD_UNCHANGED)
    a = t[:, :, 3:4].astype(np.float32) / 255.0
    reg = base[ty:ty + t.shape[0], tx:tx + t.shape[1]].astype(np.float32)
    base[ty:ty + t.shape[0], tx:tx + t.shape[1]] = (
        reg * (1 - a) + t[:, :, :3].astype(np.float32) * a).astype(np.uint8)


def test_real_markers():
    """红土场景: 合成红土 + 实心黄矩形玩家 + target.png 目标 + 深色标尺线。"""
    print("红土场景识别(玩家矩形 + target.png + 暗色标尺):")
    target_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "target.png")
    if not os.path.exists(target_path):
        print("(缺少 target.png, 跳过)")
        return
    base = make_red_desert()
    # 玩家: 实心黄色小矩形
    cv2.rectangle(base, (100, 300), (116, 316), (40, 220, 230), -1)
    # 目标: target.png
    tx, ty = 300, 100
    _paste(base, target_path, tx, ty)
    # 深色标尺线 + 深色数字(模拟 length.png 风格)
    cv2.line(base, (60, 395), (320, 395), (45, 45, 45), 3)
    cv2.line(base, (60, 392), (60, 398), (45, 45, 45), 1)
    cv2.line(base, (320, 392), (320, 398), (45, 45, 45), 1)
    cv2.putText(base, "500", (65, 388), cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                (35, 35, 35), 2, cv2.LINE_AA)

    cfg = copy.deepcopy(config_mod.DEFAULT_CONFIG)
    player = vision.detect_player(base, cfg)
    target = vision.detect_target(base, cfg, exclude=player)
    bar = vision.measure_scale_bar(base, cfg)
    expect_p = (108, 308)
    expect_t = (tx + 19, ty + 18)
    check("玩家(实心黄矩形)识别", player is not None, f"-> {player}")
    if player:
        check(f"玩家位置~{expect_p}", abs(player[0] - expect_p[0]) <= 8
              and abs(player[1] - expect_p[1]) <= 8, f"got {player}")
    check("目标(target.png 模板匹配)识别", target is not None, f"-> {target}")
    if target:
        check(f"目标位置~{expect_t}", abs(target[0] - expect_t[0]) <= 14
              and abs(target[1] - expect_t[1]) <= 14, f"got {target}")
    check("暗色标尺线测量", bar is not None, f"-> {bar}")
    if bar:
        check("标尺线长~260px", abs(bar[0] - 260) <= 15, f"got {bar[0]}")
        check("标尺线极性=dark", bar[4] == "dark", f"got {bar[4]}")
        from ocr import read_scale
        m = read_scale(base, cfg)
        print(f"    标尺 OCR 结果: {m} (合成图用 Hershey 字体, 与真实 UI 字体有差异, 仅报告)")


def test_map_png_markers():
    """真实红土纹理 map.png: 贴玩家矩形 + target.png, 验证检测(标尺受底部地形干扰, 仅报告)。"""
    print("真实 map.png 纹理识别(玩家 + target):")
    base_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "map.png")
    target_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "target.png")
    if not os.path.exists(base_path):
        print("(未找到 map.png, 跳过)")
        return
    base = cv2.imread(base_path, cv2.IMREAD_UNCHANGED)
    if base.shape[2] == 4:
        base = cv2.cvtColor(base, cv2.COLOR_BGRA2BGR)
    cv2.rectangle(base, (150, 350), (166, 366), (40, 220, 230), -1)  # 玩家
    tx, ty = 330, 120
    if os.path.exists(target_path):
        _paste(base, target_path, tx, ty)
    cfg = copy.deepcopy(config_mod.DEFAULT_CONFIG)
    player = vision.detect_player(base, cfg)
    target = vision.detect_target(base, cfg, exclude=player)
    expect_p = (158, 358)
    check("玩家(实心黄矩形)识别", player is not None, f"-> {player}")
    if player:
        check(f"玩家位置~{expect_p}", abs(player[0] - expect_p[0]) <= 8
              and abs(player[1] - expect_p[1]) <= 8, f"got {player}")
    if os.path.exists(target_path):
        check("目标(模板匹配)识别", target is not None, f"-> {target}")
        if target:
            expect_t = (tx + 19, ty + 18)
            check(f"目标位置~{expect_t}", abs(target[0] - expect_t[0]) <= 14
                  and abs(target[1] - expect_t[1]) <= 14, f"got {target}")
    else:
        print(f"    [信息] 目标检测: {target}")


def test_length_png_ocr():
    """digits OCR 引擎: 直接识别用户提供的标尺截图。"""
    print("标尺数字识别(digits 引擎):")
    here = os.path.dirname(os.path.abspath(__file__))
    cfg = copy.deepcopy(config_mod.DEFAULT_CONFIG)
    for p, want in [("length.png", 500), ("length2.png", 100)]:
        fp = os.path.join(here, "..", p)
        if not os.path.exists(fp):
            print(f"  (缺少 {p}, 跳过)")
            continue
        img = cv2.imread(fp, cv2.IMREAD_UNCHANGED)
        if img.shape[2] == 4:
            a = img[:, :, 3:4].astype(np.float32) / 255.0
            bgr = img[:, :, :3].astype(np.float32)
            img = (bgr * a + 128 * (1 - a)).astype(np.uint8)
        from ocr import read_scale
        m = read_scale(img, cfg)
        check(f"识别 {p} -> {want}", m == want, f"got {m}")


def test_map2_scene():
    """橙色地图 map2 + user.png 玩家 + target2.png 目标 + length2 标尺。"""
    print("橙色地图场景(map2 + user.png + target2.png + length2):")
    here = os.path.dirname(os.path.abspath(__file__))
    base_path = os.path.join(here, "..", "map2.png")
    if not os.path.exists(base_path):
        print("(缺少 map2.png, 跳过)")
        return
    base = cv2.imread(base_path, cv2.IMREAD_UNCHANGED)
    if base.shape[2] == 4:
        base = cv2.cvtColor(base, cv2.COLOR_BGRA2BGR)
    # 玩家: user.png
    _paste(base, os.path.join(here, "..", "user.png"), 100, 320)
    # 目标: target2.png
    tx, ty = 320, 120
    _paste(base, os.path.join(here, "..", "target2.png"), tx, ty)
    # 标尺: length2.png 贴到右下
    _paste(base, os.path.join(here, "..", "length2.png"), 300, 440)

    cfg = copy.deepcopy(config_mod.DEFAULT_CONFIG)
    player = vision.detect_player(base, cfg)
    target = vision.detect_target(base, cfg, exclude=player)
    expect_p = (117, 332)
    expect_t = (tx + 21, ty + 22)
    check("玩家(user.png 模板)识别", player is not None, f"-> {player}")
    if player:
        check(f"玩家位置~{expect_p}", abs(player[0] - expect_p[0]) <= 10
              and abs(player[1] - expect_p[1]) <= 10, f"got {player}")
    check("目标(target2 模板+黄验证)识别", target is not None, f"-> {target}")
    if target:
        check(f"目标位置~{expect_t}", abs(target[0] - expect_t[0]) <= 14
              and abs(target[1] - expect_t[1]) <= 14, f"got {target}")
    bar = vision.measure_scale_bar(base, cfg)
    print(f"    [信息] 标尺线: {bar} (map2 底部地形复杂, 仅报告)")


def test_auto_detect():
    print("小地图自动定位:")
    size = 400
    mm = make_synthetic(size)
    sw, sh = 1100, 800
    screen = np.full((sh, sw, 3), (150, 150, 160), np.uint8)
    bx, by = 660, 380   # 外框左上(留出四周背景, 模拟真实截图)
    cv2.rectangle(screen, (bx, by), (bx + size + 20, by + size + 20), (30, 35, 50), -1)
    cv2.rectangle(screen, (bx + 8, by + 8), (bx + size + 12, by + size + 12), (230, 230, 235), 1)
    screen[by + 10:by + 10 + size, bx + 10:bx + 10 + size] = mm
    crect = (0, 0, sw, sh)
    cfg = copy.deepcopy(config_mod.DEFAULT_CONFIG)
    cfg["minimap"]["mode"] = "auto"
    origin = (int(0.45 * sw), int(0.45 * sh))
    # 与 app 一致: 只把右下角 55% 区域交给 auto_detect
    region = screen[origin[1]:, origin[0]:]
    rect = vision.auto_detect_minimap(region, crect, cfg)
    check("找到小地图矩形", rect is not None, f"-> {rect}")
    if rect:
        check("矩形位置~(660,380,1080,800)",
              abs(rect[0] - 660) <= 8 and abs(rect[1] - 380) <= 8
              and abs(rect[2] - 1080) <= 8 and abs(rect[3] - 800) <= 8, f"got {rect}")
        mm_crop = vision.crop_minimap_rect(region, rect, origin)
        shape_ok = mm_crop is not None and mm_crop.shape[0] >= 410
        check("裁剪成功", shape_ok, f"shape={None if mm_crop is None else mm_crop.shape}")
        if mm_crop is not None:
            player = vision.detect_player(mm_crop, cfg)
            # 内容原点在裁剪图里的位置: 边框10px + 地图内容坐标
            expect_x = (bx + 10 - origin[0] - (rect[0] - origin[0])) + 103
            expect_y = (by + 10 - origin[1] - (rect[1] - origin[1])) + 153
            check("裁剪后载具识别", player is not None
                  and abs(player[0] - expect_x) <= 12 and abs(player[1] - expect_y) <= 12,
                  f"got {player} expect~({expect_x},{expect_y})")


def run():
    print("=" * 60)
    print("自检开始")
    print("=" * 60)
    test_ocr()
    test_synthetic()
    test_real_markers()
    test_map2_scene()
    test_map_png_markers()
    test_length_png_ocr()
    test_auto_detect()
    failed = sum(1 for _, ok in RESULTS if not ok)
    print("=" * 60)
    print(f"结果: {len(RESULTS) - failed}/{len(RESULTS)} 通过")
    if failed:
        print(f"失败 {failed} 项")
        return 1
    print("全部通过 [OK]")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
