from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt

from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QApplication, QButtonGroup, QFrame, QHBoxLayout,
                               QLabel, QMainWindow, QPushButton, QStackedWidget,
                               QVBoxLayout, QWidget)

from .. import APP_NAME
from ..tools import load_config, resolve_tools, save_config
from . import theme
from .theme import SIDEBAR_W, stylesheet
from .widgets import Toggle, ask_yes, install_wheel_guard

TITLE_H = 46
EDGE_W = 8
TOP_EDGE_H = 3


def resource_path(name):
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    else:
        base = Path(__file__).resolve().parent.parent.parent / "assets"
        if not (base / name).exists():
            base = Path(__file__).resolve().parent.parent
    p = base / name
    if p.exists():
        return str(p)
    for sub in ("assets", "."):
        q = base / sub / name
        if q.exists():
            return str(q)
    return ""


class Logo(QWidget):

    def __init__(self, size=34, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._pm = QPixmap()
        for cand in ("icon.png", "icon.ico"):
            p = resource_path(cand)
            if p:
                pm = QPixmap(p)
                if not pm.isNull():
                    self._pm = pm
                    break
        if not self._pm.isNull():
            dpr = self.devicePixelRatioF() or 1.0
            side = max(1, int(round(size * dpr)))
            self._pm = self._pm.scaled(side, side, Qt.KeepAspectRatio,
                                       Qt.SmoothTransformation)
            self._pm.setDevicePixelRatio(dpr)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = self.rect()
        if not self._pm.isNull():
            p.drawPixmap(r, self._pm, self._pm.rect())
        else:
            p.setBrush(QColor("#2F6BFF"))
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(r, 9, 9)


class Sidebar(QFrame):

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Sidebar")
        self.setFixedWidth(SIDEBAR_W)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 16, 12, 14)
        lay.setSpacing(4)

        BRAND_H = TITLE_H
        brand = QWidget()
        brand.setFixedHeight(BRAND_H)
        blay = QHBoxLayout(brand)
        blay.setContentsMargins(4, 0, 4, 0)
        blay.setSpacing(11)
        logo = Logo(44)
        blay.addWidget(logo, 0, Qt.AlignVCenter)
        box = QVBoxLayout()
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(2)
        box.addStretch(1)
        lb = QLabel(APP_NAME)
        lb.setObjectName("Brand")
        box.addWidget(lb, 0, Qt.AlignLeft)
        sub = QLabel("By Tsukigakirei")
        sub.setObjectName("BrandSub")
        box.addWidget(sub, 0, Qt.AlignLeft)
        box.addStretch(1)
        blay.addLayout(box, 1)
        lay.addWidget(brand)

        lay.addSpacing(16)

        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons = {}
        self._lay = lay

    def add_item(self, key, label, group_title=""):
        if group_title:
            g = QLabel(group_title)
            g.setObjectName("NavGroup")
            g.setContentsMargins(0, 10, 0, 2)
            self._lay.addWidget(g)
        b = QPushButton(label)
        b.setObjectName("Nav")
        b.setCheckable(True)
        b.setCursor(Qt.PointingHandCursor)
        self.group.addButton(b)
        self._lay.addWidget(b)
        self.buttons[key] = b
        return b

    def add_stretch(self):
        self._lay.addStretch(1)

    def add_bottom(self, w):
        self._lay.addWidget(w)

    def select(self, key):
        b = self.buttons.get(key)
        if b:
            b.setChecked(True)


def _round_corners(win):
    if sys.platform != "win32":
        return
    try:
        import ctypes
        from ctypes import wintypes

        hwnd = wintypes.HWND(int(win.winId()))
        user32 = ctypes.windll.user32

        GWL_STYLE = -16
        WS_THICKFRAME = 0x00040000
        style = user32.GetWindowLongW(hwnd, GWL_STYLE)
        if not style & WS_THICKFRAME:
            user32.SetWindowLongW(hwnd, GWL_STYLE, style | WS_THICKFRAME)
            SWP_NOSIZE, SWP_NOMOVE = 0x0001, 0x0002
            SWP_NOZORDER, SWP_FRAMECHANGED = 0x0004, 0x0020
            user32.SetWindowPos(
                hwnd, 0, 0, 0, 0, 0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_FRAMECHANGED)

        pref = ctypes.c_int(2)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd, 33, ctypes.byref(pref), ctypes.sizeof(pref))
        border = ctypes.c_int(-2)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd, 34, ctypes.byref(border), ctypes.sizeof(border))
    except Exception:
        pass


