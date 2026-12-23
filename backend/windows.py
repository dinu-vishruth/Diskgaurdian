"""Small Windows handle boundary for transfers. No path-based delete or overwrite."""

from __future__ import annotations

import ctypes as c
import msvcrt
import os
import re
from contextlib import ExitStack, contextmanager
from ctypes import wintypes as w
from pathlib import Path

from .scanner import SKIP, check_path

k = c.WinDLL("kernel32", use_last_error=True)
handle = w.HANDLE
create = k.CreateFileW
create.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, c.c_void_p, w.DWORD, w.DWORD, handle]
create.restype = handle
info = k.GetFileInformationByHandleEx
info.argtypes = [handle, c.c_int, c.c_void_p, w.DWORD]
set_info = k.SetFileInformationByHandle
set_info.argtypes = info.argtypes
k.CloseHandle.argtypes = [handle]
k.GetFinalPathNameByHandleW.argtypes = [handle, w.LPWSTR, w.DWORD, w.DWORD]


def require(ok):
    if not ok:
        raise c.WinError(c.get_last_error())


def verify_handle(h, p, directory=False):
    attr = (w.DWORD * 2)()
    require(info(h, 9, attr, c.sizeof(attr)))
    if attr[0] & SKIP or bool(attr[0] & 16) != directory:
        raise ValueError("Unsafe file handle")
    buf = c.create_unicode_buffer(32768)
    n = k.GetFinalPathNameByHandleW(h, buf, len(buf), 0)
    if not 0 < n < len(buf) or Path(buf.value.removeprefix("\\\\?\\")) != p:
        raise ValueError("Resolved location changed")


def open_handle(p, access, sharing, creation, extra=0):
    h = create(str(p), access, sharing, None, creation, 0x00200000 | extra, None)
    require(h != c.c_void_p(-1).value)
    return h


@contextmanager
def pin(root: Path, folder: Path):
    check_path(root, folder)
    with ExitStack() as stack:
        current = root
        for part in folder.relative_to(root).parts:
            current /= part
            h = open_handle(current, 0x80, 3, 3, 0x02000000)
            stack.callback(k.CloseHandle, h)
            verify_handle(h, current, True)
        yield


def check_streams(h):
    # FILE_STREAM_INFO. Refuse alternate streams rather than losing them.
    streams = c.create_string_buffer(4096)
    require(info(h, 7, streams, len(streams)))
    length = int.from_bytes(streams.raw[4:8], "little")
    if any(streams.raw[:4]) or streams.raw[24 : 24 + length].decode("utf-16-le") != "::$DATA":
        raise ValueError("Alternate streams cannot be transferred")


def check_metadata(path):
    """File attribute access only, without opening a content stream for reading."""
    h = open_handle(path, 0x80, 0, 3)
    try:
        verify_handle(h, path)
        check_streams(h)
    finally:
        k.CloseHandle(h)


@contextmanager
def exclusive(p, *, new=False, remove=False, resume=False):
    if resume and (new or remove or not re.fullmatch(r"\.guardian-[a-f0-9]{32}\.partial", p.name)):
        raise ValueError("Only a recorded temporary copy can be resumed")
    writable = new or resume
    h = open_handle(
        p, 0x80000000 | (0x40010000 if writable else 0x10000 if remove else 0), 0, 1 if new else 3
    )
    try:
        verify_handle(h, p)
        fd = msvcrt.open_osfhandle(h, os.O_BINARY | (os.O_RDWR if writable else os.O_RDONLY))
    except BaseException:
        k.CloseHandle(h)
        raise
    with os.fdopen(fd, "r+b" if writable else "rb", buffering=0) as file:
        if not new:
            check_streams(h)
        yield file


def raw(file):
    return msvcrt.get_osfhandle(file.fileno())


def dispose(file):
    flag = w.BOOL(1)
    require(set_info(raw(file), 4, c.byref(flag), c.sizeof(flag)))


def commit(file, dest):
    class Rename(c.Structure):
        _fields_ = [
            ("replace", w.DWORD),
            ("root", handle),
            ("length", w.DWORD),
            ("path", c.c_wchar * 32768),
        ]

    record = Rename(0, None, len(str(dest).encode("utf-16-le")), str(dest))
    require(set_info(raw(file), 3, c.byref(record), c.sizeof(record)))
    verify_handle(raw(file), dest)


def preserve(src, dst):
    times = (w.FILETIME * 3)()
    ptrs = [c.byref(t) for t in times]
    require(k.GetFileTime(handle(raw(src)), *ptrs))
    require(k.SetFileTime(handle(raw(dst)), *ptrs))
