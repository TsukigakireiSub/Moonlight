from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from .. import APP_NAME
from . import theme
from .theme import UI_FAMILY

FADE_IN_MS = 300
FADE_OUT_MS = 300


class Splash(QWidget):

    def __init__(self, logo_path=None, parent=None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.SplashScreen | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setWindowOpacity(0.0)

        side = 168
        lay = QVBoxLayout(self)
        lay.setContentsMargins(38, 38, 38, 32)
        lay.setSpacing(16)

        icon = QLabel()
        icon.setAlignment(Qt.AlignCenter)
        icon.setFixedSize(side, side)
        pm = QPixmap(logo_path) if logo_path else QPixmap()
        if not pm.isNull():
            icon.setPixmap(pm.scaled(side, side, Qt.KeepAspectRatio,
                                     Qt.SmoothTransformation))
        lay.addWidget(icon, 0, Qt.AlignCenter)

        name = QLabel(APP_NAME)
        name.setAlignment(Qt.AlignCenter)
        name.setStyleSheet(
            f"color:{theme.C_TEXT}; font-family:'{UI_FAMILY}';"
            " font-size:23px; font-weight:600; letter-spacing:0.5px;")
        lay.addWidget(name)

        tip = QLabel("正在准备工具与环境…")
        tip.setAlignment(Qt.AlignCenter)
        tip.setStyleSheet(
            f"color:{theme.C_TEXT3}; font-family:'{UI_FAMILY}'; font-size:13px;")
        lay.addWidget(tip)

        self.adjustSize()
        self._center()

        self._anim_in = QPropertyAnimation(self, b"windowOpacity", self)
        self._anim_in.setDuration(FADE_IN_MS)
        self._anim_in.setStartValue(0.0)
        self._anim_in.setEndValue(1.0)
        self._anim_in.setEasingCurve(QEasingCurve.OutCubic)
        self._anim_out = None
        self._closed = False

    def _center(self):
        scr = (self.parent().screen() if self.parent() else None) or self.screen()
        if scr is None:
            return
        g = scr.availableGeometry()
        self.move(g.center() - self.rect().center())

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        r = self.rect().adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(r, 16, 16)
        p.setPen(QColor(theme.C_LINE))
        card = QColor(theme.C_CARD)
        card.setAlpha(246)
        p.setBrush(card)
        p.drawPath(path)
        p.end()

    def fade_in(self):
        self._anim_in.start()

    def fade_out(self, then=None):
        anim = QPropertyAnimation(self, b"windowOpacity", self)
        anim.setDuration(FADE_OUT_MS)
        anim.setStartValue(self.windowOpacity())
        anim.setEndValue(0.0)
        anim.setEasingCurve(QEasingCurve.InCubic)

        def done():
            self._closed = True
            self.hide()
            if then:
                then()

        anim.finished.connect(done)
        self._anim_out = anim
        anim.start()
