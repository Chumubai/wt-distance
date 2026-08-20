# -*- coding: utf-8 -*-
"""OCR: 读取标尺数字。

引擎(按 config.ocr.engine 选择):
  - digits: 纯 Python 字符模板识别(默认, 免安装), 用用户提供的标尺截图(length.png 等)
            + 系统字体渲染的 0-9 模板做匹配;
  - tesseract: 需安装 tesseract 并配置 tesseract_cmd;
  - winrt: Windows 10/11 自带 OCR, 需 pip install winrt-Windows.*。
"""
import os
import re

import cv2
import numpy as np


def parse_scale_text(text):
    """把 OCR 文本解析成米数, 如 '500 m'->500, '1 km'->1000。"""
    if not text:
        return None
    t = text.strip().lower()
    # 常见 OCR 误读
    t = t.replace("o", "0").replace("l", "1").replace("i", "1").replace("s", "5")
    nums = re.findall(r"\d+(?:\.\d+)?", t)
    if not nums:
        return None
    val = float(nums[0])
    if re.search(r"k\s*m?", t):
        val *= 1000.0
    val = int(round(val))
    if 50 <= val <= 30000:
        return val
    return None


# ------------------------------------------------------------------ digits 引擎
_CHAR_H, _CHAR_W = 24, 16


def _norm_char(ch, th=_CHAR_H, tw=_CHAR_W):
    """把字符二值图等比缩放并居中到 th x tw。"""
    ch_, cw = ch.shape
    scale = min(th / ch_, tw / cw)
    nh = max(1, int(round(ch_ * scale)))
    nw = max(1, int(round(cw * scale)))
    resized = cv2.resize(ch, (nw, nh), interpolation=cv2.INTER_AREA)
    canvas = np.zeros((th, tw), np.uint8)
    y0 = (th - nh) // 2
    x0 = (tw - nw) // 2
    canvas[y0:y0 + nh, x0:x0 + nw] = resized
    return canvas


def _iou(a, b):
    a = a > 0
    b = b > 0
    inter = int((a & b).sum())
    union = int((a | b).sum())
    return inter / max(1, union)


def _extract_chars(img_bgr):
    """从裁剪图提取字符(二值图列表)。

    处理: 灰度 -> 相对背景取暗像素 -> 去掉横线行(暗占比>60%) -> 垂直投影分割。
    """
    if img_bgr is None or img_bgr.size == 0:
        return []
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    bg = float(np.median(gray))
    dark = (gray < bg - 40).astype(np.uint8) * 255
    h, w = dark.shape
    # 去掉横线行
    keep = []
    for y in range(h):
        frac = float(dark[y].sum()) / 255.0 / w
        keep.append(frac < 0.6)
    if not any(keep):
        return []
    dark = dark[keep, :]
    # 垂直投影分割
    col_proj = dark.sum(axis=0)
    segs = []
    in_seg = False
    for x in range(w):
        if col_proj[x] > 0:
            if not in_seg:
                start = x
                in_seg = True
        else:
            if in_seg:
                segs.append((start, x))
                in_seg = False
    if in_seg:
        segs.append((start, w))
    chars = []
    for x0, x1 in segs:
        if x1 - x0 < 3:
            continue
        sub = dark[:, x0:x1]
        sub = sub[:, np.any(sub > 0, axis=0)]
        sub = sub[np.any(sub > 0, axis=1)]
        if sub.shape[0] < 6 or sub.shape[1] < 2:
            continue
        chars.append(sub)
    return chars


def _is_symbol(ch):
    """非数字符号(如标尺两端的竖条图案): 多个连通域且细长。"""
    n, labels, stats, _ = cv2.connectedComponentsWithStats(ch, 8)
    ch_, cw = ch.shape
    if n <= 2:
        return False
    comps = [stats[i] for i in range(1, n)]
    widths = [c[2] for c in comps]
    heights = [c[3] for c in comps]
    total_w = sum(widths)
    # 多个分离的窄竖条(如 || )且总宽远小于高度
    if total_w <= max(3, int(ch_ * 0.8)) and max(heights) >= int(ch_ * 0.7):
        return True
    return False


