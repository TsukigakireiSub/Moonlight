from __future__ import annotations

import os
import sys
import threading
from pathlib import Path

from PySide6.QtCore import (QEvent, QObject, QPointF, QRectF, QRunnable, QSize, Qt,
                            QThreadPool, QTimer, Signal)

from PySide6.QtGui import (QColor, QFont, QFontMetrics, QIcon, QPainter, QPen,
                           QPixmap, QWheelEvent)

from PySide6.QtWidgets import (QApplication, QAbstractScrollArea, QAbstractSpinBox,
                               QCheckBox, QComboBox, QDialog, QFileDialog, QFrame,
                               QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QProgressBar, QPushButton, QSizePolicy,
                               QStackedWidget, QStyleOptionViewItem,
                               QStyledItemDelegate, QVBoxLayout, QWidget)

from . import theme


class Worker(QObject):

    progress = Signal(object, str)
    done = Signal(object)
    failed = Signal(str)
    step = Signal(object)


_RUNNING: set = set()


class Task(QRunnable):

    def __init__(self, fn):
        super().__init__()
        self.fn = fn
        self.signals = Worker()
        self._stop = False
        self._done = threading.Event()
        _RUNNING.add(self)

    def stop(self):
        self._stop = True

    def is_stopped(self):
        return self._stop

    def wait(self, timeout=10.0):
        return self._done.wait(timeout)

    def run(self):
        def report(*args):
            if len(args) == 1:
                self.signals.progress.emit(None, str(args[0]))
            elif len(args) >= 2:
                self.signals.progress.emit(args[0], str(args[1]))

        try:
            result = self.fn(report, self.is_stopped)
            self.signals.done.emit(result)
        except Exception as e:
            self.signals.failed.emit(str(e))
        finally:
            self._done.set()
            _RUNNING.discard(self)


def run_task(fn):
    task = Task(fn)
    QThreadPool.globalInstance().start(task)
    return task


class PathRow(QWidget):

    changed = Signal(str)

    def __init__(self, label, placeholder="", mode="file", file_filter="",
                 label_width=74, parent=None):
        super().__init__(parent)
        self.mode = mode
        self.filter = file_filter
        self._value = ""
        self._clearable = True

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        self.lb = QLabel(label)
        self.lb.setObjectName("FieldLabel")
        self.lb.setFixedWidth(label_width)
        lay.addWidget(self.lb)

        self.edit = QLineEdit()
        self.edit.setPlaceholderText(placeholder)
        self.edit.textEdited.connect(self._on_text)
        lay.addWidget(self.edit, 1)

        self.btn_x = QPushButton("✕")
        self.btn_x.setObjectName("Tiny")
        self.btn_x.setFixedSize(24, 24)
        self.btn_x.setToolTip("清除这一栏")
        self.btn_x.setCursor(Qt.PointingHandCursor)
        self.btn_x.clicked.connect(self.clear)
        self.btn_x.setEnabled(False)
        lay.addWidget(self.btn_x)

        self.btn = QPushButton("浏览")
        self.btn.setObjectName("Browse")
        self.btn.setFixedSize(52, 24)
        self.btn.setCursor(Qt.PointingHandCursor)
        self.btn.clicked.connect(self._browse)
        lay.addWidget(self.btn)

        self.setAcceptDrops(True)

    def set_clearable(self, on):
        self._clearable = bool(on)
        self.btn_x.setVisible(self._clearable)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        if not e.mimeData().hasUrls():
            return
        got = expand_dropped(
            [u.toLocalFile() for u in e.mimeData().urls()], None)
        if got:
            self.set_value(got[0])
        e.acceptProposedAction()

    def clear(self):
        if not self._value and not self.edit.text():
            return
        self._value = ""
        self.edit.clear()
        self.btn_x.setEnabled(False)
        self.changed.emit("")

    def set_placeholder(self, text):
        self.edit.setPlaceholderText(text)

    def _sync_x(self):
        self.btn_x.setEnabled(bool(self._value) and not self.edit.isReadOnly())

    def _on_text(self, text):
        self._value = text.strip()
        self._sync_x()
        self.changed.emit(self._value)

    def _browse(self):
        if self.mode == "dir":
            got = QFileDialog.getExistingDirectory(self, "选择文件夹",
                                                   self._start_dir())
        elif self.mode == "save":
            got, _ = QFileDialog.getSaveFileName(self, "保存为",
                                                 self._start_dir(), self.filter)
        else:
            got, _ = QFileDialog.getOpenFileName(self, "选择文件",
                                                 self._start_dir(), self.filter)
        if got:
            self.set_value(got)

    def _start_dir(self):
        cur = self._value or ""
        if cur:
            p = Path(cur)
            return str(p if p.is_dir() else p.parent)
        return str(Path.home())

    def value(self):
        return self._value

    def set_value(self, path):
        self._value = str(path or "")
        self.edit.setText(self._value)
        self.edit.setToolTip(self._value)
        self._sync_x()
        self.changed.emit(self._value)

    def set_label_width(self, w):
        self.lb.setFixedWidth(w)

    def set_read_only(self, ro):
        self.edit.setReadOnly(ro)
        self.btn.setVisible(not ro)


