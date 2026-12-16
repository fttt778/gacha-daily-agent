"""Windows 低层输入/窗口原语（ctypes，纯标准库）。

游戏由 WeGame/启动器以管理员权限运行，普通权限进程发出的输入会被 UIPI 丢弃，
因此这些函数必须在高完整性级别进程里调用（见 scripts/desk_daemon.py）。
"""

from __future__ import annotations

import ctypes
import time
from ctypes import wintypes

user32 = ctypes.windll.user32

MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004

VK = {
    "ENTER": 0x0D, "ESC": 0x1B, "SPACE": 0x20, "TAB": 0x09, "BACKSPACE": 0x08,
    "LEFT": 0x25, "UP": 0x26, "RIGHT": 0x27, "DOWN": 0x28,
    "F1": 0x70, "F2": 0x71, "F3": 0x72, "F4": 0x73, "F5": 0x74, "F6": 0x75,
    "F7": 0x76, "F8": 0x77, "F9": 0x78, "F10": 0x79, "F11": 0x7A, "F12": 0x7B,
    "ALT": 0x12, "CTRL": 0x11, "SHIFT": 0x10, "WIN": 0x5B,
    "HOME": 0x24, "END": 0x23, "PAGEUP": 0x21, "PAGEDOWN": 0x22,
    "INSERT": 0x2D, "DELETE": 0x2E, "CAPSLOCK": 0x14,
    "COMMA": 0xBC, "PERIOD": 0xBE, "SLASH": 0xBF, "SEMICOLON": 0xBA, "QUOTE": 0xDE,
}


def _vk(name: str) -> int:
    n = name.strip().upper()
    if n in VK:
        return VK[n]
    if len(n) == 1:
        return ord(n)
    raise ValueError(f"unknown key: {name}")


def _mouse(down: int, up: int, hold: float = 0.05) -> None:
    user32.mouse_event(down, 0, 0, 0, 0)
    time.sleep(hold)
    user32.mouse_event(up, 0, 0, 0, 0)


def move(x: int, y: int, settle: float = 0.05) -> None:
    user32.SetCursorPos(int(x), int(y))
    time.sleep(settle)


def move_rel(dx: int, dy: int, steps: int = 1, step_delay: float = 0.01) -> None:
    """相对移动鼠标（产生 mouse_event 移动事件，游戏读取视角旋转用这个）。"""
    steps = max(1, int(steps))
    for _ in range(steps):
        user32.mouse_event(0x0001, int(dx), int(dy), 0, 0)  # MOUSEEVENTF_MOVE
        if step_delay:
            time.sleep(step_delay)


_BUTTONS = {
    "left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
    "right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
    "middle": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
}


def mouse_down(button: str = "left") -> None:
    user32.mouse_event(_BUTTONS.get(button, _BUTTONS["left"])[0], 0, 0, 0, 0)


def mouse_up(button: str = "left") -> None:
    user32.mouse_event(_BUTTONS.get(button, _BUTTONS["left"])[1], 0, 0, 0, 0)


def key_down(keys: str) -> None:
    for p in keys.split("+"):
        user32.keybd_event(_vk(p), 0, 0, 0)


def key_up(keys: str) -> None:
    for p in reversed(keys.split("+")):
        user32.keybd_event(_vk(p), 0, KEYEVENTF_KEYUP, 0)


def click(x: int, y: int, button: str = "left", clicks: int = 1, hold: float = 0.05) -> None:
    move(x, y)
    down, up = {
        "left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
        "right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
        "middle": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
    }.get(button, (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP))
    for i in range(max(1, int(clicks))):
        _mouse(down, up, hold)
        if i + 1 < clicks:
            time.sleep(0.08)