def _split_by_holes(sub):
    """按字符孔洞中心分割(如两个 0 粘连: 2 个水平排列的孔)。返回子段列表或 None。"""
    inv = 255 - sub
    n, lab, stats, cents = cv2.connectedComponentsWithStats(inv, 8)
    holes = []
    for cc in range(1, n):
        mask = lab == cc
        if not (mask[0, :].any() or mask[-1, :].any() or mask[:, 0].any() or mask[:, -1].any()):
            holes.append(cents[cc])
    if len(holes) < 2:
        return None
    hx = sorted(float(h[0]) for h in holes)
    cuts = []
    min_gap = sub.shape[1] * 0.25
    for i in range(len(hx) - 1):
        if hx[i + 1] - hx[i] > min_gap:
            cuts.append(int((hx[i] + hx[i + 1]) / 2))
    if not cuts:
        return None
    parts = []
    start = 0
    for c in cuts:
        seg = sub[:, start:c]
        seg = seg[:, np.any(seg > 0, axis=0)]
        if seg.shape[1] >= 2 and seg.shape[0] >= 5:
            parts.append(seg)
        start = c
    seg = sub[:, start:]
    seg = seg[:, np.any(seg > 0, axis=0)]
    if seg.shape[1] >= 2 and seg.shape[0] >= 5:
        parts.append(seg)
    return parts or None


def _segment_sub(sub):
    """对可能粘连的字符段做二次分割, 返回子段列表。"""
    h_, w_ = sub.shape
    if w_ <= int(h_ * 1.35):
        return [sub]
    parts = _split_by_holes(sub)
    if parts:
        return parts
    proj = sub.sum(axis=0) / 255.0
    pmax = float(proj.max()) if proj.max() > 0 else 1.0
    valleys = []
    for x in range(1, w_ - 1):
        if proj[x] <= proj[x - 1] and proj[x] <= proj[x + 1] and proj[x] < 0.4 * pmax:
            valleys.append(x)
    parts = []
    start = 0
    for v in valleys:
        if v - start >= 3:
            seg = sub[:, start:v + 1]
            seg = seg[:, np.any(seg > 0, axis=0)]
            if seg.shape[1] >= 2 and seg.shape[0] >= 5:
                parts.append(seg)
        start = v
    if w_ - start >= 2:
        seg = sub[:, start:]
        seg = seg[:, np.any(seg > 0, axis=0)]
        if seg.shape[1] >= 2 and seg.shape[0] >= 5:
            parts.append(seg)
    if not parts:  # 无谷点, 按字符宽度均分
        n = max(2, int(round(w_ / max(4, h_ * 0.7))))
        for i in range(n):
            s = int(i * w_ / n)
            e = int((i + 1) * w_ / n)
            seg = sub[:, s:e]
            seg = seg[:, np.any(seg > 0, axis=0)]
            if seg.shape[1] >= 2 and seg.shape[0] >= 5:
                parts.append(seg)
    return parts or [sub]