def expand_dropped(paths, exts=None):
    out = []
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            try:
                items = sorted(p.iterdir(), key=lambda q: q.name.lower())
            except OSError:
                continue
            for it in items:
                if it.is_file() and (not exts or it.suffix.lower() in exts):
                    out.append(str(it))
        elif p.is_file():
            if not exts or p.suffix.lower() in exts:
                out.append(str(p))
    return out


class DropArea(QFrame):

    dropped = Signal(list)

    def __init__(self, hint="把文件拖到这里，或点击选择", exts=None, multi=True,
                 parent=None):
        super().__init__(parent)
        self.exts = exts
        self.multi = multi
        self._hover = False
        self.setAcceptDrops(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(72)
        self._restyle()

        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 8, 14, 8)
        lay.setSpacing(8)
        self.lb = QLabel(hint)
        self.lb.setObjectName("Hint")
        self.lb.setWordWrap(True)
        lay.addWidget(self.lb, 1)

    def _restyle(self, hover=False):
        color = theme.C_ACCENT if hover else theme.C_LINE
        bg = theme.C_ACCENT_L if hover else theme.C_CARD
        self.setStyleSheet(
            f"QFrame {{ background: {bg}; border: 1px dashed {color}; "
            f"border-radius: 8px; }}")

    def set_hint(self, text):
        self.lb.setText(text)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self._hover = True
            self._restyle(True)

    def dragLeaveEvent(self, e):
        self._hover = False
        self._restyle(False)

    def dropEvent(self, e):
        self._hover = False
        self._restyle(False)
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        got = expand_dropped(paths, self.exts)
        if got:
            self.dropped.emit(got if self.multi else got[:1])

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._pick()
        super().mousePressEvent(e)

    def _pick(self):
        if self.multi:
            got, _ = QFileDialog.getOpenFileNames(self, "选择文件", str(Path.home()))
        else:
            got, _ = QFileDialog.getOpenFileName(self, "选择文件", str(Path.home()))
        got = [got] if got else []
        if got:
            self.dropped.emit(got)


class StatusLine(QLabel):

    def __init__(self, parent=None):
        super().__init__(parent)
        self._full = ""
        self.setObjectName("Status")
        self.setWordWrap(False)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)

    def setText(self, text):
        self._full = text or ""
        super().setText(self._elided())
        wide = self.fontMetrics().horizontalAdvance(self._full) > self.width()
        self.setToolTip(self._full if wide else "")

    def full_text(self):
        return self._full

    def minimumSizeHint(self):
        h = super().minimumSizeHint().height()
        return QSize(0, h)

    def _elided(self):
        w = max(1, self.width() - 2)
        if self.fontMetrics().horizontalAdvance(self._full) <= w:
            return self._full
        return self.fontMetrics().elidedText(self._full, Qt.ElideRight, w)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        super().setText(self._elided())
        wide = self.fontMetrics().horizontalAdvance(self._full) > self.width()
        self.setToolTip(self._full if wide else "")


class SectionTitle(QLabel):

    def __init__(self, text, parent=None):
        super().__init__(text, parent)
        self.setObjectName("Section")


class Card(QFrame):

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)

    def body(self):
        lay = self.layout()
        if lay is None:
            lay = QVBoxLayout(self)
            lay.setContentsMargins(16, 14, 16, 14)
            lay.setSpacing(10)
        return lay


