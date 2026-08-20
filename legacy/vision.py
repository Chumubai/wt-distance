# -*- coding: utf-8 -*-
"""视觉识别: 小地图定位、标尺测量、己方载具与目标图标识别。"""
import math
import os

import cv2
import numpy as np

from ocr import read_scale


# ---------------------------------------------------------------- 小地图定位
def fixed_rect_from_client(crect, cfg):
    """fixed 模式: 由客户端矩形 + 配置比例算出小地图屏幕矩形。"""
    w = crect[2] - crect[0]
    h = crect[3] - crect[1]
    reg = cfg["minimap"]["region"]
    x0 = crect[0] + int(reg[0] * w)
    y0 = crect[1] + int(reg[1] * h)
    x1 = crect[0] + int(reg[2] * w)
    y1 = crect[1] + int(reg[3] * h)
    return (x0, y0, x1, y1)


def crop_fixed_from_client(screen, crect, origin, cfg):
    """fixed 模式: 从已截取的右下角区域里裁出小地图 (BGR)。"""
    w = crect[2] - crect[0]
    h = crect[3] - crect[1]
    ox, oy = origin
    reg = cfg["minimap"]["region"]
    x0 = int(reg[0] * w) - (ox - crect[0])
    y0 = int(reg[1] * h) - (oy - crect[1])
    x1 = int(reg[2] * w) - (ox - crect[0])
    y1 = int(reg[3] * h) - (oy - crect[1])
    x0, y0 = max(0, x0), max(0, y0)
    if x1 <= x0 or y1 <= y0:
        return None
    return screen[y0:y1, x0:x1]


def auto_detect_minimap(screen, crect, cfg):
    """auto 模式: 在右下角区域寻找小地图的矩形边框。

    screen 是 (0.45W, 0.45H) 到右下角截取的区域; 返回屏幕坐标矩形或 None。
    强约束: 找到的矩形必须贴近区域右下角(小地图贴着窗口右下角)。
    """
    sh, sw = screen.shape[:2]
    if sw < 80 or sh < 80:
        return None
    gray = cv2.cvtColor(screen, cv2.COLOR_BGR2GRAY)
    # Sobel 梯度阈值边缘(比 Canny 对低对比度边界更稳, 拐角不易断裂)
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    mag = cv2.magnitude(gx, gy)
    edges = (mag > 35).astype(np.uint8) * 255
    edges = cv2.dilate(edges, np.ones((3, 3), np.uint8), iterations=2)
    cnts, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    candidates = []
    for c in cnts:
        peri = cv2.arcLength(c, True)
        if peri < 100:
            continue
        approx = cv2.approxPolyDP(c, 0.035 * peri, True)
        if len(approx) not in (4, 5, 6, 7, 8):
            continue
        x, y, ww, hh = cv2.boundingRect(approx)
        if ww < cfg["minimap"]["min_size"] or hh < cfg["minimap"]["min_size"]:
            continue
        if not (0.75 <= ww / hh <= 1.35):
            continue
        # 右下角约束: 右边贴右, 下边贴下
        if abs((x + ww) - (sw - 1)) > 0.06 * sw:
            continue
        if abs((y + hh) - (sh - 1)) > 0.07 * sh:
            continue
        area = cv2.contourArea(c)
        candidates.append((area, (x, y, ww, hh)))
    if not candidates:
        return None
    candidates.sort(key=lambda t: -t[0])
    x, y, ww, hh = candidates[0][1]
    return (crect[0] + int(0.45 * (crect[2] - crect[0])) + x,
            crect[1] + int(0.45 * (crect[3] - crect[1])) + y,
            crect[0] + int(0.45 * (crect[2] - crect[0])) + x + ww,
            crect[1] + int(0.45 * (crect[3] - crect[1])) + y + hh)


