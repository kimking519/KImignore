"""KimIgnore Windows Desktop Shell: embedded FastAPI + System Tray + Native Global Hotkey (Alt+Space)."""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import inspect
import json
import logging
import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

# Ensure backend package is importable
ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import pystray
import uvicorn
import webview
from PIL import Image, ImageDraw

from app.main import app as fastapi_app
from app.main import app_state

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("kimignore.desktop")

HOST = "127.0.0.1"
PORT = 8765
BASE_URL = f"http://{HOST}:{PORT}"

# Windows RegisterHotKey constants
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
VK_SPACE = 0x20
VK_K = 0x4B


WM_SETICON = 0x0080
ICON_SMALL = 0
ICON_BIG = 1
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x0010
LR_DEFAULTSIZE = 0x0040
APP_ICON_PATH = ROOT_DIR / "desktop" / "kimignore.ico"


def _create_app_icon_image(size: int = 256) -> Image.Image:
    """Draw the unified amber-orange rounded gradient 'K' emblem matching the web UI."""
    # Draw at 256x256 and downsample with LANCZOS for razor-sharp edges at all icon sizes
    base = 256
    img = Image.new("RGBA", (base, base), (0, 0, 0, 0))

    # Diagonal gradient from amber-400 (#fbbf24) -> amber-500 (#f59e0b) -> orange-600 (#ea580c)
    grad = Image.new("RGBA", (base, base), (0, 0, 0, 0))
    px = grad.load()
    for y in range(base):
        for x in range(base):
            t = (x + y) / (2.0 * (base - 1))
            if t < 0.5:
                k = t * 2.0
                r = int(251 + (245 - 251) * k)
                g = int(191 + (158 - 191) * k)
                b = int(36 + (11 - 36) * k)
            else:
                k = (t - 0.5) * 2.0
                r = int(245 + (234 - 245) * k)
                g = int(158 + (88 - 158) * k)
                b = int(11 + (12 - 11) * k)
            px[x, y] = (r, g, b, 255)

    mask = Image.new("L", (base, base), 0)
    mdraw = ImageDraw.Draw(mask)
    mdraw.rounded_rectangle([12, 12, base - 12, base - 12], radius=56, fill=255)
    img.paste(grad, (0, 0), mask)

    # Bold geometric dark 'K' (zinc-950 #09090b) centered inside the rounded square
    draw = ImageDraw.Draw(img)
    ink = (9, 9, 11, 255)
    # Left vertical stem
    draw.rounded_rectangle([72, 60, 106, 196], radius=6, fill=ink)
    # Upper diagonal arm
    draw.polygon([(102, 128), (156, 60), (194, 60), (132, 134)], fill=ink)
    # Lower diagonal leg
    draw.polygon([(114, 118), (144, 118), (196, 196), (156, 196)], fill=ink)

    if size != base:
        return img.resize((size, size), Image.Resampling.LANCZOS)
    return img


def _ensure_app_ico() -> Path:
    """Generate multi-resolution Windows .ico file for taskbar & titlebar icons."""
    APP_ICON_PATH.parent.mkdir(parents=True, exist_ok=True)
    icon_img = _create_app_icon_image(256)
    icon_img.save(
        APP_ICON_PATH,
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    return APP_ICON_PATH


def _create_tray_icon_image() -> Image.Image:
    """Return the unified 64x64 amber 'K' icon for the Windows system tray."""
    return _create_app_icon_image(64)


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_uint32),
        ("Data2", ctypes.c_uint16),
        ("Data3", ctypes.c_uint16),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class _PROPERTYKEY(ctypes.Structure):
    _fields_ = [("fmtid", _GUID), ("pid", ctypes.c_uint32)]


class _PROPVARIANT(ctypes.Structure):
    _fields_ = [
        ("vt", ctypes.c_uint16),
        ("r1", ctypes.c_uint16),
        ("r2", ctypes.c_uint16),
        ("r3", ctypes.c_uint16),
        ("data", ctypes.c_void_p),
        ("data2", ctypes.c_void_p),
    ]


