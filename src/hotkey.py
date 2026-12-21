"""Global hotkey via Win32 RegisterHotKey, running its own message loop in a
background thread and emitting a Qt signal when the combo is pressed.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes

from PyQt6.QtCore import QObject, QThread, pyqtSignal

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312

_MODS = {"ctrl": MOD_CONTROL, "control": MOD_CONTROL, "alt": MOD_ALT,
         "shift": MOD_SHIFT, "win": MOD_WIN, "cmd": MOD_WIN}

_KEYS = {
    "space": 0x20, "enter": 0x0D, "return": 0x0D, "tab": 0x09, "esc": 0x1B,
    "escape": 0x1B, "backspace": 0x08, "insert": 0x2D, "home": 0x24, "end": 0x23,
    "pageup": 0x21, "pagedown": 0x22, "up": 0x26, "down": 0x28, "left": 0x25,
    "right": 0x27, "capslock": 0x14, "capslk": 0x14, "caps": 0x14, "capital": 0x14,
    "`": 0xC0, "-": 0xBD, "=": 0xBB, ";": 0xBA, ",": 0xBC,
    ".": 0xBE, "/": 0xBF,
}
for _i in range(1, 13):
    _KEYS[f"f{_i}"] = 0x70 + (_i - 1)


def parse_hotkey(spec: str) -> tuple[int, int]:
    """'ctrl+alt+space' -> (modifiers, vk). Raises ValueError if invalid."""
    tokens = [t.strip().lower() for t in spec.split("+") if t.strip()]
    if not tokens:
        raise ValueError("hotkey خالی است")
    mods = 0
    vk = None
    for tok in tokens:
        if tok in _MODS:
            mods |= _MODS[tok]
        elif tok in _KEYS:
            vk = _KEYS[tok]
        elif len(tok) == 1 and (tok.isalnum()):
            vk = ord(tok.upper())
        else:
            raise ValueError(f"کلید ناشناخته در hotkey: {tok}")
    if vk is None:
        raise ValueError("hotkey باید یک کلید اصلی داشته باشد")
    return mods | MOD_NOREPEAT, vk


def ensure_capslock_off() -> None:
    """If CapsLock is currently toggled ON, turn it OFF via keybd_event."""
    try:
        user32 = ctypes.windll.user32
        VK_CAPITAL = 0x14
        KEYEVENTF_EXTENDEDKEY = 0x0001
        KEYEVENTF_KEYUP = 0x0002
        if user32.GetKeyState(VK_CAPITAL) & 1:
            user32.keybd_event(VK_CAPITAL, 0x45, KEYEVENTF_EXTENDEDKEY, 0)
            user32.keybd_event(VK_CAPITAL, 0x45, KEYEVENTF_EXTENDEDKEY | KEYEVENTF_KEYUP, 0)
    except Exception:
        pass


class _HotkeyThread(QThread):
    triggered = pyqtSignal()
    registered = pyqtSignal(bool)
    chosen = pyqtSignal(str)  # the spec that actually registered

    def __init__(self, candidates: list[tuple[str, int, int]]):
        super().__init__()
        self._candidates = candidates  # [(spec, mods, vk), ...]
        self._tid = 0

    def run(self):
        import time
        user32 = ctypes.windll.user32
        self._tid = ctypes.windll.kernel32.GetCurrentThreadId()
        chosen_spec = None
        # try the primary a few times (a just-closed instance may still hold it),
        # then fall through to the alternatives once each.
        for idx, (spec, mods, vk) in enumerate(self._candidates):
            tries = 6 if idx == 0 else 1
            for _ in range(tries):
                if self.isInterruptionRequested():
                    return
                if user32.RegisterHotKey(None, 1, mods, vk):
                    chosen_spec = spec
                    break
                time.sleep(0.5)
            if chosen_spec:
                break
        if not chosen_spec:
            print("[hotkey] RegisterHotKey failed for all candidates")
            self.registered.emit(False)
            return
        print(f"[hotkey] registered OK: {chosen_spec}")
        self.chosen.emit(chosen_spec)
        self.registered.emit(True)
        msg = wintypes.MSG()
        try:
            last_caps = 0.0
            uses_caps = any(k in chosen_spec.lower() for k in ("capslock", "capslk", "caps", "capital"))
            while not self.isInterruptionRequested() and user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
                if msg.message == WM_HOTKEY:
                    if uses_caps:
                        now = time.monotonic()
                        if now - last_caps < .35:
                            continue
                        last_caps = now
                    self.triggered.emit()
                    if uses_caps:
                        # Injecting Caps while Ctrl is down retriggers WM_HOTKEY.
                        while user32.GetAsyncKeyState(0x11) & 0x8000 or user32.GetAsyncKeyState(0x14) & 0x8000:
                            if self.isInterruptionRequested():
                                return
                            time.sleep(.02)
                        ensure_capslock_off()
        finally:
            user32.UnregisterHotKey(None, 1)

    def stop(self):
        self.requestInterruption()
        if self.isRunning() and self._tid:
            # WM_QUIT = 0x0012
            ctypes.windll.user32.PostThreadMessageW(self._tid, 0x0012, 0, 0)


_FALLBACKS = ["ctrl+shift+space", "ctrl+alt+a", "ctrl+alt+z", "ctrl+alt+j",
              "ctrl+shift+f12", "win+j"]


class HotkeyManager(QObject):
    activated = pyqtSignal()
    registered = pyqtSignal(bool)
    chosen = pyqtSignal(str)

    def __init__(self, spec: str, fallbacks: list[str] | None = None):
        super().__init__()
        fb_list = _FALLBACKS if fallbacks is None else fallbacks
        specs = [spec] + [s for s in fb_list if s != spec]
        candidates: list[tuple[str, int, int]] = []
        for s in specs:
            try:
                mods, vk = parse_hotkey(s)
                candidates.append((s, mods, vk))
            except ValueError:
                continue
        if not candidates:  # spec invalid and no fallback parsed — should not happen
            mods, vk = parse_hotkey("ctrl+shift+space")
            candidates = [("ctrl+shift+space", mods, vk)]
        self._thread = _HotkeyThread(candidates)
        self._thread.triggered.connect(self.activated)
        self._thread.registered.connect(self.registered)
        self._thread.chosen.connect(self.chosen)

    def start(self):
        self._thread.start()

    def stop(self):
        self._thread.stop()
        self._thread.wait(1000)