def crop_minimap_rect(screen, mm_rect, origin):
    """按屏幕坐标矩形从已截取区域中裁出小地图。"""
    ox, oy = origin
    x0 = max(0, mm_rect[0] - ox)
    y0 = max(0, mm_rect[1] - oy)
    x1 = min(screen.shape[1], mm_rect[2] - ox)
    y1 = min(screen.shape[0], mm_rect[3] - oy)
    if x1 <= x0 or y1 <= y0:
        return None
    return screen[y0:y1, x0:x1]


# ---------------------------------------------------------------- 标尺
def measure_scale_bar(minimap, cfg):
    """在小地图底部区域找水平标尺线(亮线或暗线都支持)。

    支持两种样式:
      - 连续线(如 length.png 的全宽横线): 找最长连续 run;
      - 虚线刻度(如 length2.png 的分段刻度): 找同一行暗/亮像素的整体跨度。
    返回 (bar_pixels, row, c0, c1, polarity) 或 None。
    """
    h, w = minimap.shape[:2]
    s = cfg["scale_bar"]
    y0 = int(h * s["strip"][0])
    y1 = max(y0 + 10, int(h * s["strip"][1]))
    strip = minimap[y0:y1]
    gray = cv2.cvtColor(strip, cv2.COLOR_BGR2GRAY)
    max_run = int(w * s["max_run_ratio"])
    min_run = s["min_run"]
    bt = s["bright_threshold"]
    dt = s["dark_threshold"]

    def scan(pred):
        """返回 (best_run, best_span), 都是 (length, row, c0, c1) 或 None。"""
        best_run = None
        best_span = None
        for row in range(strip.shape[0]):
            line = gray[row]
            cols = np.where(pred(line))[0]
            if len(cols) < 2:
                continue
            # 连续 run
            run = 0
            best_len = 0
            start = 0
            best_start = 0
            for col in cols:
                if col == 0 or (run > 0 and col == prev + 1):
                    if run == 0:
                        start = col
                    run += 1
                    if run > best_len:
                        best_len = run
                        best_start = start
                else:
                    run = 1
                    start = col
                prev = col
            # 跨度(虚线标尺)
            span = int(cols[-1] - cols[0])
            if span >= min_run:
                c0s, c1s = int(cols[0]), int(cols[-1])
                if c0s > 1 and c1s < w - 1 and span <= max_run:
                    cand = (span, row, c0s, c1s)
                    if best_span is None or span > best_span[0]:
                        best_span = cand
            if best_len >= min_run:
                c0, c1 = best_start, best_start + best_len
                if c0 > 1 and c1 < w - 1 and best_len <= max_run:
                    cand = (best_len, row, c0, c1)
                    if best_run is None or best_len > best_run[0]:
                        best_run = cand
        return best_run, best_span

    cands = []
    for mode, pred in (("bright", lambda v: v > bt),
                       ("dark", lambda v: v < dt)):
        if mode == "dark" and not s.get("detect_dark", True):
            continue
        br, bs = scan(pred)
        if br is not None:
            cands.append((mode, br, "run"))
        elif bs is not None:
            cands.append((mode, bs, "span"))

    if not cands:
        return None

    # 多行连续性验证 + 按长度排序(长度优先)
    scored = []
    for mode, (length, row, c0, c1), kind in cands:
        support = 1
        for dr in (-2, -1, 1, 2):
            r2 = row + dr
            if not (0 <= r2 < strip.shape[0]):
                continue
            line = gray[r2]
            cols = np.where(line > bt)[0] if mode == "bright" else np.where(line < dt)[0]
            if len(cols) == 0:
                continue
            if cols.max() >= c0 and cols.min() <= c1 and (cols.max() - cols.min()) >= length * 0.5:
                support += 1
        if kind == "run":
            scored.append((length, support, mode, length, row, c0, c1))
        else:
            scored.append((length, support, mode, length, row, c0, c1))
    scored.sort(key=lambda t: -t[0])
    if scored:
        _, _, mode, length, row, c0, c1 = scored[0]
        return (length, y0 + row, c0, c1, mode)
    return None


