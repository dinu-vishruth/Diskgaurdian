"""Opt-in per-user startup and a native Windows notification area icon."""

import ctypes as c
import subprocess
import sys
import threading
import winreg
from ctypes import wintypes as w
from pathlib import Path


def set_startup(enabled):
    exe = Path(sys.executable).with_name("pythonw.exe")
    script = Path(__file__).resolve().parents[1] / "launch.py"
    cmd = subprocess.list2cmdline([str(exe), "-I", str(script), "--background"])
    if enabled and (not exe.is_file() or not script.is_file() or len(cmd) > 260):
        raise ValueError("Choose a shorter installation path with pythonw.exe")
    with winreg.CreateKeyEx(
        winreg.HKEY_CURRENT_USER,
        r"Software\Microsoft\Windows\CurrentVersion\Run",
        0,
        winreg.KEY_SET_VALUE,
    ) as key:
        if enabled:
            winreg.SetValueEx(key, "DiskGuardianAI", 0, winreg.REG_SZ, cmd)
        else:
            try:
                winreg.DeleteValue(key, "DiskGuardianAI")
            except FileNotFoundError:
                pass


PROC = c.WINFUNCTYPE(c.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM)


class Window(c.Structure):
    _fields_ = [
        ("style", w.UINT),
        ("callback", PROC),
        ("cls", c.c_int),
        ("extra", c.c_int),
        ("instance", w.HANDLE),
        ("icon", w.HANDLE),
        ("cursor", w.HANDLE),
        ("brush", w.HANDLE),
        ("menu", w.LPCWSTR),
        ("name", w.LPCWSTR),
    ]


class Icon(c.Structure):
    _fields_ = [
        ("size", w.DWORD),
        ("hwnd", w.HWND),
        ("uid", w.UINT),
        ("flags", w.UINT),
        ("event", w.UINT),
        ("icon", w.HICON),
        ("tip", c.c_wchar * 128),
        ("state", w.DWORD),
        ("mask", w.DWORD),
        ("text", c.c_wchar * 256),
        ("version", w.UINT),
        ("title", c.c_wchar * 64),
        ("kind", w.DWORD),
        ("guid", c.c_byte * 16),
        ("balloon", w.HICON),
    ]


class Tray:
    def __init__(self, open_dashboard):
        self.open = open_dashboard
        self.hwnd = None
        self.ready = threading.Event()
        self.thread = threading.Thread(target=self.pump, daemon=True)
        self.thread.start()

    def notify(self, message):
        if not self.ready.wait(2) or not self.hwnd:
            return
        icon = Icon(c.sizeof(Icon), self.hwnd, 1, 16)
        icon.title = "DiskGuardian AI"
        icon.text = message[:200]
        icon.kind = 129
        c.windll.shell32.Shell_NotifyIconW(1, c.byref(icon))

    def close(self):
        if self.hwnd:
            c.windll.user32.PostMessageW(w.HWND(self.hwnd), 16, 0, 0)
        self.thread.join(2)

    def pump(self):
        u = c.windll.user32
        k = c.windll.kernel32
        u.DefWindowProcW.restype = c.c_ssize_t
        u.DefWindowProcW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
        u.CreateWindowExW.restype = w.HWND
        u.LoadIconW.restype = w.HICON
        k.GetModuleHandleW.restype = w.HMODULE
        instance = k.GetModuleHandleW(None)
        restart = u.RegisterWindowMessageW("TaskbarCreated")
        msgid = 0x8001

        @PROC
        def handler(hwnd, msg, wp, lp):
            if msg == msgid and lp in (0x202, 0x205, 0x405):
                threading.Thread(target=self.open, daemon=True).start()
                return 0
            if msg == restart and self.hwnd:
                c.windll.shell32.Shell_NotifyIconW(0, c.byref(icon))
            if msg == 2:
                u.PostQuitMessage(0)
                return 0
            return u.DefWindowProcW(hwnd, msg, wp, lp)

        wc = Window()
        wc.name = "DiskGuardianTray"
        wc.callback = handler
        wc.instance = instance
        if not u.RegisterClassW(c.byref(wc)):
            return
        self.hwnd = u.CreateWindowExW(
            0, wc.name, "DiskGuardian AI", 0, 0, 0, 0, 0, None, None, w.HINSTANCE(instance), None
        )
        if not self.hwnd:
            return
        icon = Icon(
            c.sizeof(Icon),
            self.hwnd,
            1,
            7,
            msgid,
            u.LoadIconW(None, 32518),
            "DiskGuardian AI · Open dashboard",
        )
        c.windll.shell32.Shell_NotifyIconW(0, c.byref(icon))
        self.ready.set()
        msg = w.MSG()
        while u.GetMessageW(c.byref(msg), None, 0, 0) > 0:
            u.TranslateMessage(c.byref(msg))
            u.DispatchMessageW(c.byref(msg))
        c.windll.shell32.Shell_NotifyIconW(2, c.byref(icon))
        self.hwnd = None
