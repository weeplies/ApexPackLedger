import ctypes as win
from ctypes import wintypes as w
from pathlib import PureWindowsPath
from threading import Event, Thread

from PIL import ImageGrab

HOTKEY_LABEL = "F8"
VK_F8 = 0x77

_user = win.WinDLL("user32", use_last_error=True)
_kernel = win.WinDLL("kernel32", use_last_error=True)

_user.GetForegroundWindow.restype = w.HWND
_user.GetWindowThreadProcessId.argtypes = (w.HWND, win.POINTER(w.DWORD))
_user.GetClientRect.argtypes = (w.HWND, win.POINTER(w.RECT))
_user.ClientToScreen.argtypes = (w.HWND, win.POINTER(w.POINT))
_user.GetWindowTextW.argtypes = (w.HWND, w.LPWSTR, win.c_int)
_user.RegisterHotKey.argtypes = (w.HWND, win.c_int, w.UINT, w.UINT)
_user.UnregisterHotKey.argtypes = (w.HWND, win.c_int)
_user.GetMessageW.argtypes = (win.POINTER(w.MSG), w.HWND, w.UINT, w.UINT)
_user.PostThreadMessageW.argtypes = (w.DWORD, w.UINT, w.WPARAM, w.LPARAM)
_kernel.OpenProcess.argtypes = (w.DWORD, w.BOOL, w.DWORD)
_kernel.OpenProcess.restype = w.HANDLE
_kernel.QueryFullProcessImageNameW.argtypes = (w.HANDLE, w.DWORD, w.LPWSTR, win.POINTER(w.DWORD))
_kernel.CloseHandle.argtypes = (w.HANDLE,)
_kernel.CreateMutexW.argtypes = (w.LPVOID, w.BOOL, w.LPCWSTR)
_kernel.CreateMutexW.restype = w.HANDLE


def enable_dpi_awareness():
    if not getattr(_user, "SetProcessDpiAwarenessContext", lambda _: False)(win.c_void_p(-4)):
        _user.SetProcessDPIAware()


def acquire_instance(name="Local\\ApexCaptureUploader"):
    win.set_last_error(0)
    handle = _kernel.CreateMutexW(None, False, name)
    if not handle:
        raise win.WinError(win.get_last_error())
    if win.get_last_error() == 183:
        release_instance(handle)
        return None
    return handle


def release_instance(handle):
    _kernel.CloseHandle(handle)


def _is_apex_window(hwnd, *, allow_title=True):
    pid = w.DWORD()
    _user.GetWindowThreadProcessId(hwnd, win.byref(pid))
    process = _kernel.OpenProcess(0x1000, False, pid.value)
    if process:
        try:
            path = win.create_unicode_buffer(1024)
            length = w.DWORD(len(path))
            if _kernel.QueryFullProcessImageNameW(process, 0, path, win.byref(length)):
                if PureWindowsPath(path.value).stem.casefold() in {"r5apex", "r5apex_dx12"}:
                    return True
        finally:
            _kernel.CloseHandle(process)
    if not allow_title:
        return False
    title = win.create_unicode_buffer(128)
    _user.GetWindowTextW(hwnd, title, len(title))
    return title.value.strip().casefold().removesuffix("™") in {"apex legends", "apex 英雄", "apex英雄"}


def grab_client(hwnd):
    bounds = w.RECT()
    origin = w.POINT()
    if not _user.GetClientRect(hwnd, win.byref(bounds)) or not _user.ClientToScreen(hwnd, win.byref(origin)):
        raise ValueError("无法读取游戏窗口。")
    width, height = bounds.right, bounds.bottom
    if width <= 0 or height <= 0:
        raise ValueError("游戏窗口尚未显示。")
    x, y = origin.x, origin.y
    return ImageGrab.grab(bbox=(x, y, x + width, y + height), all_screens=True)


def foreground_apex_window(*, allow_title=False):
    hwnd = _user.GetForegroundWindow()
    return hwnd if hwnd and _is_apex_window(hwnd, allow_title=allow_title) else None


def capture_apex(hwnd, *, strict=False):
    if not hwnd or _user.GetForegroundWindow() != hwnd or not _is_apex_window(hwnd, allow_title=not strict):
        raise ValueError("请在 Apex 游戏窗口中按截图键。")
    try:
        image = grab_client(hwnd)
    except OSError as exc:
        raise ValueError("截图失败，请使用游戏的无边框窗口模式。") from exc
    if _user.GetForegroundWindow() != hwnd:
        raise ValueError("截图时游戏窗口失去了焦点，请重截。")
    low, high = image.resize((64, 64)).convert("L").getextrema()
    if high <= 16 or high - low < 6:
        raise ValueError("截到空白画面，请使用游戏的无边框窗口模式。")
    return image


class Hotkeys(Thread):
    def __init__(self, events, request_capture):
        super().__init__(daemon=True)
        self.events = events
        self.request_capture = request_capture
        self.stopping = Event()
        self.thread_id = None

    def run(self):
        message = w.MSG()
        _user.PeekMessageW(win.byref(message), None, 0, 0, 0)
        self.thread_id = _kernel.GetCurrentThreadId()
        if not _user.RegisterHotKey(None, 1, 0x4000, VK_F8):
            self.events.put(("hotkey_error", HOTKEY_LABEL))
            return
        try:
            while not self.stopping.is_set() and _user.GetMessageW(win.byref(message), None, 0, 0) > 0:
                if message.message == 0x0312 and message.wParam == 1:
                    self.request_capture(_user.GetForegroundWindow())
        finally:
            _user.UnregisterHotKey(None, 1)

    def stop(self):
        self.stopping.set()
        if self.thread_id is not None:
            _user.PostThreadMessageW(self.thread_id, 0x0012, 0, 0)