class Toggle(QWidget):

    toggled = Signal(bool)

    def __init__(self, checked=False, parent=None):
        super().__init__(parent)
        self._on = bool(checked)
        self._hover = False
        self.setFixedSize(38, 22)
        self.setCursor(Qt.PointingHandCursor)

    def isChecked(self):
        return self._on

    def setChecked(self, on):
        on = bool(on)
        if on == self._on:
            return
        self._on = on
        self.update()
        self.toggled.emit(on)

    def enterEvent(self, e):
        self._hover = True
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._hover = False
        self.update()
        super().leaveEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.setChecked(not self._on)
        super().mouseReleaseEvent(e)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(0, 0, self.width(), self.height())
        h = r.height()
        if self._on:
            track = QColor(theme.C_ACCENT)
        else:
            track = QColor(theme.C_TRACK)
        if self._hover:
            track = track.lighter(108) if self._on else track.darker(106)
        p.setPen(Qt.NoPen)
        p.setBrush(track)
        p.drawRoundedRect(r, h / 2, h / 2)

        d = h - 6
        x = r.width() - d - 3 if self._on else 3
        if theme.DARK:
            p.setBrush(QColor("#0F1115") if self._on else QColor("#ADB2B8"))
        else:
            p.setBrush(QColor("#FFFFFF"))
        p.drawEllipse(QRectF(x, 3, d, d))


class ProgressLine(QWidget):

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 6, 0, 0)
        lay.setSpacing(6)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)

        self.status = QLabel("")
        self.status.setObjectName("Status")
        self.status.setWordWrap(True)
        row.addWidget(self.status, 1)

        self.pct = QLabel("")
        self.pct.setObjectName("Pct")
        self.pct.setFixedWidth(48)
        self.pct.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        row.addWidget(self.pct)
        lay.addLayout(row)

        self.bar = QProgressBar()
        self.bar.setObjectName("Bar")
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(12)
        lay.addWidget(self.bar)

        self.detail = QLabel("")
        self.detail.setObjectName("Hint")
        self.detail.setWordWrap(True)
        self.detail.setVisible(False)
        lay.addWidget(self.detail)

        self.setVisible(False)

    def start(self, text="处理中…"):
        self.setVisible(True)
        self.bar.setVisible(True)
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.set_progress(0)
        self.set_status(text)
        self.set_detail("")

    def set_detail(self, text):
        self.detail.setText(text or "")
        self.detail.setVisible(bool(text))

    def set_progress(self, pct):
        if pct is None:
            self.bar.setRange(0, 0)
            self.pct.setText("…")
            return
        self.bar.setRange(0, 100)
        v = int(max(0, min(100, pct)))
        self.bar.setValue(v)
        self.pct.setText(f"{v}%")

    def set_status(self, text, kind="normal"):
        self.status.setText(text)
        self.status.setProperty("ok", "true" if kind == "ok" else "false")
        self.status.setProperty("err", "true" if kind == "err" else "false")
        _repolish(self.status)

    def finish(self):
        self.setVisible(False)
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.pct.setText("")
        self.set_detail("")


class _RowDelegate(QStyledItemDelegate):

    X_W = 20
    X_PAD = 6
    NUM_W = 26
    NUM_PAD = 8

    def __init__(self, parent=None, numbered=False):
        super().__init__(parent)
        self.numbered = numbered

    def paint(self, painter, opt, idx):
        full = QRectF(opt.rect)
        if self.numbered:
            num_rect = QRectF(opt.rect.left() + self.NUM_PAD,
                              opt.rect.top(),
                              self.NUM_W - self.NUM_PAD,
                              opt.rect.height())
            painter.save()
            painter.setRenderHint(QPainter.Antialiasing, True)
            f = QFont(opt.font)
            f.setPixelSize(12)
            painter.setFont(f)
            painter.setPen(QPen(QColor(154, 163, 178)))
            painter.drawText(num_rect, Qt.AlignLeft | Qt.AlignVCenter,
                             f"{idx.row() + 1:02d}")
            painter.restore()
            opt = QStyleOptionViewItem(opt)
            opt.rect = opt.rect.adjusted(self.NUM_W, 0, 0, 0)
        text_opt = QStyleOptionViewItem(opt)
        text_opt.rect = text_opt.rect.adjusted(
            0, 0, -(self.X_W + self.X_PAD + 4), 0)
        super().paint(painter, text_opt, idx)
        hover = bool(idx.data(Qt.UserRole + 1))
        user_rm = idx.data(Qt.UserRole + 2)
        rect = opt.rect
        xr = self.x_rect(rect)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        if hover:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(240, 68, 56, 38))
            painter.drawRoundedRect(xr.adjusted(-2, 3, 2, -3), 5, 5)
            pen = QPen(QColor(240, 68, 56))
        else:
            pen = QPen(QColor(154, 163, 178))
        pen.setWidthF(1.4)
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        cx, cy = xr.center().x(), xr.center().y()
        d = 3.2
        painter.drawLine(QPointF(cx - d, cy - d), QPointF(cx + d, cy + d))
        painter.drawLine(QPointF(cx - d, cy + d), QPointF(cx + d, cy - d))
        painter.restore()
        _ = user_rm

    def x_rect(self, rect):
        return QRectF(rect.right() - self.X_PAD - self.X_W,
                      rect.top(), self.X_W, rect.height())