def read_scale_value(minimap, cfg, bar):
    """对标尺附近的文字区域做 OCR, 返回米数或 None。"""
    h, w = minimap.shape[:2]
    bar_px, row, c0, c1, mode = bar
    crops = []
    # 1) 数字带: 标尺线上方 32px 内(数字紧贴线)
    xa = max(0, c0 - 30)
    xb = min(w, c0 + max(80, int(bar_px * 0.6)))
    ya = max(0, row - 32)
    yb = max(ya + 10, min(h, row - 2))
    if yb - ya >= 12 and xb - xa >= 12:
        crops.append(minimap[ya:yb, xa:xb])
    # 2) 线左端整行区域(含线, 兜底)
    xa2 = max(0, c0 - 200)
    xb2 = min(w, c1 + 60)
    ya2 = max(0, row - 40)
    yb2 = min(h, row + 40)
    crops.append(minimap[ya2:yb2, xa2:xb2])
    # 3) 标尺线右侧
    xa3 = max(0, c1 - 60)
    xb3 = min(w, c1 + 200)
    crops.append(minimap[ya:yb, xa3:xb3])
    for crop in crops:
        if crop.shape[0] < 10 or crop.shape[1] < 10:
            continue
        m = read_scale(crop, cfg)
        if m is not None:
            return m
    return None


# ---------------------------------------------------------------- 己方载具
def _detect_player_by_template(minimap, cfg):
    """模板匹配(user.png)找玩家, 中心区域橙黄色验证; 返回 (x,y) 或 None。"""
    path = cfg["player"].get("template_path", "")
    if not path:
        return None
    tpl = _load_one_template(path)
    if tpl is None:
        return None
    img_gray = cv2.cvtColor(minimap, cv2.COLOR_BGR2GRAY)
    scales = cfg["player"].get("template_scales", [0.8, 1.0, 1.25])
    thresh = cfg["player"].get("template_threshold", 0.72)
    m = _match_template(img_gray, tpl, scales)
    if m is None or m[0] < thresh:
        return None
    score, (mx, my), s = m
    cx = mx + int(tpl.shape[1] * s / 2)
    cy = my + int(tpl.shape[0] * s / 2)
    # 中心区域橙黄色占比验证(玩家图标是橙/黄, 排除地形误报)
    rad = max(6, int(max(tpl.shape) * s * 0.7))
    ratio = _region_ratio(minimap, cx, cy, rad, [12, 70, 60], [45, 255, 255])
    if ratio < 0.35:
        return None
    return (cx, cy)


def detect_player(minimap, cfg):
    """检测己方载具, 返回中心 (x, y) 或 None。

    优先模板匹配(user.png); 失败时用黄色掩膜找最大实心块(fill 过滤)。
    """
    pos = _detect_player_by_template(minimap, cfg)
    if pos is not None:
        return pos
    h, w = minimap.shape[:2]
    hsv = cv2.cvtColor(minimap, cv2.COLOR_BGR2HSV)
    lo = np.array(cfg["player"]["hsv_low"], dtype=np.uint8)
    hi = np.array(cfg["player"]["hsv_high"], dtype=np.uint8)
    mask = cv2.inRange(hsv, lo, hi)
    area_limit = h * w * cfg["player"]["max_area_ratio"]
    min_fill = cfg["player"].get("min_fill", 0.0)
    n, labels, stats, cents = cv2.connectedComponentsWithStats(mask, 8)
    best = None
    for i in range(1, n):
        x, y, ww, hh, area = stats[i]
        if area < cfg["player"]["min_area"] or area > area_limit:
            continue
        fill = area / max(1, ww * hh)
        if fill < min_fill:
            continue  # 镂空图案(目标图标)不是玩家
        if best is None or area > best[0]:
            best = (int(area), (int(cents[i][0]), int(cents[i][1])))
    return best[1] if best else None


# ---------------------------------------------------------------- 目标图标
_template_cache = {}   # realpath -> gray


def _resolve_path(path):
    here = os.path.dirname(os.path.abspath(__file__))
    for c in (path, os.path.join(here, path), os.path.join(here, "..", path)):
        if c and os.path.exists(c):
            return os.path.abspath(c)
    return None


