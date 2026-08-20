# -*- coding: utf-8 -*-
"""入口: python main.py [选项]"""
import argparse
import os
import sys


def banner():
    print("=" * 60)
    print("  WT 小地图实时监控测距工具 v3.0")
    print("  用法: 点[框选监控区域] -> 框选小地图 -> 实时画面中画线测距")
    print("  所有操作通过窗口按钮完成, 无快捷键")
    print("=" * 60)


def main():
    ap = argparse.ArgumentParser(description="WT 小地图实时监控测距工具")
    ap.add_argument("--config", default="config.json", help="配置文件路径")
    ap.add_argument("--selftest", action="store_true", help="运行自检")
    args = ap.parse_args()

    if args.selftest:
        import selftest
        sys.exit(selftest.run())

    import config as config_mod
    cfg = config_mod.load_config(args.config)
    if not os.path.exists(args.config):
        config_mod.save_config(cfg, args.config)
        print(f"[提示] 已生成默认配置: {args.config}")

    banner()
    import app
    app.App(cfg).run()


if __name__ == "__main__":
    main()