class ListWithRemove(QListWidget):

    remove_at = Signal(int)
    order_changed = Signal()
    files_dropped = Signal(list)

    def __init__(self, parent=None, numbered=False):
        super().__init__(parent)
        self.setObjectName("FileList")
        self.setSelectionMode(QListWidget.ExtendedSelection)
        self.setDragDropMode(QListWidget.InternalMove)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setMouseTracking(True)
        self.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.numbered = numbered
        self.setItemDelegate(_RowDelegate(self, numbered))
        self._hover_row = -1
        self.model().rowsMoved.connect(self._after_move)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            return
        super().dragEnterEvent(e)

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            return
        super().dragMoveEvent(e)

    def dropEvent(self, e):
        if e.mimeData().hasUrls():
            got = [u.toLocalFile() for u in e.mimeData().urls()]
            got = [p for p in got if p]
            if got:
                self.files_dropped.emit(got)
            e.acceptProposedAction()
            return
        super().dropEvent(e)

    def _after_move(self, *_a):
        self.viewport().update()
        self.order_changed.emit()

    def _row_x(self, pos):
        idx = self.indexAt(pos)
        if not idx.isValid():
            return -1
        rect = self.visualRect(idx)
        xr = _RowDelegate().x_rect(rect)
        return idx.row() if xr.contains(QPointF(pos)) else -1

    def mouseMoveEvent(self, e):
        row = self._row_x(e.position().toPoint())
        if row != self._hover_row:
            for r in (self._hover_row, row):
                if r >= 0:
                    it = self.item(r)
                    if it is not None:
                        it.setData(Qt.UserRole + 1, False)
            self._hover_row = row
            if row >= 0:
                it = self.item(row)
                if it is not None:
                    it.setData(Qt.UserRole + 1, True)
            self.viewport().update()
        self.setCursor(Qt.PointingHandCursor if row >= 0 else Qt.ArrowCursor)
        super().mouseMoveEvent(e)

    def leaveEvent(self, e):
        if self._hover_row >= 0:
            it = self.item(self._hover_row)
            if it is not None:
                it.setData(Qt.UserRole + 1, False)
            self._hover_row = -1
            self.viewport().update()
        super().leaveEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            row = self._row_x(e.position().toPoint())
            if row >= 0:
                self.remove_at.emit(row)
                return
        super().mousePressEvent(e)

    def paths(self):
        out = []
        for i in range(self.count()):
            p = self.item(i).data(Qt.UserRole)
            if p:
                out.append(str(p))
        return out

    def add_paths(self, paths, exts=None):
        got = expand_dropped(paths, exts)
        exist = {os.path.normcase(p) for p in self.paths()}
        added = 0
        for p in got:
            key = os.path.normcase(p)
            if key in exist:
                continue
            it = QListWidgetItem(Path(p).name)
            it.setData(Qt.UserRole, p)
            it.setToolTip(p)
            it.setSizeHint(QSize(0, 24))
            self.addItem(it)
            exist.add(key)
            added += 1
        return added

    def clear_all(self):
        self.clear()


