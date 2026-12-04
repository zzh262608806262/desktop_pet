#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""桌面小猫团子 —— 一只把窗口当山的桌宠。

它能看到你屏幕上真实的窗口：
  * 窗口顶边 / 下边缘 = 可以散步、站立的平台
  * 窗口侧边 = 可以攀爬的墙
  * 任务栏上沿 = 地面
被拖动的窗口它会跟着走；窗口消失它会掉下去；它还会钻进窗口后面，
再从窗口顶部翻上来。

操作：
  左键拖拽 = 拎起来，松手可抛出
  单击     = 戳一下
  双击     = 跳一下；在窗口附近会扑向墙面抓住并攀爬
  右键     = 菜单（键盘操控 / 穿墙 / 攀爬 / 睡觉 / 回任务栏 / 退出）

键盘操控模式（右键菜单进入，Esc 退出）：
  ← → / A D   左右移动（按住 Shift 加速）
  ↑ ↓ / W S   爬墙时上下移动
  空格        跳 / 空中二段跳；爬墙时无方向 = 松手跳，方向 + 空格 = 蹬墙跳对面
  ↓↓ / S S    在窗台/窗沿上连按两次：进入窗口内部或落下
  C           抓住附近的墙 / 松手
  ←←/→→ 或 AA/DD   朝要去的方向连按两次：在窗口外侧和内侧之间切换
  F           穿墙
  Esc         退出操控

运行：python desktop_pet.py
依赖：pip install PySide6
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import math
import os
import random
import subprocess
import sys
import time
from dataclasses import dataclass

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QBrush,
    QColor,
    QCursor,
    QFont,
    QGuiApplication,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import QApplication, QMenu, QWidget

# ---------------------------------------------------------------------------
# Win32
# ---------------------------------------------------------------------------

user32 = ctypes.WinDLL("user32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")

WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_TRANSPARENT = 0x00000020

DWMWA_CLOAKED = 14
DWMWA_EXTENDED_FRAME_BOUNDS = 9

SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010

# 低层键盘钩子（只在键盘操控模式开启期间安装）
WH_KEYBOARD_LL = 13
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105

VK_LEFT = 0x25
VK_UP = 0x26
VK_RIGHT = 0x27
VK_DOWN = 0x28
VK_SPACE = 0x20
VK_ESCAPE = 0x1B
VK_C = 0x43
VK_F = 0x46
VK_A = 0x41
VK_D = 0x44
VK_W = 0x57
VK_S = 0x53
VK_SHIFT = 0x10
VK_LSHIFT = 0xA0
VK_RSHIFT = 0xA1

SPRINT_MULT = 1.7

MANUAL_KEYS = {
    VK_LEFT, VK_UP, VK_RIGHT, VK_DOWN,
    VK_SPACE, VK_ESCAPE, VK_C, VK_F,
    VK_A, VK_D, VK_W, VK_S,
}


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wt.DWORD),
        ("scanCode", wt.DWORD),
        ("flags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wt.WPARAM, wt.LPARAM)

user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, ctypes.c_void_p, wt.DWORD]
user32.SetWindowsHookExW.restype = ctypes.c_void_p
user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
user32.UnhookWindowsHookEx.restype = wt.BOOL
user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, wt.WPARAM, wt.LPARAM]
user32.CallNextHookEx.restype = ctypes.c_ssize_t

user32.EnumWindows.argtypes = [WNDENUMPROC, wt.LPARAM]
user32.EnumWindows.restype = wt.BOOL
user32.IsWindowVisible.argtypes = [wt.HWND]
user32.IsIconic.argtypes = [wt.HWND]
user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
user32.GetWindowTextLengthW.argtypes = [wt.HWND]
user32.GetWindowTextLengthW.restype = ctypes.c_int
user32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetWindowLongPtrW.argtypes = [wt.HWND, ctypes.c_int]
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowPos.argtypes = [
    wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int,
    ctypes.c_int, ctypes.c_int, ctypes.c_uint,
]
user32.SetWindowPos.restype = wt.BOOL
dwmapi.DwmGetWindowAttribute.argtypes = [
    wt.HWND, wt.DWORD, ctypes.c_void_p, wt.DWORD,
]
dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long

SHELL_CLASSES = {
    "Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd",
    "Windows.UI.Core.CoreWindow", "ApplicationManager_DesktopShellWindow",
    "XamlExplorerHostIslandWindow", "MultitaskingViewFrame", "ForegroundStaging",
    "TaskListThumbnailWnd", "ThumbnailDeviceHelperWnd", "SysShadow",
    "tooltips_class32", "MSCTFIME UI", "Default IME", "IME",
}


@dataclass
class WindowInfo:
    hwnd: int
    rect: QRectF


def scan_windows(exclude_pid: int, exclude_hwnd: int, desk: QRectF, dpr: float):
    """按 z 序（从上到下）枚举可见窗口，转成逻辑坐标，并过滤掉被完全遮住的窗口。"""
    found: list[WindowInfo] = []

    def _cb(hwnd, _lparam):
        h = int(hwnd) if hwnd else 0
        if not h or h == exclude_hwnd:
            return True

        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(wt.HWND(h), ctypes.byref(pid))
        if pid.value == exclude_pid:
            return True

        if not user32.IsWindowVisible(wt.HWND(h)):
            return True
        if user32.IsIconic(wt.HWND(h)):
            return True

        ex = user32.GetWindowLongPtrW(wt.HWND(h), GWL_EXSTYLE)
        if ex & WS_EX_TOOLWINDOW or ex & WS_EX_TRANSPARENT:
            return True

        if user32.GetWindowTextLengthW(wt.HWND(h)) <= 0:
            return True

        cls = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(wt.HWND(h), cls, 256)
        if cls.value in SHELL_CLASSES:
            return True

        cloaked = wt.DWORD()
        if dwmapi.DwmGetWindowAttribute(
            wt.HWND(h), DWMWA_CLOAKED, ctypes.byref(cloaked),
            ctypes.sizeof(cloaked),
        ) == 0 and cloaked.value:
            return True

        rect = wt.RECT()
        ok = dwmapi.DwmGetWindowAttribute(
            wt.HWND(h), DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(rect),
            ctypes.sizeof(rect),
        )
        if ok != 0:
            if not user32.GetWindowRect(wt.HWND(h), ctypes.byref(rect)):
                return True

        w = (rect.right - rect.left) / dpr
        hh = (rect.bottom - rect.top) / dpr
        r = QRectF(rect.left / dpr, rect.top / dpr, w, hh).intersected(desk)
        if r.width() < 120 or r.height() < 80:
            return True
        # 太靠屏幕顶边的窗口顶面站不下猫，直接不作为地形

        # 被更上层的窗口完全盖住 → 看不见，不作为平台
        for prev in found:
            if prev.rect.contains(r):
                return True

        found.append(WindowInfo(h, r))
        return True

    user32.EnumWindows(WNDENUMPROC(_cb), 0)
    return found


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------

WIN_W, WIN_H = 180, 180
FEET_X, FEET_Y = 90, 152

GRAVITY = 2300.0
MAX_FALL = 1900.0
WALK_SPEED = 62.0
CLIMB_SPEED = 78.0
WALL_GAP = 20.0          # 攀爬时脚到墙面的水平距离
BALL_R = 22.0            # 精灵球半径
BALL_CX = 90.0           # 精灵球在窗口里的中心
BALL_CY = 122.0

CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pet_config.json")
AUTOSTART_NAME = "DesktopPet.lnk"


def load_config() -> dict:
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_config(data: dict):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def startup_link_path() -> str:
    base = os.getenv("APPDATA")
    if not base:
        return ""
    return os.path.join(
        base, "Microsoft", "Windows", "Start Menu", "Programs", "Startup", AUTOSTART_NAME
    )


def autostart_enabled() -> bool:
    path = startup_link_path()
    return bool(path and os.path.exists(path))


def set_autostart(enabled: bool) -> bool:
    """在系统启动文件夹里创建/删除快捷方式，开机用 pythonw 静默启动。"""
    link = startup_link_path()
    if not link:
        return False
    if not enabled:
        try:
            os.remove(link)
        except OSError:
            pass
        return not os.path.exists(link)

    script = os.path.abspath(__file__)
    exe = sys.executable
    if exe.lower().endswith("python.exe"):
        candidate = exe[:-10] + "pythonw.exe"
        if os.path.exists(candidate):
            exe = candidate
    safe_link = link.replace("'", "''")
    safe_exe = exe.replace("'", "''")
    safe_script = script.replace("'", "''")
    safe_work = os.path.dirname(script).replace("'", "''")
    ps = (
        "$ws=New-Object -ComObject WScript.Shell;"
        f"$s=$ws.CreateShortcut('{safe_link}');"
        f"$s.TargetPath='{safe_exe}';"
        f"$s.Arguments='\"{safe_script}\"';"
        f"$s.WorkingDirectory='{safe_work}';"
        "$s.WindowStyle=7;$s.Save()"
    )
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
            creationflags=0x08000000,
            capture_output=True,
            timeout=12,
        )
    except Exception:
        pass
    return os.path.exists(link)
GRAB_TOL = 13.0          # 空中抓墙的容差

IDLE = "idle"
WALK = "walk"
CLIMB = "climb"
FALL = "fall"
DRAG = "drag"
PHASE = "phase"
SLEEP = "sleep"

OUTLINE = QColor("#4B3B31")
ORANGE = QColor("#F4B36B")
PINK = QColor("#FFAFA3")
EYE = QColor("#3A2E28")

THOUGHTS = ["喵~", "发呆中…", "咕噜咕噜", "窗台好高", "摸会儿鱼", "想睡觉…", "你好呀"]


def clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else hi if v > hi else v


def smooth(x: float) -> float:
    x = clamp(x, 0.0, 1.0)
    return x * x * (3.0 - 2.0 * x)


def lerp_pt(a: QPointF, b: QPointF, k: float) -> QPointF:
    return QPointF(a.x() + (b.x() - a.x()) * k, a.y() + (b.y() - a.y()) * k)


def subtract_spans(spans, cut_a: float, cut_b: float):
    """从若干区间中扣掉 [cut_a, cut_b]，得到剩余可见区间。"""
    out = []
    for s, e in spans:
        if cut_b <= s or cut_a >= e:
            out.append((s, e))
            continue
        if s < cut_a:
            out.append((s, min(e, cut_a)))
        if cut_b < e:
            out.append((max(s, cut_b), e))
    return out