APP_USER_MODEL_ID = "KimIgnore.LocalKnowledgeStudio.1"
LAUNCHER_EXE_PATH = ROOT_DIR / "KimIgnore.exe"


def _guid_from_str(text: str) -> _GUID:
    g = _GUID()
    ctypes.windll.ole32.CLSIDFromString(ctypes.c_wchar_p(text), ctypes.byref(g))
    return g


def _set_window_pin_properties(hwnd: int) -> bool:
    """Set AppUserModelID + RelaunchCommand/Icon/DisplayName on a window so that
    'Pin to taskbar' from the running taskbar button pins KimIgnore.exe (not pythonw.exe)."""
    if not LAUNCHER_EXE_PATH.exists():
        return False
    try:
        shell32 = ctypes.windll.shell32
        iid = _guid_from_str("{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}")  # IPropertyStore
        fmtid = _guid_from_str("{9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}")  # AppUserModel
        ppv = ctypes.c_void_p()
        hr = shell32.SHGetPropertyStoreForWindow(
            ctypes.c_void_p(hwnd), ctypes.byref(iid), ctypes.byref(ppv)
        )
        if hr != 0 or not ppv.value:
            return False

        vtbl = ctypes.cast(ppv, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        proto_set = ctypes.WINFUNCTYPE(
            ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(_PROPERTYKEY), ctypes.POINTER(_PROPVARIANT)
        )
        proto_commit = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)
        proto_release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)
        set_value = proto_set(vtbl[6])
        commit = proto_commit(vtbl[7])
        release = proto_release(vtbl[2])

        exe = str(LAUNCHER_EXE_PATH)
        entries = [
            (5, APP_USER_MODEL_ID),  # System.AppUserModel.ID
            (2, f'"{exe}"'),  # RelaunchCommand
            (3, f"{exe},0"),  # RelaunchIconResource
            (4, "KimIgnore"),  # RelaunchDisplayNameResource
        ]
        keep_alive = []
        try:
            for pid, value in entries:
                key = _PROPERTYKEY(fmtid, pid)
                buf = ctypes.create_unicode_buffer(value)
                keep_alive.append(buf)
                pv = _PROPVARIANT()
                pv.vt = 31  # VT_LPWSTR
                pv.data = ctypes.cast(buf, ctypes.c_void_p).value
                set_value(ppv, ctypes.byref(key), ctypes.byref(pv))
            commit(ppv)
        finally:
            release(ppv)
        return True
    except Exception as exc:
        logger.debug("_set_window_pin_properties failed: %s", exc)
        return False