def _render_chars(charset="0123456789km"):
    """用 Windows 自带字体渲染字符模板。"""
    from PIL import Image, ImageDraw, ImageFont
    font_candidates = [
        r"C:\Windows\Fonts\arialbd.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\msyhbd.ttc",
        r"C:\Windows\Fonts\segoeuib.ttf",
    ]
    font = None
    for fp in font_candidates:
        if os.path.exists(fp):
            try:
                font = ImageFont.truetype(fp, 48)
                break
            except Exception:
                continue
    if font is None:
        return []
    out = []
    for c in charset:
        img = Image.new("L", (60, 64), 0)
        d = ImageDraw.Draw(img)
        d.text((4, 0), c, fill=255, font=font)
        arr = np.array(img)
        arr = (arr > 100).astype(np.uint8) * 255
        ys, xs = np.where(arr > 0)
        if len(xs) == 0:
            continue
        sub = arr[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
        out.append((c, _norm_char(sub)))
    return out


class DigitOCR:
    """纯 Python 数字识别: 字符分割 + 模板匹配(IoU)。"""

    def __init__(self):
        self.templates = []   # [(char, norm_img)]
        self._key = None

    def _resolve(self, path, here):
        for c in (path, os.path.join(here, path), os.path.join(here, "..", path)):
            if c and os.path.exists(c):
                return c
        return None

    def build_library(self, cfg):
        here = os.path.dirname(os.path.abspath(__file__))
        samples = cfg["ocr"].get("digit_samples", [])
        templates = []
        for s in samples:
            path = self._resolve(s.get("file", ""), here)
            if path is None:
                continue
            value = str(int(s.get("value", 0)))
            chars = _extract_chars(cv2.imread(path, cv2.IMREAD_UNCHANGED))
            for ch, digit in zip(chars, value):
                if digit in "0123456789" and not _is_symbol(ch):
                    templates.append((digit, _norm_char(ch)))
        templates.extend(_render_chars())
        self.templates = templates
        self._key = tuple(sorted({s.get("file") for s in samples}))
        return len(templates)

    def recognize(self, img_bgr):
        """返回识别文本(如 "500")或 None。"""
        chars = _extract_chars(img_bgr)
        if not chars or not self.templates:
            return None
        out = ""
        for ch in chars:
            if _is_symbol(ch):
                continue
            for piece in _segment_sub(ch):
                ph, pw = piece.shape
                if ph < 8 or pw < 2:
                    continue  # 噪声
                best_char = None
                best_score = 0.0
                nc = _norm_char(piece)
                for tchar, tpl in self.templates:
                    sc = _iou(nc, tpl)
                    if sc > best_score:
                        best_score = sc
                        best_char = tchar
                if best_char is None:
                    continue
                # 高置信直接接受; 中等置信要求宽高比正常(排除细长符号残片)
                accept = best_score >= 0.85
                if not accept and best_score >= max(_IOU_THRESHOLD, 0.70):
                    accept = (pw / ph) >= 0.5
                if not accept:
                    continue
                out += best_char
                if len(out) >= 6:
                    break
        return out or None


_IOU_THRESHOLD = 0.50
_digit_ocr = DigitOCR()


def _scan_digits(img_bgr, cfg):
    global _digit_ocr
    try:
        key = tuple(sorted({s.get("file", "") for s in cfg["ocr"].get("digit_samples", [])}))
    except Exception:
        key = None
    if _digit_ocr._key != key or not _digit_ocr.templates:
        _digit_ocr.build_library(cfg)
    _IOU_THRESHOLD = float(cfg["ocr"].get("digit_iou_threshold", 0.5))
    if not _digit_ocr.templates:
        return None
    return _digit_ocr.recognize(img_bgr)


# ------------------------------------------------------------------ tesseract
def _scan_tesseract(img_bgr, cfg):
    import pytesseract
    from PIL import Image

    cmd = cfg["ocr"].get("tesseract_cmd")
    if cmd:
        pytesseract.pytesseract.tesseract_cmd = cmd
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    gray = cv2.resize(gray, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
    _, bw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    if np.mean(bw) > 127:
        bw = cv2.bitwise_not(bw)
    psms = [int(cfg["ocr"].get("psm", 7)), 7, 8, 6]
    for psm in psms:
        try:
            txt = pytesseract.image_to_string(
                Image.fromarray(bw),
                config=f"--psm {psm} -c tessedit_char_whitelist=0123456789.kKmM")
        except Exception:
            continue
        if parse_scale_text(txt) is not None:
            return txt
    return None


# ------------------------------------------------------------------ winrt (可选)
def _scan_winrt(img_bgr, cfg):
    """Windows 10/11 自带 OCR, 免安装 tesseract。需要 pip install winrt-Windows.*"""
    import asyncio

    from winrt.windows.globalization import Language
    from winrt.windows.graphics.imaging import (BitmapPixelFormat,
                                                SoftwareBitmap)
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import Buffer

    async def _go():
        engine = OcrEngine.try_create_from_language(Language("en-US"))
        if engine is None:
            engine = OcrEngine.try_create_from_user_profile_languages()
        if engine is None:
            return None
        bgra = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2BGRA)
        data = bgra.tobytes()
        buf = Buffer(len(data))
        view = memoryview(buf)
        view[:] = data
        h, w = img_bgr.shape[:2]
        sbmp = SoftwareBitmap.create_copy_from_buffer(buf, BitmapPixelFormat.BGRA8, w, h)
        res = await engine.recognize_async(sbmp)
        return res.text

    try:
        return asyncio.run(_go())
    except Exception:
        return None


def read_scale(img_bgr, cfg):
    """对裁剪区域 OCR, 返回米数或 None。"""
    engine = cfg["ocr"].get("engine", "digits")
    if engine == "auto":
        engines = ["digits", "tesseract", "winrt"]
    elif engine == "digits":
        engines = ["digits"]
    elif engine == "tesseract":
        engines = ["tesseract"]
    elif engine == "winrt":
        engines = ["winrt"]
    else:
        return None
    for eng in engines:
        try:
            if eng == "digits":
                text = _scan_digits(img_bgr, cfg)
            elif eng == "tesseract":
                text = _scan_tesseract(img_bgr, cfg)
            else:
                text = _scan_winrt(img_bgr, cfg)
        except Exception:
            text = None
        m = parse_scale_text(text)
        if m is not None:
            return m
    return None