class WinButton(QPushButton):

    def __init__(self, kind, parent=None):
        super().__init__(parent)
        self.kind = kind
        self.setObjectName("CloseBtn" if kind == "close" else "WinBtn")
        self.setFixedSize(46, TITLE_H)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover, True)
        names = {"min": "最小化", "max": "最大化", "close": "关闭"}
        self.setToolTip(names.get(kind, ""))
        self._hover = False
        self._down = False

    def _icon_color(self):
        if self.kind == "close" and (self._hover or self.isDown() or self._down):
            return QColor("#FFFFFF")
        return QColor(theme.C_TEXT2)

    def paintEvent(self, e):
        p = QPainter(self)
        r = self.rect()
        if self.kind == "close":
            if self.isDown() or self._down:
                p.fillRect(r, QColor("#F1707A"))
            elif self._hover:
                p.fillRect(r, QColor("#E81123"))
        else:
            a = 34 if self.isDown() else (20 if self._hover else 0)
            if a:
                p.fillRect(r, QColor(255, 255, 255, a) if theme.DARK
                           else QColor(0, 0, 0, a))

        p.setRenderHint(QPainter.Antialiasing, False)
        pen = QPen(self._icon_color())
        pen.setWidth(1)
        pen.setCosmetic(True)
        p.setPen(pen)
        cx, cy = r.center().x() + 0.5, r.center().y() + 0.5
        if self.kind == "min":
            p.drawLine(QPointF(cx - 5, cy), QPointF(cx + 4, cy))
        elif self.kind == "max":
            w = self.window()
            if w is not None and w.isMaximized():
                p.drawRect(QRectF(cx - 5, cy - 3, 7, 7))
                p.drawLine(QPointF(cx - 3, cy - 5), QPointF(cx + 4, cy - 5))
                p.drawLine(QPointF(cx + 4, cy - 5), QPointF(cx + 4, cy + 2))
            else:
                p.drawRect(QRectF(cx - 5, cy - 5, 9, 9))
        else:
            p.drawLine(QPointF(cx - 5, cy - 5), QPointF(cx + 4, cy + 4))
            p.drawLine(QPointF(cx + 4, cy - 5), QPointF(cx - 5, cy + 4))

    def set_hover(self, on):
        if self._hover != on:
            self._hover = on
            self.update()

    def set_down(self, on):
        if self._down != on:
            self._down = on
            self.update()

    def enterEvent(self, e):
        self.set_hover(True)
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.set_hover(False)
        super().leaveEvent(e)

    def mousePressEvent(self, e):
        w = self.window()
        if self.kind == "close" and e.button() == Qt.LeftButton and isinstance(w, MainWindow) and w.isMaximized():
            w._corner_press()
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        w = self.window()
        if self.kind == "close" and e.button() == Qt.LeftButton and isinstance(w, MainWindow) and w._corner_armed:
            gp = e.globalPosition().toPoint()
            w._corner_release(w._corner_close(w.mapFromGlobal(gp)))
            e.accept()
            return
        super().mouseReleaseEvent(e)


class TitleBar(QFrame):

    def __init__(self, win, parent=None):
        super().__init__(parent)
        self.win = win
        self.setObjectName("TitleBar")
        self.setFixedHeight(TITLE_H)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addStretch(1)

        self.btn_min = WinButton("min", self)
        self.btn_max = WinButton("max", self)
        self.btn_close = WinButton("close", self)
        for b in (self.btn_min, self.btn_max, self.btn_close):
            lay.addWidget(b)
        self.btn_min.clicked.connect(win.showMinimized)
        self.btn_max.clicked.connect(self._toggle_max)
        self.btn_close.clicked.connect(win.close)
        self._drag = None

    def _toggle_max(self):
        if self.win.isMaximized():
            self.win.showNormal()
        else:
            self.win.showMaximized()
        self.sync()

    def sync(self):
        mx = self.win.isMaximized()
        self.btn_max.setToolTip("还原" if mx else "最大化")
        self.btn_max.update()
        self.win.update_edges()

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._toggle_max()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            wh = self.win.windowHandle()
            if wh is not None and wh.startSystemMove():
                e.accept()
                return
            self._drag = e.globalPosition().toPoint() - self.win.frameGeometry().topLeft()
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._drag is not None and (e.buttons() & Qt.LeftButton):
            self.win.move(e.globalPosition().toPoint() - self._drag)
            e.accept()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        self._drag = None
        super().mouseReleaseEvent(e)