class HeightStack(QStackedWidget):

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)

    def sizeHint(self):
        w = self.currentWidget()
        return w.sizeHint() if w is not None else super().sizeHint()

    def minimumSizeHint(self):
        w = self.currentWidget()
        if w is not None:
            return w.minimumSizeHint()
        return super().minimumSizeHint()

    def relayout(self):
        self.updateGeometry()
        w = self.currentWidget()
        if w is None:
            return
        lay = w.layout()
        if lay is not None:
            lay.activate()
            lay.invalidate()
            lay.activate()
        self.setMinimumHeight(w.sizeHint().height())
        self.setMaximumHeight(16777215)

    def showEvent(self, e):
        super().showEvent(e)
        self.relayout()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        w = self.currentWidget()
        if w is not None:
            need = w.sizeHint().height()
            if need != self.minimumHeight():
                self.setMinimumHeight(need)


def _repolish(w):
    w.style().unpolish(w)
    w.style().polish(w)
    w.update()


def elide_middle(text, width, metrics=None):
    if metrics is None:
        metrics = QFontMetrics(QFont("Microsoft YaHei UI", 10))
    if metrics.horizontalAdvance(text) <= width:
        return text
    left, right = "", text
    while right:
        cand = text[: len(text) // 2] + "…" + right
        if metrics.horizontalAdvance(cand) <= width:
            return cand
        right = right[1:]
    return text


def open_in_explorer(path):
    try:
        if os.path.isdir(path):
            os.startfile(path)
        elif os.path.isfile(path):
            os.startfile(os.path.dirname(path))
    except Exception:
        pass


class _WheelGuard(QObject):

    @staticmethod
    def _visible_popup(w):
        try:
            view = w.view()
            return view is not None and view.isVisible()
        except Exception:
            return False

    @staticmethod
    def _needs_fix(obj):
        return isinstance(obj, (QComboBox, QAbstractSpinBox))

    @staticmethod
    def _fix_focus_policy(obj):
        try:
            if obj.focusPolicy() == Qt.WheelFocus:
                obj.setFocusPolicy(Qt.StrongFocus)
        except Exception:
            pass

    @staticmethod
    def _scroll_parent(w, ev):
        p = w.parentWidget()
        while p is not None:
            if isinstance(p, QAbstractScrollArea) and p.isVisible():
                wev = QWheelEvent(ev.position(), ev.globalPosition(),
                                  ev.pixelDelta(), ev.angleDelta(),
                                  ev.buttons(), ev.modifiers(),
                                  ev.phase(), ev.inverted())
                QApplication.sendEvent(p.viewport(), wev)
                return True
            p = p.parentWidget()
        return False

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t == QEvent.Polish and self._needs_fix(obj):
            self._fix_focus_policy(obj)
            return False
        if t != QEvent.Wheel:
            return False
        block = (isinstance(obj, QAbstractSpinBox)
                 or (isinstance(obj, QComboBox) and not self._visible_popup(obj)))
        if not block:
            return False
        try:
            if QApplication.focusWidget() is obj:
                obj.clearFocus()
        except Exception:
            pass
        self._scroll_parent(obj, ev)
        return True


_GUARD = {"obj": None}


def install_wheel_guard():
    app = QApplication.instance()
    if app is None:
        return
    if _GUARD["obj"] is not None:
        return
    g = _WheelGuard(app)
    app.installEventFilter(g)
    _GUARD["obj"] = g


def ask_info(parent, title, text):
    dlg = PopupDialog(parent, title, width=360)
    lb = QLabel(text)
    lb.setWordWrap(True)
    lb.setMinimumWidth(280)
    dlg.body.addWidget(lb)

    okb = dlg.add_button("确定", primary=True)
    okb.setDefault(True)
    okb.clicked.connect(dlg.accept)
    okb.setFocus()
    dlg.exec()


def ask_text(parent, title, label, default=""):
    dlg = PopupDialog(parent, title, width=360)
    lb = QLabel(label)
    lb.setWordWrap(True)
    dlg.body.addWidget(lb)

    ed = QLineEdit(str(default or ""))
    ed.setMinimumWidth(280)
    dlg.body.addWidget(ed)

    cancel = dlg.add_button("取消")
    okb = dlg.add_button("确定", primary=True)
    okb.setDefault(True)

    state = {"ok": False}
    cancel.clicked.connect(dlg.reject)

    def _ok():
        state["ok"] = True
        dlg.accept()

    okb.clicked.connect(_ok)
    ed.returnPressed.connect(_ok)
    ed.selectAll()
    ed.setFocus()
    dlg.exec()
    return ed.text(), state["ok"]


def ask_yes(parent, title, text):
    dlg = PopupDialog(parent, title, width=360)
    lb = QLabel(text)
    lb.setWordWrap(True)
    lb.setMinimumWidth(280)
    dlg.body.addWidget(lb)

    no = dlg.add_button("取消")
    yes = dlg.add_button("确定", primary=True)
    yes.setDefault(True)

    state = {"ok": False}
    no.clicked.connect(dlg.reject)

    def _yes():
        state["ok"] = True
        dlg.accept()

    yes.clicked.connect(_yes)
    yes.setFocus()
    dlg.exec()
    return state["ok"]


def _round_popup(win):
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
            user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0004 | 0x0020)

        pref = ctypes.c_int(2)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd, 33, ctypes.byref(pref), ctypes.sizeof(pref))
        border = ctypes.c_int(-2)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd, 34, ctypes.byref(border), ctypes.sizeof(border))
    except Exception:
        pass


