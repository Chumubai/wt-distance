# -*- coding: utf-8 -*-
"""自检: 验证距离计算与格式化逻辑(纯函数, 不依赖 GUI)。"""
from mapview import calc_distance, fmt_dist


def check(name, ok, detail=""):
    print(f"  [{'PASS' if ok else 'FAIL'}] {name} {detail}")
    return ok


def run():
    print("=" * 60)
    print("距离计算自检")
    print("=" * 60)
    ok = True
    ok &= check("标尺 200px=500m, 两点 200px -> 500m",
                calc_distance(200, 500, 200) == 500)
    ok &= check("标尺 200px=500m, 两点 100px -> 250m",
                abs(calc_distance(100, 500, 200) - 250) < 1e-9,
                f"got {calc_distance(100, 500, 200)}")
    ok &= check("标尺 81px=100m, 两点 294px -> 363m",
                abs(calc_distance(294, 100, 81) - 362.96) < 0.1,
                f"got {calc_distance(294, 100, 81):.2f}")
    ok &= check("标尺 px 为 0 -> None",
                calc_distance(100, 500, 0) is None)
    ok &= check("格式: 500 -> '500 m'", fmt_dist(500) == "500 m")
    ok &= check("格式: 1234 -> '1.23 km'", fmt_dist(1234) == "1.23 km")
    ok &= check("格式: 999.6 -> '1000 m'", fmt_dist(999.6) == "1000 m")
    print("=" * 60)
    print("全部通过 [OK]" if ok else "有失败项")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(run())