class MainWindow(QMainWindow):

    def __init__(self, tools=None):
        super().__init__()
        self.setAttribute(Qt.WA_DontShowOnScreen, True)
        self.setWindowFlag(Qt.FramelessWindowHint, True)
        install_wheel_guard()
        self.cfg = load_config()
        theme.set_dark(bool(self.cfg.get("dark")))
        self.tools = tools or resolve_tools(self.cfg.get("tools"))

        self.setWindowTitle(APP_NAME)
        self.setMinimumSize(940, 620)
        self.resize(1180, 780)

        ic = resource_path("icon.png") or resource_path("icon.ico")
        if ic:
            self.setWindowIcon(QIcon(ic))

        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self._edges = Qt.Edges()
        self._corner_armed = False

        outer = QWidget()
        outer.setObjectName("Outer")
        self.setCentralWidget(outer)
        o_lay = QHBoxLayout(outer)
        o_lay.setContentsMargins(0, 0, 0, 0)
        o_lay.setSpacing(0)

        self.sidebar = Sidebar()
        o_lay.addWidget(self.sidebar)

        right = QWidget()
        right.setObjectName("Right")
        o_lay.addWidget(right, 1)

        r_lay = QVBoxLayout(right)
        r_lay.setContentsMargins(0, 0, 0, 0)
        r_lay.setSpacing(0)

        self.title_bar = TitleBar(self)
        r_lay.addWidget(self.title_bar)

        self.stack = QStackedWidget()
        self.stack.setObjectName("Main")
        r_lay.addWidget(self.stack, 1)

        self.pages = {}
        self._build_pages()

        self.sidebar.add_stretch()
        self._add_theme_switch()
        self._add_settings_btn()

        self.setStyleSheet(stylesheet())

        first = next(iter(self.pages))
        self.switch_to(first)

        self.setAttribute(Qt.WA_DontShowOnScreen, False)

        QApplication.instance().installEventFilter(self)

    def _build_pages(self):
        from ..pages.cover import CoverPage
        from ..pages.encode import EncodePage
        from ..pages.mux import MuxPage
        from ..pages.demux import DemuxPage
        from ..pages.settings import SettingsPage

        specs = [
            ("encode", "压制", ""),
            ("mux", "封装", ""),
            ("demux", "抽取", ""),
            ("cover", "封面", ""),
            ("settings", "设置", ""),
        ]
        classes = {
            "cover": CoverPage,
            "encode": EncodePage,
            "mux": MuxPage,
            "demux": DemuxPage,
            "settings": SettingsPage,
        }
        for key, label, group in specs:
            page = classes[key](self)
            self.pages[key] = page
            self.stack.addWidget(page)
            if key != "settings":
                self.sidebar.add_item(key, label, group)
                self.sidebar.buttons[key].clicked.connect(
                    lambda _=False, k=key: self.switch_to(k))

    def _add_theme_switch(self):
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(12, 0, 8, 6)
        lay.setSpacing(8)
        lb = QLabel("深色模式")
        lb.setObjectName("SwitchLabel")
        lay.addWidget(lb)
        lay.addStretch(1)
        self.theme_switch = Toggle(bool(self.cfg.get("dark")))
        lay.addWidget(self.theme_switch)
        self.sidebar.add_bottom(row)
        self.theme_switch.toggled.connect(self.set_dark)

    def set_dark(self, on):
        theme.set_dark(on)
        self.cfg["dark"] = bool(on)
        save_config(self.cfg)
        self.setStyleSheet(stylesheet())
        self.update()
        for w in self.findChildren(QWidget):
            w.update()

    def _add_settings_btn(self):
        b = QPushButton("设置")
        b.setObjectName("Nav")
        b.setCheckable(True)
        b.setCursor(Qt.PointingHandCursor)
        self.sidebar.group.addButton(b)
        self.sidebar.add_bottom(b)
        self.sidebar.buttons["settings"] = b
        b.clicked.connect(lambda: self.switch_to("settings"))

    def showEvent(self, e):
        super().showEvent(e)
        _round_corners(self)

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.C_BG))

    def switch_to(self, key):
        page = self.pages.get(key)
        if not page:
            return
        cur = self.stack.currentWidget()
        if cur is page:
            self.sidebar.select(key)
            self._current_key = key
            return
        if cur is not None and hasattr(cur, "can_leave") and not cur.can_leave():
            self.sidebar.select(self._current_key or key)
            return
        self.stack.setCurrentWidget(page)
        self.sidebar.select(key)
        self._current_key = key
        if hasattr(page, "on_show"):
            page.on_show()

    def reload_tools(self):
        self.tools = resolve_tools(self.cfg.get("tools"))
        for page in self.pages.values():
            if hasattr(page, "refresh_tools"):
                page.refresh_tools()

    def apply_config(self):
        save_config(self.cfg)

    def nativeEvent(self, event_type, message):
        if sys.platform == "win32" and not (self.isMaximized() or self.isFullScreen()):
            try:
                import ctypes
                from ctypes import wintypes

                msg = wintypes.MSG.from_address(int(message))
                if msg.message == 0x0084:
                    x = ctypes.c_short(msg.lParam & 0xFFFF).value
                    y = ctypes.c_short((msg.lParam >> 16) & 0xFFFF).value

                    r = wintypes.RECT()
                    ctypes.windll.user32.GetWindowRect(
                        wintypes.HWND(int(self.winId())), ctypes.byref(r))
                    lx = x - r.left
                    ly = y - r.top
                    w = r.right - r.left
                    h = r.bottom - r.top
                    if w <= 0 or h <= 0:
                        return super().nativeEvent(event_type, message)

                    dpr = self.devicePixelRatioF() or 1.0
                    b = max(6, int(EDGE_W * dpr))
                    bt = max(2, int(TOP_EDGE_H * dpr))
                    on_l, on_r = lx < b, lx >= w - b
                    on_t, on_b = ly < bt, ly >= h - b
                    hit = 0
                    if on_t and on_l:
                        hit = 13
                    elif on_t and on_r:
                        hit = 14
                    elif on_b and on_l:
                        hit = 16
                    elif on_b and on_r:
                        hit = 17
                    elif on_l:
                        hit = 10
                    elif on_r:
                        hit = 11
                    elif on_t:
                        hit = 12
                    elif on_b:
                        hit = 15
                    if hit:
                        return True, hit
            except Exception:
                pass
        return super().nativeEvent(event_type, message)

    def update_edges(self):
        if self.isMaximized() or self.isFullScreen():
            self._edges = Qt.Edges()
            self.unsetCursor()

    def _corner_close(self, pos):
        if not self.isMaximized():
            return False
        bar = getattr(self, "title_bar", None)
        if bar is None:
            return False
        btn = bar.btn_close
        left = btn.mapTo(self, btn.rect().topLeft()).x()
        return pos.x() >= left and 0 <= pos.y() < TITLE_H

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self._corner_close(e.position().toPoint()):
            self._corner_press()
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self._corner_armed:
            self._corner_release(self._corner_close(e.position().toPoint()))
            e.accept()
            return
        super().mouseReleaseEvent(e)

    def _corner_press(self):
        self._corner_armed = True
        self.title_bar.btn_close.set_down(True)

    def _corner_release(self, inside):
        self._corner_armed = False
        self.title_bar.btn_close.set_down(False)
        if inside:
            self.title_bar.btn_close.click()

    def eventFilter(self, obj, e):
        t = e.type()
        if t == QEvent.MouseMove:
            try:
                gp = e.globalPosition().toPoint()
            except AttributeError:
                gp = e.globalPos()
            self._sync_corner_hover(gp)
        elif t in (QEvent.Leave, QEvent.WindowDeactivate):
            bar = getattr(self, "title_bar", None)
            if bar is not None:
                bar.btn_close.set_hover(False)
        return super().eventFilter(obj, e)

    def _sync_corner_hover(self, global_pos):
        bar = getattr(self, "title_bar", None)
        if bar is None:
            return
        if not self.isMaximized():
            return
        if QApplication.activeModalWidget() is not None:
            return
        if self._corner_close(self.mapFromGlobal(global_pos)):
            bar.btn_close.set_hover(True)
            return
        if self._corner_armed:
            self._corner_armed = False
            bar.btn_close.set_down(False)
        if not bar.btn_close.underMouse():
            bar.btn_close.set_hover(False)

    def changeEvent(self, e):
        if e.type() == QEvent.WindowStateChange:
            self.update_edges()
            bar = getattr(self, "title_bar", None)
            if bar is not None:
                bar.btn_max.setToolTip("还原" if self.isMaximized() else "最大化")
                bar.btn_max.update()
        super().changeEvent(e)

    def closeEvent(self, e):
        busy = [p for p in self.pages.values()
                if hasattr(p, "is_busy") and p.is_busy()]
        if busy:
            if not ask_yes(self, "有未完成的任务",
                           "有未完成的任务，是否关闭？\n\n"
                           "关闭后会立即停止正在运行的任务。"):
                e.ignore()
                return
            for p in busy:
                fn = getattr(p, "shutdown", None)
                if callable(fn):
                    try:
                        fn()
                    except Exception:
                        pass
        super().closeEvent(e)
