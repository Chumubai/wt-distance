# -*- coding: utf-8 -*-
"""窗口相关: DPI 感知、查找游戏窗口、获取窗口/客户区矩形。仅 Windows。"""
import ctypes
import os
from ctypes import wintypes

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

_WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


def enable_dpi_awareness():
    """让坐标与 mss 截屏的物理像素一致(必须在创建窗口前调用)。"""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # per-monitor
    except Exception:
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass


def _window_title(hwnd):
    n = user32.GetWindowTextLengthW(hwnd)
    if n <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def _pid_of(hwnd):
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def find_windows_by_title(keyword):
    """按窗口标题(包含匹配)查找可见窗口。"""
    found = []

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            if keyword.lower() in _window_title(hwnd).lower():
                found.append(hwnd)
        return True

    user32.EnumWindows(_WNDENUMPROC(cb), 0)
    return found


def find_windows_by_process(proc_name):
    """按进程名查找可见窗口。"""
    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.POINTER(wintypes.ULONG)),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", ctypes.c_wchar * 260),
        ]

    pids = set()
    h = kernel32.CreateToolhelp32Snapshot(0x00000002, 0)  # TH32CS_SNAPPROCESS
    if h == -1:
        return []
    try:
        e = PROCESSENTRY32W()
        e.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        ok = kernel32.Process32FirstW(h, ctypes.byref(e))
        while ok:
            if e.szExeFile.lower() == proc_name.lower():
                pids.add(e.th32ProcessID)
            ok = kernel32.Process32NextW(h, ctypes.byref(e))
    finally:
        kernel32.CloseHandle(h)

    found = []

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd) and _pid_of(hwnd) in pids:
            found.append(hwnd)
        return True

    user32.EnumWindows(_WNDENUMPROC(cb), 0)
    return found


def find_game_window(cfg):
    """返回游戏窗口句柄, 找不到返回 None。

    会排除本进程自己的窗口(避免工具窗口标题含关键字时匹配到自己)。
    """
    my_pid = os.getpid()
    hwnds = [h for h in find_windows_by_title(cfg["window"]["title_keyword"])
             if _pid_of(h) != my_pid]
    if not hwnds:
        proc = cfg["window"].get("process_name", "aces.exe")
        hwnds = [h for h in find_windows_by_process(proc) if _pid_of(h) != my_pid]
    return hwnds[0] if hwnds else None


def get_client_rect(hwnd):
    """客户区(不含标题栏)在屏幕上的矩形 (left, top, right, bottom)。"""
    r = RECT()
    user32.GetClientRect(hwnd, ctypes.byref(r))
    pt = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    return (pt.x, pt.y, pt.x + (r.right - r.left), pt.y + (r.bottom - r.top))


def get_window_rect(hwnd):
    """窗口矩形(含标题栏) (left, top, right, bottom)。"""
    r = RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return (r.left, r.top, r.right, r.bottom)
