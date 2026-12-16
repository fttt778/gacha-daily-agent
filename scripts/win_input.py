"""高权限窗口输入助手（供 gacha-agent 调试用）：真实鼠标/键盘事件。

游戏（绝区零 / 鸣潮）以管理员权限运行，普通权限进程发出的合成输入会被 UIPI 丢弃，
所以这个脚本需要用 `Start-Process -Verb RunAs` 以高完整性级别启动。

用法:
    python win_input.py click X Y [--double] [--right]
    python win_input.py move X Y
    python win_input.py key ENTER
    python win_input.py keys "ctrl+a" "esc"
    python win_input.py type "text"
    python win_input.py drag X1 Y1 X2 Y2
"""

from __future__ import annotations

import ctypes
import sys
import time

user32 = ctypes.windll.user32

MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
KEYEVENTF_KEYUP = 0x0002


def move(x: int, y: int) -> None:
    user32.SetCursorPos(int(x), int(y))
    time.sleep(0.05)


def click(x: int, y: int, double: bool = False, right: bool = False) -> None:
    move(x, y)
    down, up = (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP) if right else (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP)
    user32.mouse_event(down, 0, 0, 0, 0)
    time.sleep(0.05)
    user32.mouse_event(up, 0, 0, 0, 0)
    if double:
        time.sleep(0.08)
        user32.mouse_event(down, 0, 0, 0, 0)
        time.sleep(0.05)
        user32.mouse_event(up, 0, 0, 0, 0)


def drag(x1: int, y1: int, x2: int, y2: int, steps: int = 20) -> None:
    move(x1, y1)
    user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(0.05)
    for i in range(1, steps + 1):
        move(x1 + (x2 - x1) * i // steps, y1 + (y2 - y1) * i // steps)
    user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)


VK = {
    "ENTER": 0x0D, "ESC": 0x1B, "SPACE": 0x20, "TAB": 0x09, "BACKSPACE": 0x08,
    "LEFT": 0x25, "UP": 0x26, "RIGHT": 0x27, "DOWN": 0x28,
    "F1": 0x70, "F2": 0x71, "F3": 0x72, "F4": 0x73, "F5": 0x74, "F6": 0x75,
    "F7": 0x76, "F8": 0x77, "F9": 0x78, "F10": 0x79, "F11": 0x7A, "F12": 0x7B,
    "ALT": 0x12, "CTRL": 0x11, "SHIFT": 0x10,
}


def _vk(name: str) -> int:
    n = name.strip().upper()
    if n in VK:
        return VK[n]
    if len(n) == 1:
        return ord(n)
    raise SystemExit(f"unknown key: {name}")


def key(combo: str, hold: float = 0.03) -> None:
    parts = combo.split("+")
    codes = [_vk(p) for p in parts]
    for c in codes:
        user32.keybd_event(c, 0, 0, 0)
        time.sleep(0.02)
    time.sleep(hold)
    for c in reversed(codes):
        user32.keybd_event(c, 0, KEYEVENTF_KEYUP, 0)
        time.sleep(0.02)


def type_text(text: str) -> None:
    """Unicode 文本逐字符发送（KEYEVENTF_UNICODE=4）。"""
    for ch in text:
        code = ord(ch)
        user32.keybd_event(0, code, 0x0004, 0)
        user32.keybd_event(0, code, 0x0004 | KEYEVENTF_KEYUP, 0)
        time.sleep(0.01)


def windows(out_path: str | None = None) -> None:
    """列出可见顶层窗口：hwnd | pid | 标题 | 矩形。"""
    from ctypes import wintypes

    result: list[str] = []
    enum_proc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _lparam):
        if user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            rect = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            result.append(
                f"{hwnd} | pid={pid.value} | {buf.value} | ({rect.left},{rect.top})-({rect.right},{rect.bottom})"
            )
        return True

    user32.EnumWindows(enum_proc(cb), 0)
    text = "\n".join(result)
    if out_path:
        with open(out_path, "w", encoding="utf-8") as fh:
            fh.write(text)
    else:
        print(text)


def focus(hwnd: int) -> None:
    SW_RESTORE = 9
    user32.ShowWindow(hwnd, SW_RESTORE)
    time.sleep(0.1)
    # 用 Alt 键绕过前台锁
    user32.keybd_event(0x12, 0, 0, 0)
    user32.keybd_event(0x12, 0, KEYEVENTF_KEYUP, 0)
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.1)


def minimize(hwnd: int) -> None:
    user32.ShowWindow(hwnd, 6)  # SW_MINIMIZE


def shot(path: str) -> None:
    from PIL import ImageGrab

    ImageGrab.grab().save(path)


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 1
    cmd, rest = argv[0], argv[1:]
    if cmd == "click":
        x, y = int(rest[0]), int(rest[1])
        click(x, y, double="--double" in rest, right="--right" in rest)
    elif cmd == "move":
        move(int(rest[0]), int(rest[1]))
    elif cmd == "key":
        key(rest[0])
    elif cmd == "keys":
        for k in rest:
            key(k)
            time.sleep(0.15)
    elif cmd == "type":
        type_text(rest[0])
    elif cmd == "drag":
        drag(int(rest[0]), int(rest[1]), int(rest[2]), int(rest[3]))
    elif cmd == "windows":
        windows(rest[0] if rest else None)
    elif cmd == "focus":
        focus(int(rest[0]))
    elif cmd == "minimize":
        minimize(int(rest[0]))
    elif cmd == "shot":
        shot(rest[0])
    else:
        raise SystemExit(f"unknown command: {cmd}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
