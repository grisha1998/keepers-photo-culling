"""The recycle bin of Windows and the Trash of a Mac. Only finish.py uses this, for a plan that the user confirmed."""
import ctypes
import pathlib
import re
import shutil
import subprocess

from system import MAC, called


def bin_of(folder):
    """{"ok": whether files from this folder go to a recycle bin, "room": how many bytes it takes, "why": why not}. A memory card has none on Windows, which would delete at once."""
    if MAC:
        return _trash(folder)
    drive = pathlib.Path(folder).resolve().drive + "\\"
    if ctypes.windll.kernel32.GetDriveTypeW(drive) != 3:
        return dict(ok=False, room=0, why=f"Drive {drive[:2]} is a memory card or a network drive. Windows has no Recycle Bin there.")
    import winreg
    name = ctypes.create_unicode_buffer(64)
    ctypes.windll.kernel32.GetVolumeNameForVolumeMountPointW(drive, name, 64)
    room = None
    if m := re.search(r"\{.+\}", name.value):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"Software\Microsoft\Windows\CurrentVersion\Explorer\BitBucket\Volume\{m[0]}") as k:
                if winreg.QueryValueEx(k, "NukeOnDelete")[0]:
                    return dict(ok=False, room=0, why=f"The Recycle Bin of drive {drive[:2]} is turned off in Windows.")
                room = winreg.QueryValueEx(k, "MaxCapacity")[0] * 2 ** 20
        except OSError:                                   # never set: Windows takes about a twentieth of the drive
            pass
    return dict(ok=True, room=room or shutil.disk_usage(drive).total // 20, why="")


def _trash(folder):
    """The Trash of a Mac has no limit of its own. Every drive that is connected directly has one, a network drive has none."""
    try:
        there = subprocess.run(["/bin/df", "-l", str(folder)], capture_output=True, text=True)      # -l: only drives of this computer
    except OSError:
        there = None
    if there is None or there.returncode or len(there.stdout.splitlines()) < 2:
        return dict(ok=False, room=0, why=f"{called(folder)} is a network drive. It has no Trash.")
    return dict(ok=True, room=shutil.disk_usage(folder).total, why="")


def recycle(files):
    """Moves files to the recycle bin."""
    if MAC:
        return _to_trash(files)
    import ctypes.wintypes as wt

    class Op(ctypes.Structure):
        _fields_ = [("hwnd", wt.HWND), ("func", wt.UINT), ("source", wt.LPCWSTR), ("to", wt.LPCWSTR), ("flags", wt.WORD), ("aborted", wt.BOOL), ("names", wt.LPVOID), ("title", wt.LPCWSTR)]
    text = ctypes.create_unicode_buffer("\0".join(str(f) for f in files) + "\0\0")
    op = Op(None, 3, ctypes.cast(text, wt.LPCWSTR), None, 0x40 | 0x10 | 0x400 | 0x4, False, None, None)      # to the bin, ask nothing, show nothing
    code = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if code or op.aborted or any(f.exists() for f in files):
        raise OSError(f"Windows could not move files to the Recycle Bin (code {code})")


def binned(file):
    """How many files the recycle bin of this file's drive holds. None: it cannot be asked (a Mac says about every single file whether it got there)."""
    if MAC:
        return None
    import ctypes.wintypes as wt

    class Info(ctypes.Structure):
        _fields_ = [("size", wt.DWORD), ("bytes", ctypes.c_int64), ("items", ctypes.c_int64)]
    i = Info(ctypes.sizeof(Info))
    return i.items if ctypes.windll.shell32.SHQueryRecycleBinW(pathlib.Path(file).drive + "\\", ctypes.byref(i)) == 0 else 0


def _to_trash(files):
    """Asks macOS itself (NSFileManager trashItemAtURL), so that the files can be put back from the Trash."""
    objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
    ctypes.CDLL("/System/Library/Frameworks/Foundation.framework/Foundation")
    objc.objc_getClass.restype = objc.sel_registerName.restype = ctypes.c_void_p
    objc.objc_getClass.argtypes = objc.sel_registerName.argtypes = [ctypes.c_char_p]
    objc.objc_autoreleasePoolPush.restype, objc.objc_autoreleasePoolPop.argtypes = ctypes.c_void_p, [ctypes.c_void_p]

    def send(to, what, *args, kinds=(), back=ctypes.c_void_p):
        return ctypes.CFUNCTYPE(back, ctypes.c_void_p, ctypes.c_void_p, *kinds)(("objc_msgSend", objc))(to, objc.sel_registerName(what), *args)
    pool = objc.objc_autoreleasePoolPush()
    try:
        manager = send(objc.objc_getClass(b"NSFileManager"), b"defaultManager")
        for f in files:
            path = send(objc.objc_getClass(b"NSString"), b"stringWithUTF8String:", str(f).encode(), kinds=[ctypes.c_char_p])
            url = send(objc.objc_getClass(b"NSURL"), b"fileURLWithPath:", path, kinds=[ctypes.c_void_p])
            now = ctypes.c_void_p()
            good = send(manager, b"trashItemAtURL:resultingItemURL:error:", url, ctypes.byref(now), None, kinds=[ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p], back=ctypes.c_bool)
            if not good or f.exists():
                raise OSError(f"{f.name} could not be moved to the Trash")
    finally:
        objc.objc_autoreleasePoolPop(pool)