def _set_windows_app_id() -> None:
    """Assign an explicit AppUserModelID so Windows taskbar uses KimIgnore's icon instead of python.exe."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except Exception as exc:
        logger.debug("SetCurrentProcessExplicitAppUserModelID failed: %s", exc)


def _apply_windows_icons_to_process(ico_path: Path) -> tuple[int, int]:
    """Attach the custom .ico (big + small) to all top-level Win32 windows owned by this process."""
    if sys.platform != "win32" or not ico_path.exists():
        return (0, 0)

    user32 = ctypes.windll.user32
    pid = os.getpid()
    hicon_big = user32.LoadImageW(None, str(ico_path), IMAGE_ICON, 48, 48, LR_LOADFROMFILE)
    hicon_small = user32.LoadImageW(None, str(ico_path), IMAGE_ICON, 16, 16, LR_LOADFROMFILE)
    if not hicon_big:
        hicon_big = user32.LoadImageW(None, str(ico_path), IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE)
    if not hicon_small:
        hicon_small = hicon_big

    enum_proc_type = ctypes.WINFUNCTYPE(ctypes.wintypes.BOOL, ctypes.wintypes.HWND, ctypes.wintypes.LPARAM)

    def _on_hwnd(hwnd, _lparam):
        win_pid = ctypes.wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(win_pid))
        if win_pid.value == pid:
            if hicon_big:
                user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG, hicon_big)
            if hicon_small:
                user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, hicon_small)
            if user32.IsWindowVisible(hwnd) or user32.GetWindowTextLengthW(hwnd) > 0:
                _set_window_pin_properties(hwnd)
        return True

    callback = enum_proc_type(_on_hwnd)
    # Apply immediately and retry briefly in case WebView2 creates its host HWND asynchronously
    for delay in (0.0, 0.25, 0.8):
        if delay:
            time.sleep(delay)
        user32.EnumWindows(callback, 0)
    return (int(hicon_big or 0), int(hicon_small or 0))


MAIN_WINDOW_TITLE = "KimIgnore — 本地 AI 知识库"
DEFAULT_WIN_W, DEFAULT_WIN_H = 1220, 820
MIN_WIN_W, MIN_WIN_H = 900, 620


class WindowStateStore:
    """Persist main window size / position / maximized state in vault/window_state.json."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.state: dict[str, object] = {}
        self._timer: threading.Timer | None = None
        self._lock = threading.Lock()
        self.load()

    def load(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                self.state = data
        except Exception:
            self.state = {}

    @staticmethod
    def _virtual_screen() -> tuple[int, int, int, int]:
        if sys.platform != "win32":
            return (0, 0, 1920, 1080)
        gm = ctypes.windll.user32.GetSystemMetrics
        return (gm(76), gm(77), gm(78), gm(79))  # SM_X/Y/CX/CYVIRTUALSCREEN

    def initial_geometry(self) -> dict[str, object]:
        """Return create_window kwargs restoring last geometry, validated to be on a visible screen."""
        s = self.state
        try:
            w = int(s.get("width", DEFAULT_WIN_W))
            h = int(s.get("height", DEFAULT_WIN_H))
        except (TypeError, ValueError):
            return {"width": DEFAULT_WIN_W, "height": DEFAULT_WIN_H}
        w = max(MIN_WIN_W, w)
        h = max(MIN_WIN_H, h)
        kwargs: dict[str, object] = {"width": w, "height": h}
        if isinstance(s.get("x"), int) and isinstance(s.get("y"), int):
            x, y = int(s["x"]), int(s["y"])
            vx, vy, vw, vh = self._virtual_screen()
            if x + 160 > vx and x < vx + vw - 160 and y >= vy - 10 and y < vy + vh - 120:
                kwargs["x"] = x
                kwargs["y"] = y
        if s.get("maximized") is True:
            kwargs["maximized"] = True
        return kwargs

    def update(self, **fields: object) -> None:
        with self._lock:
            self.state.update(fields)
            if self._timer is not None:
                self._timer.cancel()
            self._timer = threading.Timer(0.6, self.flush)
            self._timer.daemon = True
            self._timer.start()

    def flush(self) -> None:
        with self._lock:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.write_text(json.dumps(self.state, ensure_ascii=False, indent=2), encoding="utf-8")
            except Exception as exc:
                logger.debug("window state save failed: %s", exc)


def _main_hwnd() -> int:
    if sys.platform != "win32":
        return 0
    return int(ctypes.windll.user32.FindWindowW(None, MAIN_WINDOW_TITLE) or 0)


def _wait_for_server(timeout: float = 15.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection((HOST, PORT), timeout=0.4):
                return True
        except OSError:
            time.sleep(0.15)
    return False


class DesktopBridge:
    """JS-callable bridge exposed as `window.pywebview.api` inside WebView2."""

    def __init__(self, controller: "DesktopController") -> None:
        self._ctrl = controller

    def hide_quick(self) -> None:
        self._ctrl.hide_quick_window()

    def open_main(self) -> None:
        self._ctrl.show_main_window()

    def open_external(self, url: str) -> None:
        clean = (url or "").strip()
        if clean.startswith(("http://", "https://")):
            webbrowser.open(clean)


class DesktopController:
    def __init__(self) -> None:
        self.main_win: webview.Window | None = None
        self.quick_win: webview.Window | None = None
        self.tray: pystray.Icon | None = None
        self._server: uvicorn.Server | None = None
        self._quitting = False
        self._quick_visible = False
        self._hotkey_thread: threading.Thread | None = None
        self._hotkey_tid: int | None = None
        self._hicons: tuple[int, int] = (0, 0)
        self.active_hotkey_label = "Alt+Space"

    def start_backend(self) -> None:
        cfg = app_state.config_manager.config
        bind_host = "0.0.0.0" if cfg.sync.enable_lan else HOST
        config = uvicorn.Config(
            fastapi_app,
            host=bind_host,
            port=PORT,
            log_level="info",
            access_log=False,
        )
        self._server = uvicorn.Server(config)
        t = threading.Thread(target=self._server.run, name="kimignore-uvicorn", daemon=True)
        t.start()
        if not _wait_for_server():
            raise RuntimeError(f"Backend failed to start on {BASE_URL}")
        logger.info("Embedded FastAPI backend ready at %s", BASE_URL)

    def show_main_window(self) -> None:
        if self.main_win is not None:
            try:
                self.main_win.show()
                self.main_win.restore()
            except Exception as exc:
                logger.debug("show_main_window error: %s", exc)

    def toggle_quick_window(self) -> None:
        if self.quick_win is None:
            return
        if self._quick_visible:
            self.hide_quick_window()
        else:
            self.show_quick_window()

    def show_quick_window(self) -> None:
        if self.quick_win is None:
            return
        try:
            self.quick_win.show()
            self.quick_win.restore()
            self._quick_visible = True
            self.quick_win.evaluate_js(
                "window.dispatchEvent(new CustomEvent('kimignore:focus-quick'));"
            )
        except Exception as exc:
            logger.debug("show_quick_window error: %s", exc)

    def hide_quick_window(self) -> None:
        if self.quick_win is None:
            return
        try:
            self.quick_win.hide()
            self._quick_visible = False
        except Exception as exc:
            logger.debug("hide_quick_window error: %s", exc)

    def open_vault_folder(self) -> None:
        vault_path = app_state.config_manager.config.vault_path
        vault_path.mkdir(parents=True, exist_ok=True)
        os.startfile(str(vault_path))

    def quit_app(self) -> None:
        if self._quitting:
            return
        self._quitting = True
        logger.info("Shutting down KimIgnore desktop...")
        # Stop Windows hotkey message loop
        if self._hotkey_tid:
            try:
                ctypes.windll.user32.PostThreadMessageW(self._hotkey_tid, 0x0012, 0, 0)  # WM_QUIT
            except Exception:
                pass
        if self.tray:
            try:
                self.tray.stop()
            except Exception:
                pass
        if self._server:
            self._server.should_exit = True
        for win in (self.quick_win, self.main_win):
            if win is not None:
                try:
                    win.destroy()
                except Exception:
                    pass

    def _start_windows_hotkey_listener(self) -> None:
        """Register native Windows global hotkey (Alt+Space, fallback Ctrl+Shift+K) with zero admin rights."""
        if sys.platform != "win32":
            return

        def _loop():
            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            self._hotkey_tid = kernel32.GetCurrentThreadId()

            hotkey_id = 1
            registered = bool(user32.RegisterHotKey(None, hotkey_id, MOD_ALT | MOD_NOREPEAT, VK_SPACE))
            if registered:
                self.active_hotkey_label = "Alt+Space"
                logger.info("Registered Windows global hotkey: Alt+Space")
            else:
                registered = bool(
                    user32.RegisterHotKey(None, hotkey_id, MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT, VK_K)
                )
                if registered:
                    self.active_hotkey_label = "Ctrl+Shift+K"
                    logger.info("Alt+Space busy; registered fallback hotkey: Ctrl+Shift+K")
                else:
                    logger.warning("Could not register global hotkey (both Alt+Space and Ctrl+Shift+K busy).")
                    return

            msg = ctypes.wintypes.MSG()
            try:
                while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
                    if msg.message == WM_HOTKEY and msg.wParam == hotkey_id:
                        self.toggle_quick_window()
                    user32.TranslateMessage(ctypes.byref(msg))
                    user32.DispatchMessageW(ctypes.byref(msg))
            finally:
                user32.UnregisterHotKey(None, hotkey_id)

        self._hotkey_thread = threading.Thread(target=_loop, name="kimignore-hotkey", daemon=True)
        self._hotkey_thread.start()

    def _start_tray(self) -> None:
        menu = pystray.Menu(
            pystray.MenuItem(
                lambda _item: f"⚡ 极速投喂 ({self.active_hotkey_label})",
                lambda _icon, _item: self.show_quick_window(),
                default=True,
            ),
            pystray.MenuItem("📚 打开主工作台", lambda _icon, _item: self.show_main_window()),
            pystray.MenuItem("📁 打开本地 Vault 目录", lambda _icon, _item: self.open_vault_folder()),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("❌ 退出 KimIgnore", lambda _icon, _item: self.quit_app()),
        )
        self.tray = pystray.Icon("KimIgnore", _create_tray_icon_image(), "KimIgnore 本地知识库", menu)
        threading.Thread(target=self.tray.run, name="kimignore-tray", daemon=True).start()

    def run(self) -> None:
        _set_windows_app_id()
        ico_path = _ensure_app_ico()
        self.start_backend()
        bridge = DesktopBridge(self)

        store = WindowStateStore(app_state.config_manager.config.vault_path / "window_state.json")
        geometry = store.initial_geometry()

        # Main studio window (hides to tray when closed so background OCR/AI keeps running)
        self.main_win = webview.create_window(
            title=MAIN_WINDOW_TITLE,
            url=BASE_URL,
            min_size=(MIN_WIN_W, MIN_WIN_H),
            js_api=bridge,
            **geometry,
        )

        # Floating Quick Capture window (always on top, hidden initially, pops in <50ms on Alt+Space)
        self.quick_win = webview.create_window(
            title="KimIgnore 极速投喂 (Esc 隐藏 · Ctrl+Enter 入库)",
            url=f"{BASE_URL}/?mode=quick",
            width=560,
            height=330,
            resizable=False,
            on_top=True,
            hidden=True,
            js_api=bridge,
        )

        def _record_main_geometry(*_args) -> None:
            if self._quitting or self.main_win is None:
                return
            hwnd = _main_hwnd()
            user32 = ctypes.windll.user32 if sys.platform == "win32" else None
            if user32 is not None and hwnd:
                if user32.IsIconic(hwnd):
                    return
                if user32.IsZoomed(hwnd):
                    store.update(maximized=True)
                    return
            try:
                store.update(
                    x=int(self.main_win.x),
                    y=int(self.main_win.y),
                    width=int(self.main_win.width),
                    height=int(self.main_win.height),
                    maximized=False,
                )
            except Exception as exc:
                logger.debug("record geometry failed: %s", exc)

        def _on_main_closing():
            if not self._quitting:
                _record_main_geometry()
                store.flush()
                self.main_win.hide()
                return False  # Cancel close -> minimize to system tray
            _record_main_geometry()
            store.flush()
            return True

        def _on_quick_closing():
            if not self._quitting:
                self.hide_quick_window()
                return False
            return True

        self.main_win.events.closing += _on_main_closing
        self.main_win.events.moved += _record_main_geometry
        self.main_win.events.resized += _record_main_geometry
        self.quick_win.events.closing += _on_quick_closing

        def _after_gui_start():
            self._hicons = _apply_windows_icons_to_process(ico_path)
            self._start_windows_hotkey_listener()
            self._start_tray()

        storage_dir = app_state.config_manager.config.vault_path / ".webview_data"
        storage_dir.mkdir(parents=True, exist_ok=True)
        extra_kwargs: dict[str, object] = {}
        if "icon" in inspect.signature(webview.start).parameters:
            extra_kwargs["icon"] = str(ico_path)
        webview.start(
            func=_after_gui_start,
            gui="edgechromium",
            private_mode=False,
            storage_path=str(storage_dir),
            **extra_kwargs,
        )


def main() -> None:
    ctrl = DesktopController()
    ctrl.run()


if __name__ == "__main__":
    main()
