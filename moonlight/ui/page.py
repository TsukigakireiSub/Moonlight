from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QLayout, QScrollArea, QVBoxLayout,
                               QWidget)

from ..tools import resolve_tools
from .widgets import ProgressLine


class Page(QWidget):

    title = "页面"
    desc = ""

    status_changed = Signal(str, str)

    def __init__(self, app, parent=None):
        super().__init__(parent)
        self.app = app
        self.tools = app.tools
        self._busy = False
        self.setAcceptDrops(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        head = QHBoxLayout()
        head.setContentsMargins(26, 22, 26, 14)
        head.setSpacing(0)
        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(3)
        self.lb_title = QLabel(self.title, self)
        self.lb_title.setObjectName("PageTitle")
        self.lb_desc = QLabel(self.desc, self)
        self.lb_desc.setObjectName("PageDesc")
        text.addWidget(self.lb_title)
        text.addWidget(self.lb_desc)
        self.lb_desc.setVisible(bool(self.desc))
        head.addLayout(text)
        head.addStretch(1)
        root.addLayout(head)
        self.fixed = QWidget()
        flay = QHBoxLayout(self.fixed)
        flay.setContentsMargins(26, 0, 26, 12)
        flay.setSpacing(8)
        self.fixed_lay = flay
        root.addWidget(self.fixed)
        self.fixed.setVisible(False)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("PageScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        self.content = QWidget()
        self.body = QVBoxLayout(self.content)
        self.body.setContentsMargins(26, 4, 26, 20)
        self.body.setSpacing(14)
        self.body.setSizeConstraint(QLayout.SetMinimumSize)
        self.scroll.setWidget(self.content)
        root.addWidget(self.scroll, 1)

        self.progress = ProgressLine()
        self.progress.setContentsMargins(26, 0, 26, 10)
        root.addWidget(self.progress)
        self.progress.setVisible(False)

        self.build()

    def build(self):
        pass

    def on_show(self):
        pass

    def can_leave(self):
        return not self._busy

    def add_fixed(self, *widgets):
        for w in widgets:
            self.fixed_lay.addWidget(w)
        self.fixed_lay.addStretch(1)
        self.fixed.setVisible(True)

    def set_busy(self, busy, text=""):
        self._busy = busy
        self.progress.setVisible(busy or bool(text))
        if busy:
            self.progress.start(text or "处理中…")

    def end_busy(self):
        self._busy = False
        self.progress.finish()
        self.progress.setVisible(False)

    def is_busy(self):
        return bool(getattr(self, "_busy", False))

    def shutdown(self):
        return

    def status(self, text, kind="normal"):
        self.progress.status.setText(text)
        self.progress.status.setProperty("ok", "true" if kind == "ok" else "false")
        self.progress.status.setProperty("err", "true" if kind == "err" else "false")
        from .widgets import _repolish

        _repolish(self.progress.status)
        self.progress.setVisible(True)

    def refresh_tools(self):
        self.tools = self.app.tools

    def accept_exts(self):
        return None

    def take_paths(self, paths):
        pass

    def dragEnterEvent(self, e):
        if self.accept_exts() is not None and e.mimeData().hasUrls():
            e.acceptProposedAction()
            return
        super().dragEnterEvent(e)

    def dragMoveEvent(self, e):
        if self.accept_exts() is not None and e.mimeData().hasUrls():
            e.acceptProposedAction()
            return
        super().dragMoveEvent(e)

    def dropEvent(self, e):
        exts = self.accept_exts()
        if exts is None or not e.mimeData().hasUrls():
            super().dropEvent(e)
            return
        from .widgets import expand_dropped

        got = expand_dropped(
            [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()],
            exts)
        if got:
            e.acceptProposedAction()
            self.take_paths(got)

    def add(self, w):
        self.body.addWidget(w)
        return w

    def add_stretch(self):
        self.body.addStretch(1)