def enable_dpi_awareness():
    try:
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        return
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass


@dataclass
class Particle:
    x: float
    y: float
    vx: float
    vy: float
    life: float
    max_life: float
    kind: str
    size: float


# ---------------------------------------------------------------------------
# 桌宠
# ---------------------------------------------------------------------------

class DesktopPet(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
            | Qt.WindowDoesNotAcceptFocus
            | Qt.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setFocusPolicy(Qt.NoFocus)
        self.setMouseTracking(True)
        self.setCursor(Qt.OpenHandCursor)

        self.resize(WIN_W, WIN_H)

        screen = QGuiApplication.primaryScreen()
        self.desk = QRectF(screen.availableGeometry())
        self.floor_y = self.desk.bottom()
        self.dpr = screen.devicePixelRatio() or 1.0

        self.pos = QPointF(self.desk.center().x(), self.floor_y)
        self.vel = QPointF(0.0, 0.0)
        self.state = IDLE
        self.support: WindowInfo | None = None   # None = 地面
        self.support_edge = "top"                # top / bottom
        self.facing = 1
        self.grounded = True
        self.land_k = 0.0
        self.grab_cd = 0.0
        self.walk_dir = 1
        self.walk_t = 0.0
        self.climb_wall: WindowInfo | None = None
        self.climb_side = -1
        self.climb_inside = False
        self.jumps_used = 0
        self._walljump_to = None
        self._walljump_until = 0.0
        self.t = 0.0
        self.since_interact = 0.0
        self.next_think = 2.2

        self.manual = False
        self._keys: set[int] = set()
        self._last_tap: dict[int, float] = {}
        self._hook = None
        self._hook_proc = None
        self._climb_dir = 1

        self.platforms: list[WindowInfo] = []
        self.particles: list[Particle] = []

        self._phase: dict = {}
        self._phase_alpha = 1.0
        self._bubble_text = ""
        self._bubble_until = 0.0
        self._react_t = 0.0
        self._blink_until = 0.0
        self._next_blink = 3.0

        self._drag_samples: list[tuple[float, QPointF]] = []
        self._grab_off = QPointF(0, 0)
        self._press_t = 0.0
        self._press_global = QPointF(0, 0)

        # 精灵球形态：启动时先是一颗小球，右键召唤
        self.ball_mode = True
        self.dragging_ball = False
        self._ball_drag_off = QPointF(0.0, 0.0)
        self.ball_t = 0.0
        cfg = load_config()
        bx, by = cfg.get("ball_x"), cfg.get("ball_y")
        if isinstance(bx, (int, float)) and isinstance(by, (int, float)):
            self.ball_center = QPointF(float(bx), float(by))
        else:
            self.ball_center = QPointF(self.desk.right() - 72.0, self.floor_y - 70.0)
        self._clamp_ball()

        self._font = QFont("Microsoft YaHei UI", 9)
        self._font.setBold(True)

        self._last_t = time.perf_counter()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(16)

        self._scan_timer = QTimer(self)
        self._scan_timer.timeout.connect(self._scan)
        self._scan_timer.start(250)

        self._scan()
        self._place_ball_window()

    # ------------------------------------------------------------------
    # 世界扫描
    # ------------------------------------------------------------------
    def _scan(self):
        if self.ball_mode:
            return
        screen = self.screen() or QGuiApplication.primaryScreen()
        self.dpr = screen.devicePixelRatio() or 1.0
        try:
            hwnd = int(self.winId())
        except Exception:
            hwnd = 0
        self.platforms = scan_windows(os.getpid(), hwnd, self.desk, self.dpr)

    def _find_platform(self, hwnd: int) -> WindowInfo | None:
        for w in self.platforms:
            if w.hwnd == hwnd:
                return w
        return None

    def _edge_spans_h(self, w: WindowInfo, y: float):
        """窗口水平边（顶边/下沿）在 y 处，扣除被上层窗口盖住的部分后剩下的可见线段。"""
        spans = [(w.rect.left(), w.rect.right())]
        for other in self.platforms:
            if other is w:
                break
            r = other.rect
            if r.top() + 0.6 < y < r.bottom() - 0.6:
                spans = subtract_spans(spans, r.left(), r.right())
                if not spans:
                    break
        return spans

    def _edge_spans_v(self, w: WindowInfo, x: float):
        """窗口竖直边（左右侧边框）在 x 处，扣除被上层窗口盖住的部分后剩下的可见线段。"""
        spans = [(w.rect.top(), w.rect.bottom())]
        for other in self.platforms:
            if other is w:
                break
            r = other.rect
            if r.left() + 0.6 < x < r.right() - 0.6:
                spans = subtract_spans(spans, r.top(), r.bottom())
                if not spans:
                    break
        return spans

    def _h_visible(self, w: WindowInfo, x: float, y: float) -> bool:
        return any(s - 0.8 <= x <= e + 0.8 for s, e in self._edge_spans_h(w, y))

    def _v_visible(self, w: WindowInfo, x: float, y: float) -> bool:
        # 竖直边在顶端/底端拐角处也要允许贴上
        return any(s - 1.2 <= y <= e + 1.2 for s, e in self._edge_spans_v(w, x))

    def _wall_x_ok(self, x: float) -> bool:
        # 贴屏幕左右边缘的墙不爬，免得猫跑出屏幕
        return self.desk.left() + 12.0 < x < self.desk.right() - 12.0

    def _shift_held(self) -> bool:
        return bool(self._keys & {VK_SHIFT, VK_LSHIFT, VK_RSHIFT})

    def _sync_window(self):
        self.move(
            int(round(self.pos.x())) - FEET_X,
            int(round(self.pos.y())) - FEET_Y,
        )

    def _clamp_ball(self):
        margin = BALL_R + 3.0
        self.ball_center.setX(
            clamp(self.ball_center.x(), self.desk.left() + margin, self.desk.right() - margin)
        )
        self.ball_center.setY(
            clamp(self.ball_center.y(), self.desk.top() + margin, self.floor_y - margin)
        )

    def _place_ball_window(self):
        self._clamp_ball()
        self.move(
            int(round(self.ball_center.x() - BALL_CX)),
            int(round(self.ball_center.y() - BALL_CY)),
        )

    def _save_ball_pos(self):
        cfg = load_config()
        cfg["ball_x"] = round(self.ball_center.x(), 1)
        cfg["ball_y"] = round(self.ball_center.y(), 1)
        save_config(cfg)

    def _recall_ball(self):
        """把猫收回成精灵球，球停在猫当前的位置。"""
        if self.ball_mode:
            return
        if self.manual:
            self._exit_manual()
        self._restore_topmost()
        self._phase = {}
        self._phase_alpha = 1.0
        self.support = None
        self.climb_wall = None
        self.climb_inside = False
        self.vel = QPointF(0.0, 0.0)
        self.state = IDLE
        self.dragging_ball = False
        self.particles.clear()
        self._bubble_text = ""
        self._bubble_until = 0.0
        self.ball_center = QPointF(
            self.pos.x(), self.pos.y() - (FEET_Y - BALL_CY)
        )
        self.ball_mode = True
        self.ball_t = 0.0
        self._place_ball_window()
        self._save_ball_pos()
        self.setCursor(Qt.OpenHandCursor)
        self.update()

    def _summon_from_ball(self):
        """从精灵球里把猫放出来，原地弹一下再落地。"""
        if not self.ball_mode:
            return
        bx, by = self.ball_center.x(), self.ball_center.y()
        self.ball_mode = False
        self._scan()
        self.dragging_ball = False
        self.pos = QPointF(bx, by + (FEET_Y - BALL_CY))
        self.state = FALL
        self.support = None
        self.support_edge = "top"
        self.grounded = False
        self.climb_wall = None
        self.climb_inside = False
        self._phase = {}
        self._phase_alpha = 1.0
        self.vel = QPointF(random.uniform(-55.0, 55.0), -340.0)
        self.grab_cd = 0.5
        self.jumps_used = 0
        self._walljump_to = None
        self.facing = 1 if random.random() < 0.5 else -1
        self._sync_window()
        self._spawn_spark(bx, by, 8)
        self.update()

    def _toggle_autostart(self):
        enabled = not autostart_enabled()
        ok = set_autostart(enabled)
        if not self.ball_mode:
            if ok:
                self._bubble("开机自启已开启" if enabled else "开机自启已关闭", 1.5)
            else:
                self._bubble("设置开机自启失败…", 1.5)

    # ------------------------------------------------------------------
    # 主循环
    # ------------------------------------------------------------------
    def _tick(self):
        now = time.perf_counter()
        dt = clamp(now - self._last_t, 0.0, 0.04)
        self._last_t = now
        self.t += dt
        if self.ball_mode:
            self.ball_t += dt
            self.update()
            return
        self.since_interact += dt
        self.land_k = max(0.0, self.land_k - dt * 4.0)
        self.grab_cd = max(0.0, self.grab_cd - dt)
        if self._react_t > 0:
            self._react_t = max(0.0, self._react_t - dt)

        if self.t >= self._next_blink:
            self._blink_until = self.t + 0.11
            self._next_blink = self.t + random.uniform(2.4, 6.0)

        if self.state == DRAG:
            pass
        elif self.state == PHASE:
            self._step_phase(dt)
        elif self.manual:
            self._step_manual(dt)
        else:
            self._step_motion(dt)
            self._step_autonomy(dt)

        self._update_effects(dt)
        self._sync_window()
        self.update()

    # ------------------------------------------------------------------
    # 位移 / 物理
    # ------------------------------------------------------------------
    def _step_motion(self, dt: float):
        if self.state == IDLE:
            if not self._refresh_ground():
                self._start_fall()
                return
            self.grounded = True
        elif self.state == WALK:
            self._step_walk(dt)
        elif self.state == SLEEP:
            if not self._refresh_ground():
                self._wake(quiet=True)
                self._start_fall()
        elif self.state == CLIMB:
            self._step_climb(dt)
        elif self.state == FALL:
            self._step_fall(dt)

    def _support_surface_y(self) -> float:
        if self.support is None:
            return self.floor_y
        return (
            self.support.rect.top()
            if self.support_edge == "top"
            else self.support.rect.bottom()
        )

    def _refresh_ground(self) -> bool:
        """检查脚下的支撑还在不在；在的话把脚贴到表面上（跟着窗口一起动）。"""
        if self.support is None:
            if abs(self.pos.y() - self.floor_y) > 3.0:
                return False
            if not (self.desk.left() <= self.pos.x() <= self.desk.right()):
                return False
            self.pos.setY(self.floor_y)
            return True

        w = self._find_platform(self.support.hwnd)
        if w is None:
            return False
        r = w.rect
        y = r.top() if self.support_edge == "top" else r.bottom()
        if not (r.left() - 4 <= self.pos.x() <= r.right() + 4):
            return False
        if not self._h_visible(w, self.pos.x(), y):
            return False
        self.pos.setY(y)
        self.support = w
        return True

    def _step_walk(self, dt: float):
        self.walk_t -= dt
        if self.walk_t <= 0:
            self.state = IDLE
            self.grounded = True
            self.next_think = random.uniform(1.2, 3.0)
            return

        if not self._refresh_ground():
            self._start_fall()
            return

        nx = self.pos.x() + self.walk_dir * WALK_SPEED * dt

        lo, hi = self.desk.left() + 22, self.desk.right() - 22
        if nx < lo or nx > hi:
            self.walk_dir *= -1
            self.facing = self.walk_dir
            return

        wall = self._wall_ahead(nx)
        if wall is not None:
            inside = self.support is not None and self.support_edge == "bottom"
            self._attach_wall(wall[0], wall[1], inside=inside)
            return

        if self.support is not None:
            r = self.support.rect
            if not (r.left() - 0.5 <= nx <= r.right() + 0.5):
                self._handle_ledge()
                return
            if not self._h_visible(self.support, nx, self._support_surface_y()):
                self.walk_dir *= -1
                self.facing = self.walk_dir
                return

        self.pos.setX(nx)
        self.pos.setY(self._support_surface_y())

    def _handle_ledge(self):
        target = self._jump_target(self.walk_dir)
        if target is not None:
            gap, _w = target
            self.state = FALL
            self.support = None
            self.grounded = False
            self.vel = QPointF(
                self.walk_dir * clamp((gap + 50.0) / 0.62, 150.0, 430.0),
                -740.0,
            )
            self.grab_cd = 0.3
            self._bubble("跳!", 0.8)
            return

        # 走到窗口边缘就自然掉下去，不要像撞到空气墙一样原地掉头
        self._start_fall(self.walk_dir * 60.0, 0.0, grab_delay=0.8)

    def _step_fall(self, dt: float):
        self.grounded = False
        self.vel.setY(min(MAX_FALL, self.vel.y() + GRAVITY * dt))
        prev_x = self.pos.x()
        prev_y = self.pos.y()
        self.pos += self.vel * dt

        lo, hi = self.desk.left() + 16, self.desk.right() - 16
        if self.pos.x() < lo:
            self.pos.setX(lo)
            self.vel.setX(abs(self.vel.x()) * 0.4)
        elif self.pos.x() > hi:
            self.pos.setX(hi)
            self.vel.setX(-abs(self.vel.x()) * 0.4)

        # 蹬墙跳：飞向对面墙的途中，穿过目标位置就直接吸附
        if self._walljump_to is not None:
            hwnd, side, inside = self._walljump_to
            w = self._find_platform(hwnd)
            if w is None or self.t > self._walljump_until:
                self._walljump_to = None
            else:
                r = w.rect
                wall_x = r.left() if side < 0 else r.right()
                if side < 0:
                    gx = wall_x + WALL_GAP if inside else wall_x - WALL_GAP
                else:
                    gx = wall_x - WALL_GAP if inside else wall_x + WALL_GAP
                crossed = (prev_x - gx) * (self.pos.x() - gx) <= 0
                if (crossed
                        and r.top() + 12 <= self.pos.y() <= r.bottom() - 2
                        and self._v_visible(w, wall_x, self.pos.y())):
                    self._walljump_to = None
                    self._attach_wall(w, side, inside)
                    return

        if self.grab_cd <= 0.0:
            wall = self._wall_near()
            if wall is not None:
                self._attach_wall(*wall)
                return

        # 顶边和下边缘都能站；落下时优先落在更高的那条边上
        best = None
        for w in self.platforms:
            r = w.rect
            if not (r.left() + 4 <= self.pos.x() <= r.right() - 4):
                continue
            if prev_y <= r.top() <= self.pos.y() and self._h_visible(w, self.pos.x(), r.top()):
                if best is None or r.top() < best[0]:
                    best = (r.top(), w, "top")
            if prev_y <= r.bottom() <= self.pos.y() and self._h_visible(w, self.pos.x(), r.bottom()):
                if best is None or r.bottom() < best[0]:
                    best = (r.bottom(), w, "bottom")
        if best is not None:
            self._land(best[0], best[1], self.vel.y(), best[2])
            return

        if self.pos.y() >= self.floor_y:
            self._land(self.floor_y, None, self.vel.y())

    def _step_climb(self, dt: float):
        self.grounded = False
        w = self._find_platform(self.climb_wall.hwnd) if self.climb_wall else None
        if w is None:
            self._start_fall()
            return
        r = w.rect
        if self.climb_side < 0:
            if self.climb_inside:
                self.pos.setX(r.left() + WALL_GAP)
                self.facing = -1
            else:
                self.pos.setX(r.left() - WALL_GAP)
                self.facing = 1
        else:
            if self.climb_inside:
                self.pos.setX(r.right() - WALL_GAP)
                self.facing = 1
            else:
                self.pos.setX(r.right() + WALL_GAP)
                self.facing = -1

        direction = self._climb_dir if self.manual else 1
        speed = CLIMB_SPEED
        if not self.manual:
            # 自动攀爬时轻微一顿一顿地爬，更像真的在爬
            speed *= 0.72 + 0.28 * (0.5 + 0.5 * math.sin(self.t * 7.0))
        elif self._shift_held():
            speed *= 1.45

        wall_x = r.left() if self.climb_side < 0 else r.right()
        if not self._wall_x_ok(wall_x):
            self._start_fall(grab_delay=0.5)
            return
        if not self._v_visible(w, wall_x, self.pos.y()):
            self._start_fall(grab_delay=0.5)
            return

        if direction:
            new_y = self.pos.y() - speed * direction * dt
            if not self._v_visible(w, wall_x, new_y):
                self._start_fall(grab_delay=0.5)
                return
            self.pos.setY(new_y)

        if direction > 0 and self.pos.y() <= r.top() + 2:
            self._mount(r)
        elif direction < 0 and self.pos.y() >= r.bottom() - 4:
            self._drop_from_wall()

    def _drop_from_wall(self):
        self.state = FALL
        self.support = None
        self.climb_wall = None
        self.climb_inside = False
        self.vel = QPointF(0.0, 0.0)
        self.grab_cd = 0.7
        self.jumps_used = 0
        self._walljump_to = None

    def _mount(self, r: QRectF):
        x = clamp(self.pos.x(), r.left() + 22, r.right() - 22)
        self.pos = QPointF(x, r.top() - 7)
        self.vel = QPointF(0.0, 0.0)
        self.state = FALL
        self.support = None
        self.climb_wall = None
        self.climb_inside = False
        self.grab_cd = 0.5
        self.jumps_used = 0
        self._walljump_to = None
        self._bubble("嘿咻~", 1.0)

    def _land(self, y: float, w: WindowInfo | None, impact: float, edge: str = "top"):
        self.pos.setY(y)
        self.vel = QPointF(0.0, 0.0)
        self.state = IDLE
        self.support = w
        self.support_edge = edge
        self.grounded = True
        self.jumps_used = 0
        self._walljump_to = None
        self.land_k = clamp(abs(impact) / 850.0, 0.25, 1.0)
        self.next_think = random.uniform(1.2, 2.6)
        if abs(impact) > 1000:
            for _ in range(3):
                self._spawn_spark(self.pos.x(), self.pos.y(), 1, dust=True)

    def _start_fall(self, vx: float = 0.0, vy: float = 0.0, grab_delay: float = 0.18):
        self.state = FALL
        self.support = None
        self.grounded = False
        self.vel = QPointF(vx, vy)
        self.grab_cd = max(self.grab_cd, grab_delay)

    # ------------------------------------------------------------------
    # 碰撞探测
    # ------------------------------------------------------------------
    def _wall_ahead(self, nx: float):
        for w in self.platforms:
            r = w.rect
            if r.top() < self.pos.y() - 6 and r.bottom() >= self.pos.y() - 2:
                if (abs(nx - r.left()) <= 10 and self._wall_x_ok(r.left())
                        and self._v_visible(w, r.left(), self.pos.y())
                        and self._v_visible(w, r.left(), self.pos.y() - 10.0)):
                    return (w, -1)
                if (abs(nx - r.right()) <= 10 and self._wall_x_ok(r.right())
                        and self._v_visible(w, r.right(), self.pos.y())
                        and self._v_visible(w, r.right(), self.pos.y() - 10.0)):
                    return (w, 1)
        return None

    def _wall_near(self):
        for w in self.platforms:
            r = w.rect
            if not (r.top() + 12 <= self.pos.y() <= r.bottom() - 2):
                continue
            for side in (-1, 1):
                wall_x = r.left() if side < 0 else r.right()
                if not self._wall_x_ok(wall_x):
                    continue
                if not self._v_visible(w, wall_x, self.pos.y()):
                    continue
                if not self._v_visible(w, wall_x, self.pos.y() - 10.0):
                    continue
                for inside in (False, True):
                    if side < 0:
                        px = wall_x + WALL_GAP if inside else wall_x - WALL_GAP
                    else:
                        px = wall_x - WALL_GAP if inside else wall_x + WALL_GAP
                    if abs(self.pos.x() - px) <= GRAB_TOL:
                        return (w, side, inside)
        return None

    def _attach_wall(self, w: WindowInfo, side: int, inside: bool = False):
        r = w.rect
        self.state = CLIMB
        self.climb_wall = w
        self.climb_side = side
        self.climb_inside = inside
        self.support = None
        self.grounded = False
        self.vel = QPointF(0.0, 0.0)
        self.jumps_used = 0
        self._walljump_to = None
        if side < 0:
            self.pos.setX(r.left() + WALL_GAP if inside else r.left() - WALL_GAP)
            self.facing = -1 if inside else 1
        else:
            self.pos.setX(r.right() - WALL_GAP if inside else r.right() + WALL_GAP)
            self.facing = 1 if inside else -1
        self.pos.setY(clamp(self.pos.y(), r.top() + 14, r.bottom() - 4))
        self._bubble(random.choice(["嘿咻", "爬爬", "抓住啦"]), 1.1)

    def _jump_target(self, direction: int):
        best = None
        for w in self.platforms:
            r = w.rect
            if abs(r.top() - self.pos.y()) > 90:
                continue
            if direction > 0:
                gap = r.left() - self.pos.x()
            else:
                gap = self.pos.x() - r.right()
            if 0 < gap < 170:
                land_x = r.left() + 26 if direction > 0 else r.right() - 26
                if not self._h_visible(w, land_x, r.top()):
                    continue
                if best is None or gap < best[0]:
                    best = (gap, w)
        return best

    # ------------------------------------------------------------------
    # 自主行为
    # ------------------------------------------------------------------
    def _step_autonomy(self, dt: float):
        if self.state == IDLE:
            if self.since_interact > 80.0:
                self._go_sleep()
                return
            self.next_think -= dt
            if self.next_think <= 0:
                self._decide()

    def _decide(self):
        self.next_think = random.uniform(2.2, 5.4)
        roll = random.random()

        if self.support is None:
            if roll < 0.18:
                ledge = self._bottom_ledge_above()
                if ledge is not None:
                    self._hop_to_bottom_ledge(ledge)
                    return
            if roll < 0.34:
                leap = self._wall_leap()
                if leap is not None:
                    self._do_leap(leap)
                    return
            if roll < 0.64:
                self._start_walk(random.choice((-1, 1)), random.uniform(1.4, 3.2))
                return
            if roll < 0.74:
                self._do_jump()
                return
            self._look_around()
            return

        if roll < 0.08 and self._phase_candidates():
            self._try_phase()
            return
        if roll < 0.60:
            r = self.support.rect
            d = 1 if (self.pos.x() - r.left()) < (r.right() - self.pos.x()) else -1
            if random.random() < 0.35:
                d = -d
            self._start_walk(d, random.uniform(1.2, 2.8))
            return
        if roll < 0.72:
            self._do_jump()
            return
        self._look_around()

    def _start_walk(self, direction: int, duration: float):
        self.state = WALK
        self.walk_dir = 1 if direction >= 0 else -1
        self.facing = self.walk_dir
        self.walk_t = duration
        self.grounded = True

    def _look_around(self):
        self.facing *= -1
        if random.random() < 0.35:
            self._bubble(random.choice(THOUGHTS), random.uniform(1.3, 2.2))

    def _bottom_ledge_above(self):
        """找一找头顶够得着的窗口下边缘。"""
        best = None
        for w in self.platforms:
            r = w.rect
            rise = self.pos.y() - r.bottom()
            if not (12.0 < rise <= 118.0):
                continue
            if not (r.left() + 18 <= self.pos.x() <= r.right() - 18):
                continue
            if not self._h_visible(w, self.pos.x(), r.bottom()):
                continue
            if best is None or rise < best[0]:
                best = (rise, w)
        return best

    def _hop_to_bottom_ledge(self, info):
        rise, _w = info
        self.state = FALL
        self.support = None
        self.grounded = False
        self.vel = QPointF(0.0, -math.sqrt(2.0 * GRAVITY * (rise + 24.0)))
        self.grab_cd = 0.3
        self._bubble("上去!", 0.9)

    def _do_jump(self):
        if self.state not in (IDLE, WALK, SLEEP):
            return
        self._wake(quiet=True)
        self.state = FALL
        self.support = None
        self.grounded = False
        self.vel = QPointF(0.0, -740.0)
        self.grab_cd = 0.3
        self.jumps_used = 1
        self._walljump_to = None
        self._bubble("跳!", 0.8)

    def _go_sleep(self):
        self.state = SLEEP
        self.vel = QPointF(0.0, 0.0)
        self._bubble("呼…", 2.2)

    def _wake(self, quiet: bool = False):
        if self.state == SLEEP:
            self.state = IDLE
            self.next_think = random.uniform(1.2, 2.4)
            self.since_interact = 0.0
            if not quiet:
                self._bubble("唔…", 1.4)

    # ------------------------------------------------------------------
    # 扑墙 / 攀爬 / 穿墙
    # ------------------------------------------------------------------
    def _wall_leap(self):
        best = None
        feet = self.pos.y()
        for w in self.platforms:
            r = w.rect
            if r.bottom() > feet + 2:
                continue
            if r.top() > feet - 30:
                continue
            for side, wx in ((-1, r.left()), (1, r.right())):
                dx = wx - self.pos.x()
                if not self._wall_x_ok(wx):
                    continue
                if not (26 <= abs(dx) <= 175):
                    continue
                rise = feet - r.bottom()
                if rise > 320:
                    continue
                if not self._v_visible(w, wx, r.bottom() - 4):
                    continue
                score = abs(dx) + rise * 0.6
                if best is None or score < best[0]:
                    # 让它在升到窗底高度的那一瞬间正好贴到墙边，方便抓墙
                    t_up = 0.34
                    grab_x = wx - WALL_GAP if side < 0 else wx + WALL_GAP
                    vx = clamp((grab_x - self.pos.x()) / t_up, -620.0, 620.0)
                    vy = -(rise + 0.5 * GRAVITY * t_up * t_up) / t_up
                    best = (score, w, side, vx, vy)
        return best

    def _do_leap(self, info):
        _score, _w, _side, vx, vy = info
        self.state = FALL
        self.support = None
        self.grounded = False
        self.vel = QPointF(vx, vy)
        self.grab_cd = 0.0
        self.facing = 1 if vx > 0 else -1
        self._bubble("嘿!", 0.9)

    def _phase_candidates(self):
        out = []
        for w in self.platforms:
            r = w.rect
            if r.width() < 160 or r.height() < 90:
                continue
            if self.pos.y() <= r.bottom() - 3:
                continue
            if r.bottom() - self.pos.y() > 420:
                continue
            cx = clamp(self.pos.x(), r.left() + 40, r.right() - 40)
            if abs(cx - self.pos.x()) > 240:
                continue
            if not self._h_visible(w, cx, r.top()):
                continue
            dist = abs(cx - self.pos.x()) + (r.bottom() - self.pos.y()) * 0.35
            out.append((dist, w, cx))
        out.sort(key=lambda x: x[0])
        return out

    def _try_phase(self) -> bool:
        cands = self._phase_candidates()
        if not cands:
            self._bubble("够不着…", 1.4)
            return False
        _dist, w, cx = cands[0]
        r = w.rect
        entry = QPointF(cx, min(r.bottom() + 3.0, self.floor_y - 2.0))
        self._phase = {
            "hwnd": w.hwnd,
            "start": QPointF(self.pos),
            "entry": entry,
            "exit": QPointF(cx, r.top()),
            "t": 0.0,
            "spark_t": 0.0,
        }
        self.state = PHASE
        self.support = None
        self.grounded = False
        self.vel = QPointF(0.0, 0.0)
        self._set_z_below(w.hwnd)
        self._bubble("穿过去…", 1.6)
        return True

    def _step_phase(self, dt: float):
        ph = self._phase
        if not ph:
            self._exit_phase()
            return
        if ph.get("kind") == "toggle":
            self._step_phase_toggle(dt)
            return
        ph["t"] += dt
        t = ph["t"]

        if self._find_platform(ph["hwnd"]) is None and t > 0.25:
            self._exit_phase()
            self._start_fall()
            return

        if t < 0.7:
            k = smooth(t / 0.7)
            self.pos = lerp_pt(ph["start"], ph["entry"], k)
            self._phase_alpha = 1.0 - 0.35 * k
        elif t < 1.7:
            k = smooth((t - 0.7) / 1.0)
            self.pos = lerp_pt(ph["entry"], ph["exit"], k)
            self._phase_alpha = 0.5
            ph["spark_t"] += dt
            if ph["spark_t"] > 0.16:
                ph["spark_t"] = 0.0
                self._spawn_spark(self.pos.x(), self.pos.y() - 40.0, 1)
        else:
            self._finish_phase()

    def _step_phase_toggle(self, dt: float):
        ph = self._phase
        if not ph:
            self._exit_phase()
            return
        ph["t"] += dt
        t = ph["t"]

        if self._find_platform(ph["hwnd"]) is None:
            self._exit_phase()
            self._start_fall()
            return

        k = smooth(t / max(0.18, ph["dur"]))
        self.pos = lerp_pt(ph["start"], ph["target"], k)
        self._phase_alpha = 0.7
        if k >= 0.5:
            self.facing = int(ph["facing"])

        if t >= ph["dur"]:
            w = self._find_platform(ph["hwnd"])
            side = int(ph["side"])
            inside = bool(ph["new_inside"])
            self._phase = {}
            self._phase_alpha = 1.0
            if w is None:
                self.state = FALL
                self.support = None
                self.grounded = False
                return
            r = w.rect
            self.state = CLIMB
            self.climb_wall = w
            self.climb_side = side
            self.climb_inside = inside
            self.support = None
            self.grounded = False
            self.facing = int(ph["facing"])
            if side < 0:
                x = r.left() + WALL_GAP if inside else r.left() - WALL_GAP
            else:
                x = r.right() - WALL_GAP if inside else r.right() + WALL_GAP
            self.pos.setX(x)
            self.pos.setY(clamp(self.pos.y(), r.top() + 14, r.bottom() - 4))
            self._spawn_spark(self.pos.x(), self.pos.y() - 40.0, 4)
            self._bubble("进来啦" if inside else "出来啦", 1.0)

    def _finish_phase(self):
        hwnd = self._phase.get("hwnd")
        w = self._find_platform(hwnd) if hwnd else None
        self._restore_topmost()
        self._phase = {}
        self._phase_alpha = 1.0
        if w is None:
            self.state = FALL
            self.support = None
            return
        cx = clamp(self.pos.x(), w.rect.left() + 22, w.rect.right() - 22)
        if not self._h_visible(w, cx, w.rect.top()):
            self.state = FALL
            self.support = None
            return
        self.pos.setX(cx)
        self.pos.setY(w.rect.top())
        self.state = IDLE
        self.support = w
        self.support_edge = "top"
        self.grounded = True
        self.jumps_used = 0
        self._walljump_to = None
        self.land_k = 0.45
        self.next_think = random.uniform(1.6, 3.0)
        self._spawn_spark(self.pos.x(), self.pos.y() - 70.0, 6)
        self._bubble("咻~", 1.2)

    def _exit_phase(self):
        self._restore_topmost()
        self._phase = {}
        self._phase_alpha = 1.0
        self.state = IDLE
        self.grounded = True
        self.jumps_used = 0
        self._walljump_to = None

    def _set_z_below(self, hwnd: int):
        try:
            user32.SetWindowPos(
                wt.HWND(int(self.winId())), wt.HWND(hwnd),
                0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
            )
        except Exception:
            pass

    def _restore_topmost(self):
        try:
            user32.SetWindowPos(
                wt.HWND(int(self.winId())), wt.HWND(-1),
                0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
            )
        except Exception:
            pass

    # ------------------------------------------------------------------
    # 鼠标交互
    # ------------------------------------------------------------------
    def mousePressEvent(self, event):
        if self.ball_mode:
            if event.button() == Qt.RightButton:
                self._show_menu(event.globalPosition().toPoint())
                return
            if event.button() == Qt.LeftButton:
                self.dragging_ball = True
                self._ball_drag_off = event.position()
                self.setCursor(Qt.ClosedHandCursor)
            return
        if event.button() == Qt.RightButton:
            if self.state == PHASE:
                self._exit_phase()
            self._show_menu(event.globalPosition().toPoint())
            return
        if event.button() != Qt.LeftButton:
            return

        self.since_interact = 0.0
        self._wake(quiet=False)
        if self.state == PHASE:
            self._exit_phase()
        self.state = DRAG
        self.support = None
        self.grounded = False
        self.climb_wall = None
        self.vel = QPointF(0.0, 0.0)
        self.jumps_used = 0
        self._walljump_to = None
        self.setCursor(Qt.ClosedHandCursor)
        self._press_t = time.perf_counter()
        self._press_global = event.globalPosition()
        self._grab_off = self._press_global - self.pos
        self._drag_samples = [(self._press_t, QPointF(self._press_global))]

    def mouseMoveEvent(self, event):
        if self.ball_mode:
            if self.dragging_ball and (event.buttons() & Qt.LeftButton):
                tl = event.globalPosition() - self._ball_drag_off
                self.move(int(round(tl.x())), int(round(tl.y())))
                self.ball_center = QPointF(tl.x() + BALL_CX, tl.y() + BALL_CY)
            return
        if self.state != DRAG or not (event.buttons() & Qt.LeftButton):
            return
        self.since_interact = 0.0
        g = event.globalPosition()
        target = g - self._grab_off

        target.setX(clamp(target.x(), self.desk.left() + 22, self.desk.right() - 22))
        target.setY(clamp(target.y(), self.desk.top() + 34, self.floor_y))
        self.pos = target
        now = time.perf_counter()
        self._drag_samples.append((now, QPointF(g)))
        while len(self._drag_samples) > 8:
            self._drag_samples.pop(0)
        self._sync_window()

    def mouseReleaseEvent(self, event):
        if self.ball_mode:
            if event.button() == Qt.LeftButton and self.dragging_ball:
                self.dragging_ball = False
                self.setCursor(Qt.OpenHandCursor)
                self._place_ball_window()
                self._save_ball_pos()
            return
        if event.button() != Qt.LeftButton or self.state != DRAG:
            return
        self.setCursor(Qt.OpenHandCursor)
        self.since_interact = 0.0

        now = time.perf_counter()
        duration = now - self._press_t
        moved = (event.globalPosition() - self._press_global).manhattanLength()

        if moved < 7 and duration < 0.35:
            self.state = IDLE
            self._poke()
            return

        vel = QPointF(0.0, 0.0)
        samples = [s for s in self._drag_samples if now - s[0] <= 0.18]
        if len(samples) >= 2:
            t0, p0 = samples[0]
            t1, p1 = samples[-1]
            dt = max(0.02, t1 - t0)
            vel = QPointF((p1.x() - p0.x()) / dt, (p1.y() - p0.y()) / dt)
        vel.setX(clamp(vel.x(), -1500.0, 1500.0))
        vel.setY(clamp(vel.y(), -1300.0, 1600.0))

        # 松手时贴着窗口侧面 → 直接抓住
        wall = self._wall_near()
        if wall is not None:
            self._attach_wall(*wall)
            return

        self.state = FALL
        self.support = None
        self.grounded = False
        self.vel = vel
        self.grab_cd = 0.0

    def mouseDoubleClickEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        self.since_interact = 0.0
        self._wake(quiet=True)
        if self.state == DRAG:
            return
        leap = self._wall_leap()
        if leap is not None:
            self._do_leap(leap)
        else:
            self._do_jump()

    def enterEvent(self, event):
        if self.state != DRAG:
            self.setCursor(Qt.OpenHandCursor)

    def _poke(self):
        self.since_interact = 0.0
        self._react_t = 0.45
        for _ in range(2):
            self._spawn_heart(self.pos.x(), self.pos.y() - 72.0)
        self._bubble(random.choice(["喵~", "咕噜", "别戳啦~", "嘿嘿"]), 1.3)

    def _show_menu(self, global_pos: QPoint):
        if not self.ball_mode:
            self.since_interact = 0.0
            self._wake(quiet=False)
        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu{background:#2c2b2a;color:#f2ede6;border:1px solid #4b453f;"
            "border-radius:8px;padding:5px;font-size:12px;}"
            "QMenu::item{padding:6px 22px;border-radius:5px;}"
            "QMenu::item:selected{background:#4a423a;}"
            "QMenu::item:disabled{color:#7a736b;}"
            "QMenu::separator{height:1px;background:#4b453f;margin:4px 8px;}"
        )

        if self.ball_mode:
            act_summon = menu.addAction("召唤小猫")
            menu.addSeparator()
            auto_on = autostart_enabled()
            act_auto = menu.addAction(
                "开机自启动：已开启" if auto_on else "开机自启动：已关闭"
            )
            menu.addSeparator()
            act_quit = menu.addAction("退出")
            chosen = menu.exec(global_pos)
            menu.deleteLater()
            if chosen == act_summon:
                self._summon_from_ball()
            elif chosen == act_auto:
                self._toggle_autostart()
            elif chosen == act_quit:
                QApplication.quit()
            return

        act_ball = menu.addAction("收回精灵球")
        menu.addSeparator()
        act_manual = menu.addAction(
            "退出键盘操控（Esc）" if self.manual else "键盘操控（WASD / 方向键）"
        )
        menu.addSeparator()
        act_jump = menu.addAction("跳一下")
        leap = self._wall_leap()
        act_climb = menu.addAction("扑向附近的窗口")
        act_climb.setEnabled(leap is not None)
        act_phase = menu.addAction("穿墙（从窗口里钻出来）")
        act_phase.setEnabled(bool(self._phase_candidates()))
        menu.addSeparator()
        act_sleep = menu.addAction("去睡觉" if self.state != SLEEP else "叫醒它")
        act_home = menu.addAction("回到任务栏")
        menu.addSeparator()
        act_quit = menu.addAction("退出")

        chosen = menu.exec(global_pos)
        menu.deleteLater()
        if chosen is None:
            return
        if chosen == act_ball:
            self._recall_ball()
        elif chosen == act_manual:
            self._toggle_manual()
        elif chosen == act_jump:
            self._do_jump()
        elif chosen == act_climb and leap is not None:
            self._do_leap(leap)
        elif chosen == act_phase:
            self._try_phase()
        elif chosen == act_sleep:
            if self.state == SLEEP:
                self._wake(quiet=False)
            else:
                self._go_sleep()
        elif chosen == act_home:
            self._restore_topmost()
            self.pos = QPointF(self.desk.center().x(), self.floor_y - 180.0)
            self.state = FALL
            self.support = None
            self.grounded = False
            self.vel = QPointF(0.0, 200.0)
            self.grab_cd = 0.2
        elif chosen == act_quit:
            QApplication.quit()

    # ------------------------------------------------------------------
    # 键盘操控模式
    # ------------------------------------------------------------------
    def _toggle_manual(self):
        if self.manual:
            self._exit_manual()
        else:
            self._enter_manual()

    def _enter_manual(self):
        if self.manual:
            return
        if not self._install_hook():
            self._bubble("键盘操控启动失败…", 1.8)
            return
        self.manual = True
        self._keys.clear()
        self._last_tap.clear()
        self._climb_dir = 1
        self._wake(quiet=True)
        self.since_interact = 0.0
        if self.state == PHASE:
            self._exit_phase()
        self._bubble("", 0.1)

    def _exit_manual(self):
        if not self.manual:
            return
        self._uninstall_hook()
        self.manual = False
        self._keys.clear()
        self._last_tap.clear()
        self._climb_dir = 1
        self.since_interact = 0.0
        self.next_think = random.uniform(1.5, 2.5)
        self._bubble("退出操控", 1.2)

    def _install_hook(self) -> bool:
        if self._hook:
            return True

        def _callback(n_code, w_param, l_param):
            return self._on_hook(n_code, w_param, l_param)

        try:
            self._hook_proc = HOOKPROC(_callback)
            self._hook = user32.SetWindowsHookExW(
                WH_KEYBOARD_LL, self._hook_proc, None, 0
            )
        except Exception:
            self._hook = None
        return bool(self._hook)

    def _uninstall_hook(self):
        if self._hook:
            try:
                user32.UnhookWindowsHookEx(self._hook)
            except Exception:
                pass
        self._hook = None
        self._hook_proc = None

    def _on_hook(self, n_code, w_param, l_param):
        try:
            if n_code == 0:
                kb = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                vk = int(kb.vkCode)
                if vk in (VK_SHIFT, VK_LSHIFT, VK_RSHIFT):
                    # Shift 只用来加速，不拦截它，其他软件仍可正常使用
                    if w_param in (WM_KEYDOWN, WM_SYSKEYDOWN):
                        self._keys.add(vk)
                    elif w_param in (WM_KEYUP, WM_SYSKEYUP):
                        self._keys.discard(vk)
                    return user32.CallNextHookEx(None, n_code, w_param, l_param)
                if vk in MANUAL_KEYS:
                    if w_param in (WM_KEYDOWN, WM_SYSKEYDOWN):
                        if vk not in self._keys:
                            self._keys.add(vk)
                            self._on_manual_key(vk)
                    elif w_param in (WM_KEYUP, WM_SYSKEYUP):
                        self._keys.discard(vk)
                    return 1
        except Exception:
            pass
        return user32.CallNextHookEx(None, n_code, w_param, l_param)

    def _on_manual_key(self, vk: int):
        self.since_interact = 0.0
        now = time.perf_counter()
        if vk in (VK_LEFT, VK_A, VK_RIGHT, VK_D, VK_DOWN, VK_S):
            if vk in (VK_LEFT, VK_A):
                key = VK_LEFT
            elif vk in (VK_RIGHT, VK_D):
                key = VK_RIGHT
            else:
                key = VK_DOWN
            last = self._last_tap.get(key, 0.0)
            self._last_tap[key] = now
            if now - last <= 0.34:
                self._last_tap[key] = 0.0
                if key == VK_DOWN:
                    self._manual_drop_double()
                else:
                    self._manual_toggle_border(key)
                return
        if vk == VK_ESCAPE:
            QTimer.singleShot(0, self._exit_manual)
        elif vk == VK_SPACE:
            self._manual_jump()
        elif vk == VK_C:
            self._manual_climb_toggle()
        elif vk == VK_F:
            self._manual_phase()

    def _manual_jump(self):
        if self.state == CLIMB:
            direction = 0
            if VK_LEFT in self._keys or VK_A in self._keys:
                direction = -1
            elif VK_RIGHT in self._keys or VK_D in self._keys:
                direction = 1
            if direction:
                self._manual_wall_jump(direction)
            else:
                self._manual_release_jump()
            return
        if self.state == SLEEP:
            self._wake(quiet=True)
        if self.state in (IDLE, WALK):
            self._do_jump()
            return
        if self.state == FALL and self.jumps_used < 2:
            # 二段跳
            self.jumps_used = 2
            self.vel.setY(-700.0)
            self._bubble("二段跳!", 0.9)
            self._spawn_spark(self.pos.x(), self.pos.y(), 5)

    def _manual_release_jump(self):
        """爬墙时不按方向跳：原地松手起跳，自动抓墙暂停，按 C 可重新抓住。"""
        if self.state != CLIMB:
            return
        self.state = FALL
        self.support = None
        self.climb_wall = None
        self.climb_inside = False
        self.vel = QPointF(0.0, -760.0)
        self.grab_cd = 1.0
        self.jumps_used = 1
        self._walljump_to = None
        self._bubble("跳!", 0.8)
        self._spawn_spark(self.pos.x(), self.pos.y(), 3)

    def _manual_wall_jump(self, direction: int):
        if self.state != CLIMB or self.climb_wall is None or not direction:
            return
        w = self._find_platform(self.climb_wall.hwnd)
        if w is None:
            return
        r = w.rect
        side = self.climb_side

        toward_other = (side < 0 and direction > 0) or (side > 0 and direction < 0)
        target_x = None
        if toward_other:
            if side < 0:
                target_x = r.right() - WALL_GAP if self.climb_inside else r.right() + WALL_GAP
            else:
                target_x = r.left() + WALL_GAP if self.climb_inside else r.left() - WALL_GAP

        if target_x is not None:
            vx = clamp((target_x - self.pos.x()) / 0.62, -1300.0, 1300.0)
            self._walljump_to = (w.hwnd, 1 if direction > 0 else -1, self.climb_inside)
            self._walljump_until = self.t + 1.3
        else:
            vx = direction * 480.0
            self._walljump_to = None

        self.state = FALL
        self.support = None
        self.climb_wall = None
        self.climb_inside = False
        self.vel = QPointF(vx, -730.0)
        self.grab_cd = 0.3
        self.jumps_used = 1
        self.facing = 1 if vx > 0 else -1
        self._bubble("飞跃!", 0.9)
        self._spawn_spark(self.pos.x(), self.pos.y(), 4)

    def _manual_drop_double(self):
        if self.state == CLIMB:
            self._drop_from_wall()
            self._bubble("松手~", 0.8)
            return
        if self.state not in (IDLE, WALK, SLEEP) or self.support is None:
            return
        self._wake(quiet=True)
        # 往下挪一点点，才会掉进窗口内部而不是原地重新落回同一条边
        self.pos.setY(self.pos.y() + 3.0)
        self.state = FALL
        self.support = None
        self.grounded = False
        self.vel = QPointF(0.0, 160.0)
        self.grab_cd = 0.4
        self._bubble("进去~", 0.9)

    def _manual_toggle_border(self, vk: int):
        if self.state != CLIMB or self.climb_wall is None:
            return
        side = self.climb_side
        w = self._find_platform(self.climb_wall.hwnd)
        if w is None:
            return
        r = w.rect
        wall_x = r.left() if side < 0 else r.right()
        if not self._wall_x_ok(wall_x):
            self._bubble("这边太靠边了…", 1.3)
            return
        if not self._v_visible(w, wall_x, self.pos.y()):
            self._bubble("这边被挡住了…", 1.3)
            return
        new_inside = not self.climb_inside
        if side < 0:
            target_x = r.left() + WALL_GAP if new_inside else r.left() - WALL_GAP
        else:
            target_x = r.right() - WALL_GAP if new_inside else r.right() + WALL_GAP
        # 朝向目标的一侧连按两次才生效
        want = VK_RIGHT if target_x > self.pos.x() else VK_LEFT
        if vk != want:
            return
        facing = 1 if ((side < 0) != new_inside) else -1
        self._phase = {
            "kind": "toggle",
            "hwnd": w.hwnd,
            "start": QPointF(self.pos),
            "target": QPointF(target_x, self.pos.y()),
            "t": 0.0,
            "dur": 0.3,
            "side": side,
            "new_inside": new_inside,
            "facing": facing,
        }
        self.state = PHASE
        self.support = None
        self.grounded = False
        self.vel = QPointF(0.0, 0.0)
        self._bubble("进来~" if new_inside else "出去~", 1.0)

    def _manual_climb_toggle(self):
        if self.state == CLIMB:
            self._drop_from_wall()
            self._bubble("松手~", 0.9)
            return
        if self.state == PHASE:
            return
        wall = self._wall_near()
        if wall is None:
            leap = self._wall_leap()
            if leap is not None:
                self._do_leap(leap)
                return
            self._bubble("附近没有墙…", 1.3)
            return
        self._attach_wall(*wall)

    def _manual_phase(self):
        if self.state not in (IDLE, WALK, SLEEP):
            return
        self._wake(quiet=True)
        self._try_phase()

    def _step_manual(self, dt: float):
        self.since_interact = 0.0
        move_speed = WALK_SPEED * (SPRINT_MULT if self._shift_held() else 1.0)

        if self.state == CLIMB:
            d = 0
            if VK_UP in self._keys or VK_W in self._keys:
                d += 1
            if VK_DOWN in self._keys or VK_S in self._keys:
                d -= 1
            self._climb_dir = d
            self._step_climb(dt)
            return

        if self.state == FALL:
            ax = 0
            if VK_LEFT in self._keys or VK_A in self._keys:
                ax -= 1
            if VK_RIGHT in self._keys or VK_D in self._keys:
                ax += 1
            if ax:
                self.pos.setX(self.pos.x() + ax * move_speed * 0.85 * dt)
            self._step_fall(dt)
            return

        if self.state == SLEEP:
            self._wake(quiet=True)

        if not self._refresh_ground():
            self._start_fall()
            return
        self.grounded = True

        left = VK_LEFT in self._keys or VK_A in self._keys
        right = VK_RIGHT in self._keys or VK_D in self._keys
        if left ^ right:
            direction = -1 if left else 1
            self.facing = direction
            self.state = WALK
            nx = clamp(
                self.pos.x() + direction * move_speed * dt,
                self.desk.left() + 22,
                self.desk.right() - 22,
            )
            wall = self._wall_ahead(nx)
            if wall is not None:
                inside = self.support is not None and self.support_edge == "bottom"
                self._attach_wall(wall[0], wall[1], inside=inside)
                return
            if self.support is not None:
                r = self.support.rect
                if not (r.left() - 0.5 <= nx <= r.right() + 0.5):
                    self._start_fall(direction * 45.0, 0.0, grab_delay=0.8)
                    return
                if not self._h_visible(self.support, nx, self._support_surface_y()):
                    self.state = IDLE
                    return
            self.pos.setX(nx)
            self.pos.setY(self._support_surface_y())
        else:
            self.state = IDLE

    def closeEvent(self, event):
        self._uninstall_hook()
        super().closeEvent(event)

    # ------------------------------------------------------------------
    # 特效
    # ------------------------------------------------------------------
    def _bubble(self, text: str, duration: float = 1.6):
        self._bubble_text = text
        self._bubble_until = self.t + duration

    def _spawn_heart(self, x: float, y: float):
        self.particles.append(Particle(
            x + random.uniform(-10, 10), y + random.uniform(-4, 4),
            random.uniform(-18, 18), random.uniform(-60, -35),
            random.uniform(0.8, 1.3), 1.3, "heart", random.uniform(5, 8),
        ))

    def _spawn_spark(self, x: float, y: float, n: int, dust: bool = False):
        for _ in range(n):
            self.particles.append(Particle(
                x + random.uniform(-14, 14), y + random.uniform(-6, 6),
                random.uniform(-50, 50), random.uniform(-90, 30) if not dust else random.uniform(-30, 30),
                random.uniform(0.4, 0.9), 0.9, "dust" if dust else "spark",
                random.uniform(3, 6),
            ))

    def _update_effects(self, dt: float):
        alive = []
        for pt in self.particles:
            pt.life -= dt
            if pt.life <= 0:
                continue
            pt.x += pt.vx * dt
            pt.y += pt.vy * dt
            if pt.kind == "heart":
                pt.vy -= 30.0 * dt
            elif pt.kind == "spark":
                pt.vy += 260.0 * dt
                pt.vx *= 0.98
            else:
                pt.vy += 400.0 * dt
            alive.append(pt)
        self.particles = alive

    # ------------------------------------------------------------------
    # 渲染
    # ------------------------------------------------------------------
    def _draw_ball(self, p: QPainter):
        bob = 0.0 if self.dragging_ball else math.sin(self.ball_t * 2.2) * 1.4
        cx, cy = BALL_CX, BALL_CY + bob
        r = BALL_R

        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 45))
        p.drawEllipse(QPointF(cx, cy + r + 4.0), r * 0.78, 4.5)

        ball = QPainterPath()
        ball.addEllipse(QPointF(cx, cy), r, r)
        p.save()
        p.setClipPath(ball)

        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#FFF9F0"))
        p.drawRect(QRectF(cx - r, cy, 2.0 * r, r))

        grad = QLinearGradient(0, cy - r, 0, cy)
        grad.setColorAt(0.0, QColor("#FF7A63"))
        grad.setColorAt(1.0, QColor("#D93B2B"))
        p.setBrush(QBrush(grad))
        p.drawRect(QRectF(cx - r, cy - r, 2.0 * r, r))

        p.setBrush(QColor("#262630"))
        p.drawRect(QRectF(cx - r, cy - 3.5, 2.0 * r, 7.0))

        p.setBrush(QColor(255, 255, 255, 80))
        p.drawEllipse(QPointF(cx - r * 0.34, cy - r * 0.42), r * 0.30, r * 0.17)
        p.restore()

        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(OUTLINE, 2.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawEllipse(QPointF(cx, cy), r, r)

        p.setPen(QPen(OUTLINE, 1.6))
        p.setBrush(QColor("#F8F4EB"))
        p.drawEllipse(QPointF(cx, cy), 7.2, 7.2)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#262630"))
        p.drawEllipse(QPointF(cx, cy), 3.5, 3.5)

        p.setBrush(QColor(255, 255, 255, 200))
        p.drawEllipse(QPointF(cx - 3.0, cy - 3.6), 1.2, 1.2)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)

        if self.ball_mode:
            self._draw_ball(p)
            return

        t = self.t
        state = self.state
        squash = self.land_k

        eye = "open"
        if state == SLEEP:
            eye = "sleep"
        elif state == DRAG or state == FALL:
            eye = "wide"
        elif self._react_t > 0:
            eye = "squint"
        elif t < self._blink_until:
            eye = "blink"

        bob = 0.0
        sx, sy = 1.0, 1.0
        rot = 0.0
        if state == WALK:
            bob = -abs(math.sin(t * 9.0)) * 2.2
        elif state == CLIMB:
            bob = math.sin(t * 10.0) * 1.2
        elif state == SLEEP:
            sx, sy = 1.06, 0.92
            bob = 1.5
        elif state == DRAG:
            sx, sy = 0.95, 1.06
        elif state == FALL:
            rot = math.sin(t * 15.0) * 2.5
        elif state == PHASE:
            bob = math.sin(t * 12.0) * 1.0

        if squash > 0:
            sx *= 1.0 + 0.22 * squash
            sy *= 1.0 - 0.22 * squash

        if self.grounded and state in (IDLE, WALK, SLEEP):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 26))
            p.drawEllipse(QPointF(FEET_X, FEET_Y + 3), 34.0, 5.0)

        p.save()
        p.translate(FEET_X, FEET_Y + bob)
        p.scale(self.facing * sx, sy)
        if rot:
            p.rotate(rot)
        p.setOpacity(self._phase_alpha if state == PHASE else 1.0)
        if state == CLIMB or (state == PHASE and self._phase.get("kind") == "toggle"):
            self._draw_climb_cat(p, t, eye)
        else:
            self._draw_cat(p, t, state, eye)
        p.restore()

        if state == SLEEP and not self.manual:
            self._draw_zzz(p)
        if not self.manual:
            self._draw_bubble(p)
        self._draw_particles(p)
        if self.manual:
            self._draw_hud(p)

    # ------------------------------------------------------------------
    # 小猫绘制（原点 = 脚底中心，y 向上为负）
    # ------------------------------------------------------------------
    def _draw_cat(self, p: QPainter, t: float, state: str, eye: str):
        self._draw_tail(p, t, state)
        self._draw_ears(p, t)

        body = self._body_path()

        if state == PHASE:
            glow = QPen(QColor(130, 205, 255, 130), 7.0)
            p.setPen(glow)
            p.setBrush(Qt.NoBrush)
            p.drawPath(body)

        grad = QLinearGradient(0, -66, 0, 2)
        grad.setColorAt(0.0, QColor("#FFFBF4"))
        grad.setColorAt(0.55, QColor("#FFF0DA"))
        grad.setColorAt(1.0, QColor("#FFE2C2"))
        p.setBrush(QBrush(grad))
        p.setPen(QPen(OUTLINE, 2.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(body)

        # 花斑 + 肚皮
        p.save()
        p.setClipPath(body)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(244, 179, 107, 165))
        p.drawEllipse(QRectF(1, -74, 42, 34))
        p.setBrush(QColor(255, 255, 255, 70))
        p.drawEllipse(QRectF(-21, -16, 42, 18))
        p.restore()

        self._draw_face(p, t, eye, state)
        self._draw_limbs(p, t, state)

        if state == DRAG:
            p.setBrush(QColor("#FFFBF4"))
            p.setPen(QPen(OUTLINE, 2.0))
            p.drawEllipse(QPointF(-31, -57), 7.0, 6.0)
            p.drawEllipse(QPointF(31, -57), 7.0, 6.0)
        elif state == FALL:
            p.setBrush(QColor("#FFFBF4"))
            p.setPen(QPen(OUTLINE, 2.0))
            p.drawEllipse(QPointF(-37, -33), 7.0, 7.0)
            p.drawEllipse(QPointF(37, -33), 7.0, 7.0)

    def _body_path(self) -> QPainterPath:
        body = QPainterPath()
        body.moveTo(-36, 1)
        body.cubicTo(-47, -16, -45, -42, -28, -55)
        body.cubicTo(-18, -63, 18, -63, 28, -55)
        body.cubicTo(45, -42, 47, -16, 36, 1)
        body.cubicTo(22, 7, -22, 7, -36, 1)
        body.closeSubpath()
        return body

    def _draw_tail(self, p: QPainter, t: float, state: str):
        sway = math.sin(t * 3.4) * 6.0
        if state == SLEEP:
            sway *= 0.3
        path = QPainterPath()
        path.moveTo(28, -11)
        path.cubicTo(48, -7 + sway * 0.3, 60, -24 + sway, 46, -43 + sway * 0.8)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(OUTLINE, 13.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(path)
        p.setPen(QPen(ORANGE, 7.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(path)

    def _draw_ears(self, p: QPainter, t: float):
        tw = math.sin(t * 2.3) * 1.2
        for mirror, fill in ((-1, ORANGE), (1, QColor("#FFF6E9"))):
            path = QPainterPath()
            path.moveTo(-38 * mirror, -50)
            path.lineTo((-31 + tw * 0.3) * mirror, -84 + tw)
            path.lineTo(-9 * mirror, -59)
            path.closeSubpath()
            p.setBrush(fill)
            p.setPen(QPen(OUTLINE, 2.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPath(path)

            inner = QPainterPath()
            inner.moveTo(-33 * mirror, -55)
            inner.lineTo(-29 * mirror, -76 + tw)
            inner.lineTo(-15 * mirror, -60)
            inner.closeSubpath()
            p.setBrush(QColor(255, 175, 163, 170))
            p.setPen(Qt.NoPen)
            p.drawPath(inner)

    def _draw_face(self, p: QPainter, t: float, eye: str, state: str):
        ex = 13.0
        ey = -41.0

        # 腮红
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 175, 163, 120))
        p.drawEllipse(QPointF(-25, -33), 5.5, 3.4)
        p.drawEllipse(QPointF(25, -33), 5.5, 3.4)

        # 眼睛
        for s in (-1, 1):
            x = ex * s
            if eye == "blink":
                p.setPen(QPen(EYE, 2.3, Qt.SolidLine, Qt.RoundCap))
                p.setBrush(Qt.NoBrush)
                p.drawLine(QPointF(x - 4, ey), QPointF(x + 4, ey))
            elif eye == "sleep":
                path = QPainterPath()
                path.moveTo(x - 5, ey - 1)
                path.quadTo(x, ey + 4, x + 5, ey - 1)
                p.setPen(QPen(EYE, 2.2, Qt.SolidLine, Qt.RoundCap))
                p.setBrush(Qt.NoBrush)
                p.drawPath(path)
            elif eye == "squint":
                path = QPainterPath()
                path.moveTo(x - 5, ey + 2)
                path.quadTo(x, ey - 4, x + 5, ey + 2)
                p.setPen(QPen(EYE, 2.4, Qt.SolidLine, Qt.RoundCap))
                p.setBrush(Qt.NoBrush)
                p.drawPath(path)
            elif eye == "wide":
                p.setPen(QPen(EYE, 1.0))
                p.setBrush(EYE)
                p.drawEllipse(QPointF(x, ey), 5.6, 6.2)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(255, 255, 255))
                p.drawEllipse(QPointF(x + 1.5, ey - 1.8), 1.9, 1.9)
            else:
                p.setPen(QPen(EYE, 1.0))
                p.setBrush(EYE)
                p.drawEllipse(QPointF(x, ey), 4.6, 5.2)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(255, 255, 255))
                p.drawEllipse(QPointF(x + 1.3, ey - 1.6), 1.5, 1.5)

        # 鼻头
        nose = QPainterPath()
        nose.moveTo(-2.6, -35.2)
        nose.lineTo(2.6, -35.2)
        nose.lineTo(0.0, -31.8)
        nose.closeSubpath()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#E68A7A"))
        p.drawPath(nose)

        # 嘴
        mouth = QPainterPath()
        mouth.moveTo(-6, -30)
        mouth.quadTo(-3, -26, 0, -30)
        mouth.quadTo(3, -26, 6, -30)
        p.setPen(QPen(OUTLINE, 1.5, Qt.SolidLine, Qt.RoundCap))
        p.setBrush(Qt.NoBrush)
        p.drawPath(mouth)

        # 胡须
        p.setPen(QPen(QColor(120, 100, 82, 150), 1.1, Qt.SolidLine, Qt.RoundCap))
        for s in (-1, 1):
            for i, yy in enumerate((-37.0, -31.0)):
                p.drawLine(
                    QPointF(28 * s, yy),
                    QPointF((45 - i * 1.5) * s, yy - 3.0 + i * 2.5),
                )

    def _draw_limbs(self, p: QPainter, t: float, state: str):
        swing = math.sin(t * 12.0)
        off_l = -abs(swing) * 2.0 if state == WALK else 0.0
        off_r = -abs(-swing) * 2.0 if state == WALK else 0.0
        p.setBrush(QColor("#FFFBF4"))
        p.setPen(QPen(OUTLINE, 2.1))
        p.drawEllipse(QRectF(-30, -6 + off_l, 21, 10))
        p.drawEllipse(QRectF(9, -6 + off_r, 21, 10))

    # ------------------------------------------------------------------
    # 侧面圆球攀爬：一张侧脸，两团白色小爪扒在窗沿上
    # ------------------------------------------------------------------
    def _draw_climb_cat(self, p: QPainter, t: float, eye: str):
        ph = math.sin(t * 6.5)

        # 尾巴垂在身后左侧
        tail = QPainterPath()
        tail.moveTo(-46, -10)
        tail.cubicTo(-60, -2, -64, 10, -55, 14)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(OUTLINE, 11.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(tail)
        p.setPen(QPen(ORANGE, 6.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(tail)

        # 耳朵（后 → 前）
        back_ear = QPainterPath()
        back_ear.moveTo(-46, -55)
        back_ear.quadTo(-48, -73, -40, -70)
        back_ear.lineTo(-27, -60)
        back_ear.closeSubpath()
        p.setBrush(QColor("#F5E6D0"))
        p.setPen(QPen(OUTLINE, 2.3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(back_ear)

        front_ear = QPainterPath()
        front_ear.moveTo(-23, -62)
        front_ear.quadTo(-19, -83, -11, -79)
        front_ear.lineTo(-3, -65)
        front_ear.closeSubpath()
        p.setBrush(ORANGE)
        p.drawPath(front_ear)

        inner = QPainterPath()
        inner.moveTo(-18, -66)
        inner.quadTo(-16, -76, -12, -72)
        inner.lineTo(-9, -66)
        inner.closeSubpath()
        p.setBrush(QColor(255, 175, 163, 160))
        p.setPen(Qt.NoPen)
        p.drawPath(inner)

        # 圆滚滚的侧面身体
        body = QPainterPath()
        body.addEllipse(QPointF(-20, -34), 39.0, 35.0)

        grad = QLinearGradient(0, -68, 0, 2)
        grad.setColorAt(0.0, QColor("#FFFBF4"))
        grad.setColorAt(0.6, QColor("#FFF0DA"))
        grad.setColorAt(1.0, QColor("#FFE2C2"))
        p.setBrush(QBrush(grad))
        p.setPen(QPen(OUTLINE, 2.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(body)

        p.save()
        p.setClipPath(body)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(244, 179, 107, 165))
        p.drawEllipse(QRectF(-24, -66, 32, 24))
        p.setBrush(QColor(255, 255, 255, 70))
        p.drawEllipse(QRectF(-34, -16, 40, 18))
        p.restore()

        # 侧脸：一只大眼睛
        ex, ey = -4.0, -46.0
        if eye == "blink":
            p.setPen(QPen(EYE, 2.4, Qt.SolidLine, Qt.RoundCap))
            p.setBrush(Qt.NoBrush)
            p.drawLine(QPointF(ex - 5, ey), QPointF(ex + 5, ey))
        else:
            p.setPen(QPen(EYE, 1.0))
            p.setBrush(EYE)
            p.drawEllipse(QPointF(ex, ey), 5.4, 6.0)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255))
            p.drawEllipse(QPointF(ex + 1.7, ey - 2.0), 1.8, 1.8)
            p.setBrush(QColor(255, 255, 255, 170))
            p.drawEllipse(QPointF(ex - 1.6, ey + 1.9), 0.9, 0.9)

        # 侧脸鼻尖、嘴、胡须、腮红
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#E68A7A"))
        p.drawEllipse(QPointF(11.0, -36.0), 3.1, 2.6)

        mouth = QPainterPath()
        mouth.moveTo(10, -31)
        mouth.quadTo(7, -28, 4, -30)
        p.setPen(QPen(OUTLINE, 1.4, Qt.SolidLine, Qt.RoundCap))
        p.setBrush(Qt.NoBrush)
        p.drawPath(mouth)

        p.setPen(QPen(QColor(120, 100, 82, 140), 1.1, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(11, -34), QPointF(20, -32))
        p.drawLine(QPointF(10, -30), QPointF(19, -26))

        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 175, 163, 120))
        p.drawEllipse(QPointF(-27, -30), 5.4, 3.2)

        # 两团白色小爪，高低错开、交替抓握
        for px, py, direction in ((16.5, -47.0, 1.0), (15.5, -16.0, -1.0)):
            y = py + 2.2 * ph * direction
            p.setPen(QPen(OUTLINE, 2.0))
            p.setBrush(QColor("#FFFDF8"))
            p.drawEllipse(QPointF(px, y), 5.8, 5.6)
            p.setPen(QPen(OUTLINE, 1.0, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(px + 2.8, y - 3.4), QPointF(px + 4.3, y - 4.6))
            p.drawLine(QPointF(px + 4.2, y - 0.6), QPointF(px + 5.8, y + 0.1))

    def _draw_hud(self, p: QPainter):
        panel = QRectF(6, 6, WIN_W - 12, 52)
        p.setPen(QPen(QColor(255, 209, 102, 155), 1.1))
        p.setBrush(QColor(32, 29, 26, 205))
        p.drawRoundedRect(panel, 9, 9)
        f = QFont("Microsoft YaHei UI", 6.3)
        p.setFont(f)
        p.setPen(QColor(255, 240, 210))
        p.drawText(
            QRectF(panel.left(), panel.top() + 2, panel.width(), 16),
            Qt.AlignCenter, "AD/←→移动 空格跳/二段 Shift加速",
        )
        p.drawText(
            QRectF(panel.left(), panel.top() + 18, panel.width(), 16),
            Qt.AlignCenter, "WS/↑↓爬墙 空格+方向墙跳 C抓",
        )
        p.drawText(
            QRectF(panel.left(), panel.top() + 34, panel.width(), 16),
            Qt.AlignCenter, "F穿墙 ←←/→→进出 ↓↓落 Esc",
        )

    # ------------------------------------------------------------------
    # 气泡 / zzz / 粒子
    # ------------------------------------------------------------------
    def _draw_bubble(self, p: QPainter):
        if not self._bubble_text or self.t > self._bubble_until:
            return
        text = self._bubble_text
        remain = self._bubble_until - self.t
        alpha = 255 if remain > 0.35 else int(255 * remain / 0.35)

        p.setFont(self._font)
        fm = p.fontMetrics()
        tw = fm.horizontalAdvance(text)
        bw = tw + 20
        bh = 22
        bx = clamp(FEET_X - bw / 2, 4, WIN_W - bw - 4)
        by = FEET_Y - 110

        p.setPen(QPen(QColor(75, 59, 49, min(150, alpha)), 1.2))
        p.setBrush(QColor(255, 253, 248, min(240, alpha)))
        p.drawRoundedRect(QRectF(bx, by, bw, bh), 9, 9)
        tail = QPainterPath()
        tail.moveTo(FEET_X - 5, by + bh - 1)
        tail.lineTo(FEET_X, by + bh + 6)
        tail.lineTo(FEET_X + 5, by + bh - 1)
        tail.closeSubpath()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 253, 248, min(240, alpha)))
        p.drawPath(tail)

        p.setPen(QColor(75, 59, 49, alpha))
        p.drawText(QRectF(bx, by, bw, bh), Qt.AlignCenter, text)

    def _draw_zzz(self, p: QPainter):
        f = QFont("Segoe UI", 9)
        f.setBold(True)
        p.setFont(f)
        for i in range(3):
            ph = (self.t * 0.35 + i / 3.0) % 1.0
            alpha = int(200 * (1.0 - ph))
            size = 8 + int(7 * ph)
            f.setPixelSize(size)
            p.setFont(f)
            p.setPen(QColor(120, 100, 82, alpha))
            x = FEET_X + 24 + ph * 14
            y = FEET_Y - 88 - ph * 26
            p.drawText(QPointF(x, y), "z")

    def _draw_particles(self, p: QPainter):
        if not self.particles:
            return
        ox = self.pos.x() - FEET_X
        oy = self.pos.y() - FEET_Y
        for pt in self.particles:
            a = clamp(pt.life / pt.max_life, 0.0, 1.0)
            x = pt.x - ox
            y = pt.y - oy
            if not (-30 <= x <= WIN_W + 30 and -30 <= y <= WIN_H + 30):
                continue
            if pt.kind == "heart":
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(255, 130, 150, int(210 * a)))
                s = pt.size
                path = QPainterPath()
                path.moveTo(x, y + s * 0.45)
                path.cubicTo(x - s, y - s * 0.3, x - s * 0.45, y - s, x, y - s * 0.35)
                path.cubicTo(x + s * 0.45, y - s, x + s, y - s * 0.3, x, y + s * 0.45)
                p.drawPath(path)
            elif pt.kind == "spark":
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(255, 209, 102, int(230 * a)))
                s = pt.size * 0.8
                path = QPainterPath()
                path.moveTo(x, y - s)
                path.lineTo(x + s * 0.45, y - s * 0.2)
                path.lineTo(x + s, y)
                path.lineTo(x + s * 0.45, y + s * 0.2)
                path.lineTo(x, y + s)
                path.lineTo(x - s * 0.45, y + s * 0.2)
                path.lineTo(x - s, y)
                path.lineTo(x - s * 0.45, y - s * 0.2)
                path.closeSubpath()
                p.drawPath(path)
            else:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(160, 150, 140, int(90 * a)))
                p.drawEllipse(QPointF(x, y), pt.size, pt.size)

    # ------------------------------------------------------------------
    # 命中测试：透明的区域不挡鼠标
    # ------------------------------------------------------------------
    def _hit_test(self, local: QPointF) -> bool:
        if self.ball_mode:
            dx = (local.x() - BALL_CX) / (BALL_R + 5.0)
            dy = (local.y() - BALL_CY) / (BALL_R + 5.0)
            return dx * dx + dy * dy <= 1.0
        if self.state == CLIMB:
            dx = (local.x() - (FEET_X - 31.0)) / 58.0
            dy = (local.y() - (FEET_Y - 41.0)) / 56.0
            return dx * dx + dy * dy <= 1.0
        dx = (local.x() - FEET_X) / 60.0
        dy = (local.y() - (FEET_Y - 41.0)) / 56.0
        return dx * dx + dy * dy <= 1.0

    def nativeEvent(self, event_type, message):
        try:
            et = event_type.decode() if isinstance(event_type, (bytes, bytearray)) else str(event_type)
            if et == "windows_generic_MSG":
                msg = wt.MSG.from_address(int(message))
                if msg.message == 0x0084:  # WM_NCHITTEST
                    if self.state == PHASE:
                        return True, -1  # 穿墙时完全不挡鼠标
                    local = QPointF(self.mapFromGlobal(QCursor.pos()))
                    if not self._hit_test(local):
                        return True, -1  # HTTRANSPARENT
        except Exception:
            pass
        return super().nativeEvent(event_type, message)


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------

def main():
    enable_dpi_awareness()
    app = QApplication(sys.argv)
    app.setApplicationDisplayName("桌面小猫")
    pet = DesktopPet()
    pet.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