def drag(x1: int, y1: int, x2: int, y2: int, duration: float = 0.4, button: str = "left") -> None:
    down, up = {
        "left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
        "right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
    }.get(button, (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP))
    move(x1, y1)
    user32.mouse_event(down, 0, 0, 0, 0)
    steps = max(8, int(duration * 60))
    for i in range(1, steps + 1):
        t = i / steps
        move(int(x1 + (x2 - x1) * t), int(y1 + (y2 - y1) * t), settle=0)
        time.sleep(duration / steps)
    user32.mouse_event(up, 0, 0, 0, 0)


def scroll(x: int, y: int, notches: int, settle: float = 0.05) -> None:
    """notches > 0 向上滚，< 0 向下滚。"""
    move(x, y)
    user32.mouse_event(MOUSEEVENTF_WHEEL, 0, 0, int(notches) * 120, 0)
    time.sleep(settle)


def key(combo: str, hold: float = 0.03) -> None:
    parts = combo.split("+")
    codes = [_vk(p) for p in parts]
    for c in codes:
        user32.keybd_event(c, 0, 0, 0)
        time.sleep(0.015)
    time.sleep(hold)
    for c in reversed(codes):
        user32.keybd_event(c, 0, KEYEVENTF_KEYUP, 0)
        time.sleep(0.015)


def key_hold(keys: str, duration: float) -> None:
    """按住一组键 duration 秒再松开，如 key_hold('w', 1.5)。"""
    codes = [_vk(p) for p in keys.split("+")]
    for c in codes:
        user32.keybd_event(c, 0, 0, 0)
    time.sleep(max(0.0, duration))
    for c in reversed(codes):
        user32.keybd_event(c, 0, KEYEVENTF_KEYUP, 0)


def keys(sequence: list[str], interval: float = 0.15) -> None:
    for k in sequence:
        key(k)
        time.sleep(interval)


def type_text(text: str, interval: float = 0.01) -> None:
    for ch in text:
        code = ord(ch)
        user32.keybd_event(0, code, KEYEVENTF_UNICODE, 0)
        user32.keybd_event(0, code, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0)
        time.sleep(interval)


def cursor_pos() -> tuple[int, int]:
    pt = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


def foreground_window() -> dict:
    hwnd = user32.GetForegroundWindow()
    return window_info(hwnd)


def window_info(hwnd: int) -> dict:
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return {
        "hwnd": int(hwnd),
        "title": buf.value,
        "pid": pid.value,
        "left": rect.left, "top": rect.top, "right": rect.right, "bottom": rect.bottom,
        "width": rect.right - rect.left, "height": rect.bottom - rect.top,
        "visible": bool(user32.IsWindowVisible(hwnd)),
    }


def windows(include_hidden: bool = False) -> list[dict]:
    result: list[dict] = []
    enum_proc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _lparam):
        if include_hidden or user32.IsWindowVisible(hwnd):
            info = window_info(hwnd)
            if info["width"] > 1 and info["height"] > 1:
                result.append(info)
        return True

    user32.EnumWindows(enum_proc(cb), 0)
    return result


def focus(hwnd: int) -> bool:
    SW_RESTORE = 9
    user32.ShowWindow(int(hwnd), SW_RESTORE)
    time.sleep(0.1)
    # 模拟一次 Alt 键解除前台锁定
    user32.keybd_event(0x12, 0, 0, 0)
    user32.keybd_event(0x12, 0, KEYEVENTF_KEYUP, 0)
    user32.SetForegroundWindow(int(hwnd))
    time.sleep(0.1)
    return int(user32.GetForegroundWindow()) == int(hwnd)


def minimize(hwnd: int) -> None:
    user32.ShowWindow(int(hwnd), 6)  # SW_MINIMIZE


def maximize(hwnd: int) -> None:
    user32.ShowWindow(int(hwnd), 3)  # SW_MAXIMIZE


def screenshot(path: str) -> dict:
    from PIL import ImageGrab

    img = ImageGrab.grab()
    img.save(path)
    return {"path": path, "width": img.width, "height": img.height}


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:  # noqa: BLE001
        return False
