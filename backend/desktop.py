"""Opt-in per-user startup and a native Windows notification area icon."""

import ctypes as c
import subprocess
import sys
import threading
import winreg
from ctypes import wintypes as w
from pathlib import Path

from .background import Pause


def set_startup(enabled):
    exe = Path(sys.executable).with_name("pythonw.exe")
    script = Path(__file__).resolve().parents[1] / "launch.py"
    cmd = subprocess.list2cmdline([str(exe), "-I", "-B", str(script), "--background"])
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


# Private window messages carry no commands. Only the local popup returns an action.
TRAY_EVENT = 0x8001
VISIBILITY = 0x8002
WM_POWERBROADCAST = 0x218
PBT_APMRESUMEAUTOMATIC = 0x12


def menu_entries(settings, background):
    entries = [("open", "Open DiskGuardian AI")]
    if settings:
        entries.append(("check", "Check capacity only"))
        if settings.monitoring:
            entries.append(
                ("resume_scans", "Resume automatic scans")
                if background.until("scans")
                else ("pause_scans", "Pause scans and maintenance for 1 hour")
            )
            if settings.notifications:
                entries.append(
                    ("resume_alerts", "Resume alerts")
                    if background.until("alerts")
                    else ("pause_alerts", "Mute alerts for 1 hour")
                )
    return entries


def popup(hwnd, entries):
    user = c.windll.user32
    user.CreatePopupMenu.restype = w.HMENU
    menu = user.CreatePopupMenu()
    if not menu:
        return None
    window = w.HWND(hwnd)
    handle = w.HMENU(menu)
    try:
        for index, (_, text) in enumerate(entries, 1):
            if not user.AppendMenuW(handle, 0, c.c_size_t(index), w.LPCWSTR(text)):
                return None
        pos = w.POINT()
        if not user.GetCursorPos(c.byref(pos)):
            return None
        user.SetForegroundWindow(window)
        # TPM_RETURNCMD | TPM_NONOTIFY | TPM_RIGHTBUTTON
        choice = user.TrackPopupMenu(handle, 0x0182, pos.x, pos.y, 0, window, None)
        user.PostMessageW(window, 0, 0, 0)
        if 1 <= choice <= len(entries):
            return entries[choice - 1][0]
    finally:
        user.DestroyMenu(handle)


class Tray:
    def __init__(self, open_dashboard, guardian, enabled=True):
        self.open = open_dashboard
        self.guardian = guardian
        self.hwnd = None
        self.enabled = enabled
        self.visible = False
        self.ready = threading.Event()
        self.worker = None
        self.thread = threading.Thread(target=self.pump, daemon=True)
        self.thread.start()

    def show(self, enabled):
        self.enabled = enabled
        if self.hwnd:
            c.windll.user32.PostMessageW(w.HWND(self.hwnd), VISIBILITY, 0, 0)

    def notify(self, message):
        if not self.ready.wait(2) or not self.hwnd or not self.visible or not self.enabled:
            return False
        icon = Icon(c.sizeof(Icon), self.hwnd, 1, 16)
        icon.title = "DiskGuardian AI"
        icon.text = message[:200]
        icon.kind = 129
        return bool(c.windll.shell32.Shell_NotifyIconW(1, c.byref(icon)))

    def close(self):
        if self.hwnd:
            c.windll.user32.PostMessageW(w.HWND(self.hwnd), 16, 0, 0)
        self.thread.join(2)
        if self.worker:
            self.worker.join()

    def command(self, action):
        g = self.guardian
        if g.stop.is_set() or not self.enabled:
            return
        if action == "open":
            self.open()
            return
        try:
            if action == "check":
                g.background.check("tray")
            elif action in {"pause_scans", "resume_scans", "pause_alerts", "resume_alerts"}:
                verb, target = action.split("_")
                g.background.pause(Pause(target=target, minutes=60 if verb == "pause" else 0), "tray")
            else:
                raise ValueError("Unsupported tray command")
        except Exception as exc:
            g.store.event("tray_command_failed", error=type(exc).__name__)
            self.notify("Command unavailable. Check the dashboard and try again when idle.")

    def dispatch(self, action):
        if action and not (self.worker and self.worker.is_alive()):
            self.worker = threading.Thread(target=self.command, args=(action,), daemon=True)
            self.worker.start()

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
        shell = c.windll.shell32.Shell_NotifyIconW
        icon = Icon(
            c.sizeof(Icon),
            None,
            1,
            7,
            TRAY_EVENT,
            u.LoadIconW(None, 32518),
            "DiskGuardian AI · Right-click for monitoring controls",
        )

        def sync():
            if self.enabled and not self.visible:
                self.visible = bool(shell(0, c.byref(icon)))
            elif not self.enabled and self.visible:
                shell(2, c.byref(icon))
                self.visible = False

        @PROC
        def handler(hwnd, msg, wp, lp):
            if msg == TRAY_EVENT and self.visible and self.enabled:
                if lp in (0x202, 0x405):
                    self.dispatch("open")
                elif lp == 0x205:
                    g = self.guardian
                    self.dispatch(popup(hwnd, menu_entries(g.store.settings(), g.background)))
                    shell(3, c.byref(icon))
                return 0
            if msg == WM_POWERBROADCAST and wp == PBT_APMRESUMEAUTOMATIC:
                self.guardian.wake.set()
                return 1
            if self.hwnd and (msg == VISIBILITY or (restart and msg == restart)):
                if msg == restart:
                    self.visible = False
                sync()
                return 0
            if msg == 2:
                if self.visible:
                    shell(2, c.byref(icon))
                self.visible = False
                u.PostQuitMessage(0)
                return 0
            return u.DefWindowProcW(hwnd, msg, wp, lp)

        wc = Window()
        wc.name = "DiskGuardianTray"
        wc.callback = handler
        wc.instance = instance
        if not u.RegisterClassW(c.byref(wc)):
            self.ready.set()
            return
        try:
            self.hwnd = u.CreateWindowExW(
                0, wc.name, "DiskGuardian AI", 0, 0, 0, 0, 0, None, None, w.HINSTANCE(instance), None
            )
            if not self.hwnd:
                return
            icon.hwnd = self.hwnd
            sync()
            self.ready.set()
            msg = w.MSG()
            while u.GetMessageW(c.byref(msg), None, 0, 0) > 0:
                u.TranslateMessage(c.byref(msg))
                u.DispatchMessageW(c.byref(msg))
        finally:
            self.ready.set()
            self.hwnd = None
            u.UnregisterClassW(wc.name, w.HINSTANCE(instance))