class _DlgClose(QPushButton):

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("DlgClose")
        self.setFixedSize(46, 40)
        self.setCursor(Qt.ArrowCursor)
        self._hover = False

    def set_hover(self, on):
        if self._hover != on:
            self._hover = on
            self.update()

    def enterEvent(self, e):
        self.set_hover(True)
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.set_hover(False)
        super().leaveEvent(e)

    def paintEvent(self, e):
        p = QPainter(self)
        r = self.rect()
        if self._hover:
            p.fillRect(r, QColor("#E81123"))
        p.setRenderHint(QPainter.Antialiasing, False)
        pen = QPen(QColor("#FFFFFF") if self._hover else QColor(theme.C_TEXT2))
        pen.setCosmetic(True)
        p.setPen(pen)
        cx = r.center().x() + 0.5
        cy = r.center().y() + 0.5
        p.drawLine(QPointF(cx - 4, cy - 4), QPointF(cx + 4, cy + 4))
        p.drawLine(QPointF(cx + 4, cy - 4), QPointF(cx - 4, cy + 4))


class PopupDialog(QDialog):

    def __init__(self, parent=None, title="", width=400):
        super().__init__(parent)
        self.setWindowFlag(Qt.FramelessWindowHint, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setStyleSheet(theme.stylesheet())
        self._drag = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        bar = QFrame()
        bar.setObjectName("DlgTitle")
        bar.setFixedHeight(40)
        blay = QHBoxLayout(bar)
        blay.setContentsMargins(16, 0, 0, 0)
        blay.setSpacing(0)
        lb = QLabel(title)
        lb.setObjectName("DlgTitleText")
        blay.addWidget(lb)
        blay.addStretch(1)
        self.btn_close = _DlgClose()
        self.btn_close.clicked.connect(self.reject)
        blay.addWidget(self.btn_close)
        root.addWidget(bar)

        self.body = QVBoxLayout()
        self.body.setContentsMargins(20, 18, 20, 4)
        self.body.setSpacing(12)
        root.addLayout(self.body)

        self.buttons = QHBoxLayout()
        self.buttons.setContentsMargins(20, 10, 20, 16)
        self.buttons.setSpacing(8)
        self.buttons.addStretch(1)
        root.addLayout(self.buttons)

        self.setMinimumWidth(width)
        self._bar = bar

    def add_button(self, text, primary=False):
        b = QPushButton(text)
        b.setObjectName("Primary" if primary else "Ghost")
        b.setFixedSize(96, 32)
        b.setStyleSheet("min-height: 30px; max-height: 30px; border-radius: 7px;")
        b.setCursor(Qt.PointingHandCursor)
        self.buttons.addWidget(b)
        return b

    def showEvent(self, e):
        _round_popup(self)
        super().showEvent(e)

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.C_BG))

    def mousePressEvent(self, e):
        pos = e.position().toPoint()
        if e.button() == Qt.LeftButton and pos.y() < 40:
            self._drag = pos
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            self.move(self.pos() + e.position().toPoint() - self._drag)
            e.accept()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        self._drag = None
        super().mouseReleaseEvent(e)


def _make_check(checked, center=False):
    cb = QCheckBox()
    cb.setObjectName("CellCheck")
    cb.setChecked(bool(checked))
    if not center:
        return cb
    host = QWidget()
    lay = QHBoxLayout(host)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setAlignment(Qt.AlignCenter)
    lay.addWidget(cb)
    host.isChecked = cb.isChecked
    host.setChecked = cb.setChecked
    host.box = cb
    return host