def _load_one_template(path):
    """加载单个模板(灰度), 缓存; 失败返回 None。"""
    real = _resolve_path(path)
    if real is None:
        return None
    if real in _template_cache:
        return _template_cache[real]
    tpl = cv2.imread(real, cv2.IMREAD_UNCHANGED)
    if tpl is None:
        return None
    if tpl.shape[2] == 4:
        tpl = cv2.cvtColor(tpl, cv2.COLOR_BGRA2BGR)
    g = cv2.cvtColor(tpl, cv2.COLOR_BGR2GRAY)
    _template_cache[real] = g
    return g


def _load_templates(paths):
    """加载多个模板, 返回 [(realpath, gray)]。"""
    out = []
    for p in paths or []:
        g = _load_one_template(p)
        if g is not None:
            out.append((_resolve_path(p), g))
    return out


def _match_template(img_gray, tpl_gray, scales):
    """多尺度模板匹配, 返回 (score, (x, y), scale) 或 None。"""
    best = None
    for s in scales:
        if s != 1.0:
            t = cv2.resize(tpl_gray, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
        else:
            t = tpl_gray
        if t.shape[0] >= img_gray.shape[0] or t.shape[1] >= img_gray.shape[1]:
            continue
        res = cv2.matchTemplate(img_gray, t, cv2.TM_CCOEFF_NORMED)
        _, maxv, _, maxl = cv2.minMaxLoc(res)
        if best is None or maxv > best[0]:
            best = (maxv, maxl, s)
    return best


def _region_ratio(minimap, cx, cy, r, lo, hi):
    """中心 (cx,cy) 半径 r 区域内满足 HSV 范围 [lo,hi] 的像素占比。"""
    h, w = minimap.shape[:2]
    x0, y0 = max(0, cx - r), max(0, cy - r)
    x1, y1 = min(w, cx + r + 1), min(h, cy + r + 1)
    if x1 - x0 < 4 or y1 - y0 < 4:
        return 0.0
    hsv = cv2.cvtColor(minimap[y0:y1, x0:x1], cv2.COLOR_BGR2HSV)
    m = cv2.inRange(hsv, np.array(lo, np.uint8), np.array(hi, np.uint8)) > 0
    return float(m.sum()) / max(1, (x1 - x0) * (y1 - y0))


def _detect_ring_by_template(minimap, cfg, exclude):
    """模板匹配找目标图标(多候选), 黄色图案验证; 返回 (score, center) 或 None。"""
    r = cfg["target"].get("ring", {})
    tpls = _load_templates(r.get("template_paths", []))
    if not tpls:
        return None
    img_gray = cv2.cvtColor(minimap, cv2.COLOR_BGR2GRAY)
    scales = r.get("template_scales", [0.8, 1.0, 1.25, 1.5])
    thresh = r.get("template_threshold", 0.78)
    best = None
    for real, tpl in tpls:
        m = _match_template(img_gray, tpl, scales)
        if m is not None and (best is None or m[0] > best[0]):
            best = (m[0], m[1], m[2], tpl)
    if best is None:
        return None
    score, (mx, my), s, tpl = best
    if score < thresh:
        return None
    cx = mx + int(tpl.shape[1] * s / 2)
    cy = my + int(tpl.shape[0] * s / 2)
    if exclude is not None:
        excl_r = r.get("exclude_player_radius", 45)
        if math.hypot(cx - exclude[0], cy - exclude[1]) < excl_r:
            return None
    # 黄色图案验证(地图上黄色很稀缺, 排除地形误报)
    if r.get("require_yellow_mark", True):
        rad = int(max(tpl.shape) * s * 0.9)
        ratio = _region_ratio(minimap, cx, cy, max(8, rad),
                              r.get("yellow_hsv_low", [25, 80, 80]),
                              r.get("yellow_hsv_high", [50, 255, 255]))
        if ratio < r.get("yellow_ratio", 0.02):
            return None
    return (float(score), (cx, cy))
def classify_icon(minimap, blob_mask, bbox):
    """把白色/亮色图标分类: exclaim / down-triangle / circle / unknown。

    blob_mask: (h,w) bool, 当前连通块; bbox: (x, y, ww, hh)。
    """
    h, w = minimap.shape[:2]
    x, y, ww, hh = bbox
    sub = blob_mask[y:y + hh, x:x + ww].astype(np.uint8)
    area = int(sub.sum())
    fill = area / max(1, ww * hh)
    aspect = hh / ww if ww else 0

    # exclaim: 细长的竖条(感叹号)
    if (ww <= max(3, 0.025 * w) and hh <= max(8, 0.10 * h)
            and hh >= max(6, 0.015 * h) and aspect >= 2.2):
        return "exclaim"

    # down-triangle: 上宽下尖(质量集中在上半部)
    if hh >= 10 and ww >= 6 and ww <= 0.06 * w:
        rows = sub.sum(axis=1)
        top = int(rows[:hh // 2].sum())
        bot = int(rows[hh // 2:].sum())
        if top + bot > 0 and top / (top + bot) >= 0.58:
            return "down-triangle"

    # circle: 近似方形、填充度适中的圆形/圆环
    if 0.65 <= aspect <= 1.6 and 0.30 <= fill <= 0.88:
        return "circle"

    return "unknown"


def detect_target(minimap, cfg, exclude=None):
    """检测目标图标, 返回中心 (x, y) 或 None。

    策略(按 config.target.icon 选择):
      - ring: 红圆目标的黄/橙内部图案做锚点(红土地图上红圆会融色, 黄图案显眼),
        排除玩家自身位置, 可选红色环绕验证;
      - exclaim / down-triangle / circle: 白色图标掩膜 + 形状分类。

    exclude: 玩家位置 (x, y), 附近的目标候选会被排除。
    """
    h, w = minimap.shape[:2]
    if h < 30 or w < 30:
        return None
    zone_y = int(h * cfg["target"]["exclude_bottom"])
    hsv = cv2.cvtColor(minimap, cv2.COLOR_BGR2HSV)
    icon = cfg["target"]["icon"]
    area_limit = h * w * cfg["target"]["max_area_ratio"]
    results = []  # (type, area, center)

    # ---- 策略1: 目标图标(模板匹配为主, 黄/橙图案兜底) ----
    if icon in ("ring", "any"):
        r = cfg["target"].get("ring", {})
        # 1a) 模板匹配
        tm = _detect_ring_by_template(minimap, cfg, exclude)
        if tm is not None:
            results.append(("ring", int(tm[0] * 1000), tm[1]))
        # 1b) 黄/橙图案兜底(模板加载失败或未匹配到时)
        if not any(t == "ring" for t, _, _ in results):
            ymask = cv2.inRange(hsv,
                                np.array(r.get("mark_hsv_low", [12, 100, 100]), np.uint8),
                                np.array(r.get("mark_hsv_high", [50, 255, 255]), np.uint8))
            ymask[h - zone_y:, :] = 0
            n, labels, stats, cents = cv2.connectedComponentsWithStats(ymask, 8)
            excl_r = r.get("exclude_player_radius", 45)
            max_fill = r.get("max_fill", 0.55)
            for i in range(1, n):
                x, y, ww, hh, area = stats[i]
                if area < cfg["target"]["min_area"] or area > area_limit:
                    continue
                if ww < 3 or hh < 3:
                    continue
                cx, cy = int(cents[i][0]), int(cents[i][1])
                if exclude is not None and math.hypot(cx - exclude[0], cy - exclude[1]) < excl_r:
                    continue  # 玩家自身
                fill = area / max(1, ww * hh)
                if fill > max_fill:
                    continue  # 实心块更像玩家, 目标图案有镂空
                if r.get("require_red_halo", False):
                    rad = max(ww, hh) / 2.0
                    ylo, yhi = max(0, cy - int(rad * 2.2)), min(h, cy + int(rad * 2.2) + 1)
                    xlo, xhi = max(0, cx - int(rad * 2.2)), min(w, cx + int(rad * 2.2) + 1)
                    yy, xx = np.ogrid[ylo:yhi, xlo:xhi]
                    dist = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
                    halo = (dist >= rad * 1.2) & (dist <= rad * 2.0)
                    sub = hsv[ylo:yhi, xlo:xhi]
                    red_lo1 = np.array([0, 80, 60], np.uint8)
                    red_hi1 = np.array([14, 255, 255], np.uint8)
                    red_lo2 = np.array([165, 80, 60], np.uint8)
                    red_hi2 = np.array([179, 255, 255], np.uint8)
                    red = cv2.bitwise_or(cv2.inRange(sub, red_lo1, red_hi1),
                                         cv2.inRange(sub, red_lo2, red_hi2)) > 0
                    ratio = float((red & halo).sum()) / max(1.0, float(halo.sum()))
                    if ratio < r.get("red_halo_ratio", 0.15):
                        continue
                results.append(("ring", int(area), (cx, cy)))

    # ---- 策略2: 白色图标(感叹号/下箭头/圆形) ----
    if icon in ("exclaim", "down-triangle", "circle", "any"):
        v = hsv[:, :, 2]
        s = hsv[:, :, 1]
        white = ((v > cfg["target"]["white_threshold"])
                 & (s < cfg["target"]["saturation_max"])).astype(np.uint8) * 255
        mask = white
        for band in cfg["target"].get("color_bands", []):
            m = cv2.inRange(hsv, np.array(band[0], dtype=np.uint8),
                            np.array(band[1], dtype=np.uint8))
            mask = cv2.bitwise_or(mask, m)
        mask[h - zone_y:, :] = 0
        n, labels, stats, cents = cv2.connectedComponentsWithStats(mask, 8)
        for i in range(1, n):
            x, y, ww, hh, area = stats[i]
            if area < cfg["target"]["min_area"] or area > area_limit:
                continue
            if ww < 3 or hh < 3:
                continue
            itype = classify_icon(minimap, labels == i, (int(x), int(y), int(ww), int(hh)))
            if itype != "unknown":
                results.append((itype, int(area), (int(cents[i][0]), int(cents[i][1]))))

    if not results:
        return None

    # 按优先级选择
    wanted = cfg["target"]["icon"]
    fallbacks = cfg["target"].get("fallback_icons", [])
    order = [wanted] + [f for f in fallbacks if f != wanted]
    if wanted != "any" and "any" not in order:
        order.append("any")
    results.sort(key=lambda t: -t[1])  # 大块优先
    for ic in order:
        for itype, area, c in results:
            if ic == "any" or itype == ic:
                return c
    return None


# ---------------------------------------------------------------- 标注/调试
def draw_annotation(minimap, cfg, player=None, target=None, bar=None,
                    scale_info="", distance=None, px_dist=None):
    """画标注, 返回 BGR 图(调试/静态模式用)。"""
    out = minimap.copy()
    if bar is not None:
        bar_px, row, c0, c1, mode = bar
        color = (255, 0, 255) if mode == "bright" else (0, 200, 255)
        cv2.line(out, (c0, row), (c1, row), color, 2)
    if player is not None:
        cv2.circle(out, player, 6, (0, 255, 0), 2)
        cv2.putText(out, "ME", (player[0] + 8, player[1] - 8),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1, cv2.LINE_AA)
    if target is not None:
        cv2.circle(out, target, 6, (255, 0, 0), 2)
        cv2.putText(out, "TGT", (target[0] + 8, target[1] - 8),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 0, 0), 1, cv2.LINE_AA)
    if player is not None and target is not None:
        cv2.line(out, player, target, (255, 255, 0), 1)
    info = f"{scale_info}"
    if distance is not None:
        info += f"  DIST={distance:.0f}m"
    if px_dist is not None:
        info += f"  PX={px_dist:.0f}"
    if info:
        cv2.putText(out, info, (8, out.shape[0] - 8),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 255, 255), 1, cv2.LINE_AA)
    return out
