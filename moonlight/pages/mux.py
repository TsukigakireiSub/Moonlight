from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import (QPointF, QRectF, Qt, QThreadPool, Signal)

from PySide6.QtGui import (QColor, QIcon, QIntValidator, QPainter, QPen, QPixmap)

from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QFileDialog,
                               QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QPushButton, QSpinBox, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from ..core_mux import (ALL_EXTS, AUDIO_EXTS, SUB_EXTS, VIDEO_EXTS, Track,
                        collect_media, mux_mkv, mux_mp4, scan_tracks,
                        scan_tracks_ex, unique_path)

from ..media import (LANG_CHOICES, identify, lang_codes, lang_display,
                     lang_match)

from ..tools import human_size
from ..ui import theme
from ..ui.page import Page
from ..ui.colwidth import setup_table
from ..ui.widgets import (Card, HeightStack, ListWithRemove, PathRow, SectionTitle,
                          Task, _RowDelegate, _make_check)

COLS = ["", "类型", "编码", "轨道名", "语言", "默认", "强制", "延迟", "来源"]

SRC_MARKS = [
    QColor(64, 126, 226),
    QColor(224, 137, 34),
    QColor(46, 168, 96),
    QColor(155, 92, 214),
    QColor(214, 78, 78),
    QColor(38, 152, 152),
    QColor(176, 152, 32),
    QColor(128, 128, 140),
]


def _swatch(color):
    S = 4
    side = 12 * S
    pm = QPixmap(side, side)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    p.drawRoundedRect(0, 0, side, side, 3 * S, 3 * S)
    p.end()
    pm.setDevicePixelRatio(S)
    return QIcon(pm)


FONT_EXTS = {".ttf", ".otf", ".ttc", ".woff", ".woff2", ".otc", ".pfb", ".pfa"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tif", ".tiff"}

ATTACH_EXTS = FONT_EXTS | IMAGE_EXTS


def attach_kind(name, mime=""):
    m = (mime or "").lower()
    ext = Path(name).suffix.lower()
    if "font" in m or ext in FONT_EXTS:
        return "字体"
    if m.startswith("image/") or ext in IMAGE_EXTS:
        return "图片"
    return "其他"


LIST_ROWS = 7


def list_body_height(table, rows=LIST_ROWS):
    head = table.horizontalHeader().height()
    if head <= 0:
        head = table.horizontalHeader().sizeHint().height()
    row = table.verticalHeader().defaultSectionSize()
    if row <= 0:
        row = table.sizeHintForRow(0)
    if row <= 0:
        row = 28
    return head + row * rows + 4


class LangCombo(QComboBox):

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setEditable(True)
        self.setFixedHeight(24)
        self.setMinimumWidth(96)
        self.setFrame(False)
        self._apply_theme()
        for entry in LANG_CHOICES:
            self.addItem(lang_display(entry), lang_codes(entry)[0])
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("语言，可下拉选择，也可以直接输入代码，"
                        "例如 zh / ja / en")
        self.lineEdit().setPlaceholderText("语言")
        self.lineEdit().editingFinished.connect(self._resolve_typed)
        self.currentIndexChanged.connect(self._on_index_changed)
        self._resolving = False

    def _apply_theme(self):
        self.setStyleSheet(
            "QComboBox { border: none; background: transparent;"
            " padding: 0 2px 0 4px; color: %s; }"
            "QComboBox:hover { background: %s; color: %s;"
            " border-radius: 5px; }"
            "QComboBox QLineEdit { background: transparent; border: none;"
            " padding: 0; color: %s; }"
            % (theme.C_TEXT, theme.C_SELECT_BG, theme.C_SELECT_TX, theme.C_TEXT))

    def showEvent(self, e):
        super().showEvent(e)
        self._apply_theme()

    def _on_index_changed(self, _idx):
        if self._resolving:
            return
        self._sync_edit_text()

    def _sync_edit_text(self):
        idx = self.currentIndex()
        if idx < 0:
            return
        entry = lang_match(self.itemData(idx) or "")
        if entry is None:
            return
        self._resolving = True
        try:
            self.setEditText(lang_display(entry))
        finally:
            self._resolving = False

    def _resolve_typed(self):
        text = self.currentText().strip()
        if not text:
            return
        entry = None
        for cand in LANG_CHOICES:
            if lang_display(cand) == text or cand[0] == text:
                entry = cand
                break
        if entry is None:
            entry = lang_match(text)
        if entry is None:
            return
        idx = self.findData(lang_codes(entry)[0])
        if idx >= 0:
            self.setCurrentIndex(idx)
            self._sync_edit_text()

    def set_code(self, code):
        code = (code or "").strip()
        entry = lang_match(code)
        if entry is not None:
            idx = self.findData(lang_codes(entry)[0])
            if idx >= 0:
                self.setCurrentIndex(idx)
                return
        if not code:
            idx = self.findData("und")
            if idx >= 0:
                self.setCurrentIndex(idx)
                return
        self.setEditText(code)

    def code(self):
        text = self.currentText().strip()
        entry = None
        for cand in LANG_CHOICES:
            if lang_display(cand) == text or cand[0] == text:
                entry = cand
                break
        if entry is None:
            entry = lang_match(text)
        if entry is not None:
            return lang_codes(entry)[0]
        return text or "und"


class TrackTable(QTableWidget):


    def __init__(self, parent=None):
        super().__init__(0, len(COLS), parent)
        self.setHorizontalHeaderLabels(COLS)
        self.verticalHeader().setVisible(False)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setEditTriggers(QAbstractItemView.DoubleClicked
                             | QAbstractItemView.SelectedClicked)
        self.tracks = []
        self._files = []

        setup_table(self, "mux_track",
                    ((0, 34), (1, 58), (2, 180), (3, 140), (4, 164),
                     (5, 48), (6, 48), (7, 62), (8, 140)),
                    grow_col=8)
        self.fit_height()

    def fit_height(self):
        self.setFixedHeight(list_body_height(self))

    def showEvent(self, e):
        super().showEvent(e)
        need = list_body_height(self)
        if need != self.height():
            self.setFixedHeight(need)

    def _snapshot(self):
        snap = {}
        for r in range(self.rowCount()):
            if r >= len(self.tracks):
                break
            tr = self.tracks[r]
            cb = self.cellWidget(r, 0)
            key = (os.path.normcase(tr.file_path), tr.tid, tr.kind)
            snap[key] = {
                "enabled": cb.isChecked() if cb else tr.enabled,
                "name": tr.name,
                "language": tr.language,
                "default_track": tr.default_track,
                "forced": tr.forced,
                "delay_ms": tr.delay_ms,
            }
        return snap

    def _restore(self, tracks, snap):
        for tr in tracks:
            key = (os.path.normcase(tr.file_path), tr.tid, tr.kind)
            old = snap.get(key)
            if old is None:
                continue
            tr.enabled = old["enabled"]
            tr.name = old["name"]
            tr.language = old["language"]
            tr.default_track = old["default_track"]
            tr.forced = old["forced"]
            tr.delay_ms = old["delay_ms"]
        return tracks

    def load(self, tracks):
        snap = self._snapshot() if self.rowCount() else {}
        self.tracks = self._restore(list(tracks), snap)
        self._files = []
        for t in self.tracks:
            if t.file_path not in self._files:
                self._files.append(t.file_path)
        self.setRowCount(0)
        self._ch_row = -1
        for tr in self.tracks:
            self._add_row(tr)
        self.fit_height()

    def _mark_color(self, file_path):
        try:
            i = self._files.index(file_path)
        except ValueError:
            return SRC_MARKS[0]
        return SRC_MARKS[i % len(SRC_MARKS)]

    def _add_row(self, tr):
        r = self.rowCount()
        self.insertRow(r)
        mark = self._mark_color(tr.file_path)
        first = r == 0 or self.tracks[r - 1].file_path != tr.file_path

        cb = _make_check(tr.enabled)
        cb.setToolTip("取消勾选就不封装这条轨道")
        self.setCellWidget(r, 0, cb)

        cell = QTableWidgetItem({"video": "视频", "audio": "音频",
                                 "subtitle": "字幕"}.get(tr.kind, "其他"))
        cell.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        self.setItem(r, 1, cell)

        codec = QTableWidgetItem(_swatch(mark), tr.codec or "")
        codec.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        codec.setToolTip(tr.codec or "")
        self.setItem(r, 2, codec)

        name = QTableWidgetItem(tr.name)
        name.setToolTip("轨道名，例如「简体中文」")
        self.setItem(r, 3, name)

        cmb = LangCombo()
        cmb.set_code(tr.language or "und")
        self.setCellWidget(r, 4, cmb)

        for col, val in ((5, tr.default_track), (6, tr.forced)):
            w = _make_check(val, center=True)
            w.setToolTip("默认轨道" if col == 5 else "强制显示")
            self.setCellWidget(r, col, w)

        sp = QLineEdit(str(int(tr.delay_ms)))
        sp.setObjectName("CellEdit")
        sp.setValidator(QIntValidator(-600000, 600000, sp))
        sp.setFixedHeight(22)
        sp.setAlignment(Qt.AlignCenter)
        sp.setToolTip("正数延后、负数提前，单位毫秒")
        self.setCellWidget(r, 7, sp)

        src = QTableWidgetItem(Path(tr.file_path).name)
        src.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        src.setToolTip(tr.file_path)
        if first:
            f = src.font()
            f.setBold(True)
            src.setFont(f)
        self.setItem(r, 8, src)

        self.setRowHeight(r, 28)

    def set_chapters(self, count, from_files=0, checked=True):
        self._ch_row = -1
        if count <= 0:
            return
        r = self.rowCount()
        self.insertRow(r)
        cb = _make_check(checked)
        cb.setToolTip("取消勾选就不把章节写进成品")
        self.setCellWidget(r, 0, cb)
        for col, text in ((1, "章节"), (2, f"{count} 个条目"), (3, "")):
            cell = QTableWidgetItem(text)
            cell.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            self.setItem(r, col, cell)
        for col in (4, 5, 6, 7):
            blank = QTableWidgetItem("")
            blank.setFlags(Qt.ItemIsEnabled)
            self.setItem(r, col, blank)
        src_cell = QTableWidgetItem("来自源文件")
        src_cell.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        self.setItem(r, 8, src_cell)
        self.setRowHeight(r, 28)
        self._ch_row = r
        self.fit_height()

    def chapters_kept(self):
        r = getattr(self, "_ch_row", -1)
        if r < 0 or r >= self.rowCount():
            return None
        cb = self.cellWidget(r, 0)
        return bool(cb and cb.isChecked())

    def collect(self):
        out = []
        ch_row = getattr(self, "_ch_row", -1)
        for r, tr in enumerate(self.tracks):
            if r >= self.rowCount() or r == ch_row:
                continue
            cb = self.cellWidget(r, 0)
            tr.enabled = bool(cb and cb.isChecked())
            item = self.item(r, 3)
            tr.name = (item.text() if item else "").strip()
            cmb = self.cellWidget(r, 4)
            if isinstance(cmb, LangCombo):
                tr.language = cmb.code()
            for col, attr in ((5, "default_track"), (6, "forced")):
                w = self.cellWidget(r, col)
                setattr(tr, attr, bool(w and w.isChecked()))
            sp = self.cellWidget(r, 7)
            if sp is not None:
                txt = sp.text().strip()
                tr.delay_ms = int(txt) if txt not in ("", "-") else 0
            out.append(tr)
        return out

    def set_all(self, enabled):
        for r in range(self.rowCount()):
            cb = self.cellWidget(r, 0)
            if cb:
                cb.setChecked(enabled)


class SourceList(QListWidget):

    remove_at = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("FileList")
        self.setSelectionMode(QAbstractItemView.NoSelection)
        self.setFocusPolicy(Qt.NoFocus)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setStyleSheet("QListWidget#FileList { background: transparent; }")
        self.setMouseTracking(True)
        self.setItemDelegate(_RowDelegate(self))
        self._hover_row = -1

    def _row_x(self, pos):
        idx = self.indexAt(pos)
        if not idx.isValid():
            return -1
        rect = self.visualRect(idx)
        if rect.height() <= 0:
            return -1
        hot = QRectF(rect.right() - _RowDelegate.X_PAD - _RowDelegate.X_W,
                     rect.top(), _RowDelegate.X_W, rect.height())
        return idx.row() if hot.contains(QPointF(pos)) else -1

    def mouseMoveEvent(self, e):
        row = self._row_x(e.position().toPoint())
        if row != self._hover_row:
            for r in (self._hover_row, row):
                it = self.item(r) if r >= 0 else None
                if it is not None:
                    it.setData(Qt.UserRole + 1, r == row)
            self._hover_row = row
            self.setCursor(Qt.PointingHandCursor if row >= 0
                           else Qt.ArrowCursor)
            self.viewport().update()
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
        row = self._row_x(e.position().toPoint())
        if row >= 0:
            self.remove_at.emit(row)
            return
        super().mousePressEvent(e)

    def load(self, files):
        self.clear()
        for i, f in enumerate(files):
            p = Path(f)
            try:
                size = human_size(p.stat().st_size)
            except Exception:
                size = ""
            it = QListWidgetItem(_swatch(SRC_MARKS[i % len(SRC_MARKS)]), p.name)
            it.setToolTip(f)
            if size:
                it.setText(f"{p.name}    {size}")
            self.addItem(it)


class AttachList(QTableWidget):

    files_dropped = Signal(list)

    MIN_ROWS = LIST_ROWS

    def __init__(self, parent=None):
        super().__init__(0, 5, parent)
        self.setObjectName("FileList")
        self.setHorizontalHeaderLabels(["", "附件", "类型", "大小", "来源"])
        self.verticalHeader().setVisible(False)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setShowGrid(False)
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        self._hover_drop = False

        hh = self.horizontalHeader()
        hh.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        setup_table(self, "mux_attach",
                    ((0, 36), (1, 220), (2, 80), (3, 90), (4, 380)))
        self.fit_height()

    def fit_height(self):
        self.setFixedHeight(list_body_height(self, self.MIN_ROWS))

    def showEvent(self, e):
        super().showEvent(e)
        need = list_body_height(self, self.MIN_ROWS)
        if need != self.height():
            self.setFixedHeight(need)

    def _drop_files(self, md):
        out = []
        for u in md.urls():
            if not u.isLocalFile():
                continue
            p = Path(u.toLocalFile())
            if p.is_file():
                if p.suffix.lower() in ATTACH_EXTS:
                    out.append(str(p))
            elif p.is_dir():
                try:
                    for it in sorted(p.iterdir(), key=lambda q: q.name.lower()):
                        if it.is_file() and it.suffix.lower() in ATTACH_EXTS:
                            out.append(str(it))
                except OSError:
                    continue
        return out

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() and self._drop_files(e.mimeData()):
            self._hover_drop = True
            self.viewport().update()
            e.acceptProposedAction()
            return
        super().dragEnterEvent(e)

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls() and self._drop_files(e.mimeData()):
            e.acceptProposedAction()
            return
        super().dragMoveEvent(e)

    def dragLeaveEvent(self, e):
        self._hover_drop = False
        self.viewport().update()
        super().dragLeaveEvent(e)

    def dropEvent(self, e):
        self._hover_drop = False
        self.viewport().update()
        got = self._drop_files(e.mimeData()) if e.mimeData().hasUrls() else []
        if got:
            e.acceptProposedAction()
            self.files_dropped.emit(got)
            return
        super().dropEvent(e)

    def paintEvent(self, e):
        super().paintEvent(e)
        if self._hover_drop:
            p = QPainter(self.viewport())
            p.setRenderHint(QPainter.Antialiasing, True)
            pen = QPen(theme.C_ACCENT)
            pen.setWidthF(1.4)
            pen.setStyle(Qt.DashLine)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(self.viewport().rect()).adjusted(2, 2, -2, -2),
                              6, 6)
            p.end()

    def add_attach(self, name, path, tooltip, checked=True, from_src="",
                   size="", kind=""):
        r = self.rowCount()
        self.insertRow(r)

        cb = _make_check(checked, center=True)
        cb.setToolTip("勾上的附件才会写进成品")
        self.setCellWidget(r, 0, cb)

        it = QTableWidgetItem(name)
        it.setData(Qt.UserRole, path)
        it.setData(Qt.UserRole + 1, from_src)
        it.setToolTip(tooltip)
        self.setItem(r, 1, it)

        kd = QTableWidgetItem(_swatch(self._src_mark(from_src)), kind)
        kd.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        kd.setToolTip(kind)
        self.setItem(r, 2, kd)

        sz = QTableWidgetItem(size)
        sz.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        sz.setToolTip(size)
        sz.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.setItem(r, 3, sz)

        src = QTableWidgetItem(Path(from_src).name if from_src else "新增")
        src.setToolTip(from_src or "自己添加的附件")
        src.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        self.setItem(r, 4, src)

        self.fit_height()

    def _src_mark(self, from_src):
        if not from_src:
            return SRC_MARKS[-1]
        files = list(getattr(self, "src_files", None) or [])
        try:
            i = files.index(from_src)
        except ValueError:
            return SRC_MARKS[-1]
        return SRC_MARKS[i % len(SRC_MARKS)]

    def _box(self, r):
        w = self.cellWidget(r, 0)
        if w is None:
            return None
        return getattr(w, "box", w)

    def checked_paths(self):
        out = []
        for i in range(self.rowCount()):
            it = self.item(i, 1)
            box = self._box(i)
            path = it.data(Qt.UserRole) if it else None
            if path and box and box.isChecked():
                out.append(str(path))
        return out

    def has_source_attachments(self):
        return any(self.item(i, 1).data(Qt.UserRole + 1)
                   for i in range(self.rowCount()))

    def keep_source(self):
        for i in range(self.rowCount()):
            it = self.item(i, 1)
            box = self._box(i)
            if it.data(Qt.UserRole + 1) and box and box.isChecked():
                return True
        return False

    def count_of(self, from_src):
        return sum(1 for i in range(self.rowCount())
                   if bool(self.item(i, 1).data(Qt.UserRole + 1)) == from_src)

    def set_all(self, checked):
        for i in range(self.rowCount()):
            box = self._box(i)
            if box is not None:
                box.setChecked(checked)


class _MuxTabBase(QWidget):

    def _err(self, msg):
        self.lb_state.setText(msg)
        self.page.progress.set_status(msg, "err")
        self.page.progress.setVisible(True)

    def _on_progress(self, pct, txt):
        self.page.progress.set_progress(pct)
        self.page.progress.set_status(txt)

    def _on_done(self, result):
        self.page.end_busy()
        self.btn_run.setEnabled(True)
        ok, msg = result
        if ok:
            self.page.progress.set_progress(100)
            self.page.progress.set_status(f"封装完成 · {Path(msg).name}", "ok")
            self.lb_state.setText("封装完成")
        else:
            self.page.progress.set_status(msg, "err")
            self.lb_state.setText("封装失败")
        self.page.progress.setVisible(True)

    def _on_failed(self, msg):
        self.page.end_busy()
        self.btn_run.setEnabled(True)
        self.page.progress.set_status(f"出错：{msg}", "err")
        self.page.progress.setVisible(True)
        self.lb_state.setText("出错")


class MkvTab(_MuxTabBase):

    def __init__(self, page, parent=None):
        super().__init__(parent)
        self.page = page
        self.files = []
        self._title_manual = False

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)

        c1 = Card()
        b = c1.body()
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(SectionTitle("源文件"))
        self.lb_files = QLabel("0 个文件")
        self.lb_files.setObjectName("Hint")
        head.addWidget(self.lb_files)
        head.addStretch(1)
        for text, slot in (("添加文件", self.pick_files),
                           ("添加文件夹", self.pick_folder),
                           ("移除选中", self.remove_selected),
                           ("清空", self.clear)):
            btn = QPushButton(text)
            btn.setObjectName("Mini")
            btn.setFixedHeight(24)
            btn.clicked.connect(slot)
            head.addWidget(btn)
        b.addLayout(head)

        self.src_list = SourceList()
        self.src_list.setFixedHeight(108)
        self.src_list.setToolTip(
            "每个文件的颜色与下方「轨道」表里一致；点行尾的 ✕ 移除该文件")
        self.src_list.remove_at.connect(self.remove_row)
        b.addWidget(self.src_list)
        root.addWidget(c1)

        c2 = Card()
        b = c2.body()
        th = QHBoxLayout()
        th.setSpacing(8)
        th.addWidget(SectionTitle("轨道"))
        self.lb_tracks = QLabel("0 条")
        self.lb_tracks.setObjectName("Hint")
        th.addWidget(self.lb_tracks)
        th.addStretch(1)
        for text, slot in (("全选", lambda: self.table.set_all(True)),
                           ("全不选", lambda: self.table.set_all(False))):
            btn = QPushButton(text)
            btn.setObjectName("Mini")
            btn.setFixedSize(60, 24)
            btn.clicked.connect(slot)
            th.addWidget(btn)
        b.addLayout(th)

        self.table = TrackTable()
        b.addWidget(self.table)

        self.lb_ch = QLabel("")
        self.lb_ch.setObjectName("Hint")
        self.lb_ch.setWordWrap(True)
        b.addWidget(self.lb_ch)

        row_ch = QHBoxLayout()
        row_ch.setSpacing(8)
        lb_chf = QLabel("章节文件")
        lb_chf.setObjectName("FieldLabel")
        lb_chf.setFixedWidth(60)
        row_ch.addWidget(lb_chf)
        self.ed_chapters = QLineEdit()
        self.ed_chapters.setPlaceholderText(
            "可选；支持 .xml / .txt / .cue / .ogm，留空则沿用源文件的章节")
        row_ch.addWidget(self.ed_chapters, 1)
        self.btn_ch_pick = QPushButton("浏览")
        self.btn_ch_pick.setObjectName("Browse")
        self.btn_ch_pick.setFixedSize(52, 24)
        self.btn_ch_pick.setCursor(Qt.PointingHandCursor)
        self.btn_ch_pick.clicked.connect(self._pick_chapters)
        row_ch.addWidget(self.btn_ch_pick)
        btn_chc = QPushButton("✕")
        btn_chc.setObjectName("Tiny")
        btn_chc.setFixedSize(24, 24)
        btn_chc.setToolTip("清除这一栏")
        btn_chc.setCursor(Qt.PointingHandCursor)
        btn_chc.clicked.connect(lambda: self.ed_chapters.clear())
        row_ch.addWidget(btn_chc)
        b.addLayout(row_ch)
        root.addWidget(c2, 1)

        c3 = Card()
        b = c3.body()
        self.row_out = PathRow("输出文件", "默认为「原名_封装.mkv」", "save",
                               "Matroska (*.mkv)")
        b.addWidget(self.row_out)

        opts = QHBoxLayout()
        opts.setSpacing(14)
        opts.addWidget(QLabel("文件标题"))
        self.ed_title = QLineEdit()
        self.ed_title.setPlaceholderText("写入 MKV 的文件标题，可留空")
        self.ed_title.setToolTip(
            "对应 mkvmerge 的 --title，会显示在播放器的「媒体信息 → 标题」里。"
            "选好源文件后会自动带出它自带的标题；清空这一栏，成品就不带标题。"
            "它改的是整个 MKV 的名字，不是某条轨道的名字。")
        self.ed_title.textEdited.connect(self._mark_title)
        opts.addWidget(self.ed_title, 1)
        b.addLayout(opts)

        att_head = QHBoxLayout()
        att_head.setSpacing(8)
        lb_att = QLabel("附件")
        lb_att.setObjectName("FieldLabel")
        att_head.addWidget(lb_att)
        self.lb_att = QLabel("0 个")
        self.lb_att.setObjectName("Hint")
        att_head.addWidget(self.lb_att)
        att_head.addStretch(1)
        for text, slot in (("全选", lambda: self.list_att.set_all(True)),
                           ("全不选", lambda: self.list_att.set_all(False)),
                           ("清空新增", self._clear_added_attach)):
            btn = QPushButton(text)
            btn.setObjectName("Mini")
            btn.setFixedHeight(24)
            if text != "清空新增":
                btn.setFixedWidth(60)
            btn.clicked.connect(slot)
            att_head.addWidget(btn)
        b.addLayout(att_head)

        self.list_att = AttachList()
        self.list_att.setToolTip(
            "勾上的附件才会写进成品；源文件自带的用文件名标出，"
            "自己加的排在后面。把字体等文件直接拖进这里即可添加")
        self.list_att.files_dropped.connect(self._add_attach_files)
        b.addWidget(self.list_att)
        root.addWidget(c3)

        foot = QHBoxLayout()
        foot.setSpacing(10)
        self.lb_state = QLabel("等待添加文件")
        self.lb_state.setObjectName("Status")
        foot.addWidget(self.lb_state, 1)
        self.btn_run = QPushButton("开始封装")
        self.btn_run.setObjectName("Primary")
        self.btn_run.setFixedSize(126, 40)
        self.btn_run.clicked.connect(self.run)
        foot.addWidget(self.btn_run)
        host = QWidget()
        host.setLayout(foot)
        root.addWidget(host)

    def pick_files(self):
        filt = "媒体文件 (" + " ".join(f"*{e}" for e in sorted(ALL_EXTS)) + ")"
        got, _ = QFileDialog.getOpenFileNames(self, "选择文件",
                                              str(Path.home()), filt)
        if got:
            self.add_paths(got)

    def pick_folder(self):
        d = QFileDialog.getExistingDirectory(self, "选择文件夹",
                                             str(Path.home()))
        if d:
            self.add_paths([d])

    def add_paths(self, paths):
        got = collect_media(paths)
        if not got:
            self.lb_state.setText("没有找到可用的媒体文件")
            return
        exist = {os.path.normcase(str(f)) for f in self.files}
        added = 0
        for f in got:
            if os.path.normcase(str(f)) in exist:
                continue
            self.files.append(str(f))
            exist.add(os.path.normcase(str(f)))
            added += 1
        if added:
            self.reload_tracks()
        self.lb_state.setText(
            f"已加入 {len(self.files)} 个文件" if self.files else "等待添加文件")

    def remove_row(self, row):
        if 0 <= row < len(self.files):
            self.files.pop(row)
            self.reload_tracks()
            self.lb_state.setText(
                f"已加入 {len(self.files)} 个文件" if self.files
                else "等待添加文件")

    def remove_selected(self):
        row = self.src_list.currentRow()
        if row < 0 or row >= len(self.files):
            self.lb_state.setText("请先在源文件列表里点一下要移除的文件")
            return
        self.files.pop(row)
        self.reload_tracks()

    def reload_tracks(self):
        mkvmerge = self.page.tools.get("mkvmerge")
        tracks = []
        titles = []
        for f in self.files:
            try:
                got, title = scan_tracks_ex(mkvmerge, f)
            except Exception:
                continue
            tracks.extend(got)
            titles.append(title)
        self.table.load(tracks)
        self.src_list.load(self.files)
        self._load_attachments()
        self._load_chapters()
        self._load_source_title(titles)
        self.lb_files.setText(f"{len(self.files)} 个文件")
        self.lb_tracks.setText(f"{len(tracks)} 条轨道")
        if self.files and not self.row_out.value():
            p = Path(self.files[0])
            self.row_out.set_value(str(unique_path(p.parent / f"{p.stem}_封装.mkv")))

    def _load_source_title(self, titles):
        if self._title_manual:
            return
        self.ed_title.setText(next((t for t in titles if t), ""))

    def _pick_chapters(self):
        got, _ = QFileDialog.getOpenFileName(
            self, "选择章节文件", str(Path.home()),
            "章节 (*.xml *.txt *.cue *.ogm);;所有文件 (*)")
        if got:
            self.ed_chapters.setText(got)

    def _add_attach_files(self, paths):
        exist = set()
        for i in range(self.list_att.rowCount()):
            it = self.list_att.item(i, 1)
            if it is not None and not it.data(Qt.UserRole + 1):
                exist.add(os.path.normcase(str(it.data(Qt.UserRole) or "")))

        added = 0
        skipped = 0
        for g in paths:
            p = Path(g)
            if p.suffix.lower() not in ATTACH_EXTS:
                skipped += 1
                continue
            key = os.path.normcase(str(g))
            if key in exist:
                continue
            exist.add(key)
            size = p.stat().st_size if p.is_file() else 0
            self.list_att.add_attach(
                p.name, g, str(g), True, from_src="",
                size=human_size(size), kind=attach_kind(p.name))
            added += 1
        self._sync_att_count()
        if added:
            self.page.status(f"已添加 {added} 个附件", "ok")
        if skipped:
            self.page.status(
                f"已跳过 {skipped} 个不支持的文件，附件只收字体与图片", "err")

    def _clear_added_attach(self):
        for i in range(self.list_att.rowCount() - 1, -1, -1):
            it = self.list_att.item(i, 1)
            if it and not it.data(Qt.UserRole + 1):
                self.list_att.removeRow(i)
        self.list_att.fit_height()
        self._sync_att_count()

    def _sync_att_count(self):
        total = self.list_att.rowCount()
        self.lb_att.setText(f"{total} 个")

    def _load_attachments(self):
        self.list_att.setRowCount(0)
        self.list_att.src_files = list(self.files)
        mkvmerge = self.page.tools.get("mkvmerge")
        seen = set()
        for f in self.files:
            data = identify(mkvmerge, f)
            for a in data.get("attachments") or []:
                name = a.get("file_name") or a.get("name") or "附件"
                key = (f, name)
                if key in seen:
                    continue
                seen.add(key)
                size = a.get("size")
                mime = a.get("content_type", "")
                self.list_att.add_attach(
                    name, "", f"来自 {f}\n"
                              f"类型 {mime or '未知'}",
                    True, from_src=f,
                    size=human_size(size) if size else "",
                    kind=attach_kind(name, mime))
        self.list_att.fit_height()
        self._sync_att_count()

    def _load_chapters(self):
        mkvmerge = self.page.tools.get("mkvmerge")
        total = 0
        for f in self.files:
            data = identify(mkvmerge, f)
            total += len(data.get("chapter_list") or [])
        keep = self.table.chapters_kept()
        if keep is None:
            keep = True
        if total:
            self.table.set_chapters(total, from_files=len(self.files), checked=keep)
            self.lb_ch.setText(
                f"源文件自带 {total} 个章节，已在轨道表末尾列出；"
                f"取消那一行的勾选就不会写进成品")
        elif self.files:
            self.lb_ch.setText("这些源文件里没有章节")
        else:
            self.lb_ch.setText("")

    def _extra_attachments(self):
        return self.list_att.checked_paths()

    def clear(self):
        self.files = []
        self._title_manual = False
        self.table.load([])
        self.src_list.load([])
        self.lb_files.setText("0 个文件")
        self.lb_tracks.setText("0 条轨道")
        self.list_att.setRowCount(0)
        self.list_att.fit_height()
        self.lb_att.setText("0 个")
        self.lb_ch.setText("")
        self.ed_chapters.clear()
        self.ed_title.clear()
        self.row_out.set_value("")
        self.lb_state.setText("等待添加文件")

    def _mark_title(self, *_):
        self._title_manual = True

    def collect_tracks(self):
        if not self.files:
            return None, "请先添加要封装的文件"
        tracks = [t for t in self.table.collect() if t.enabled]
        if not tracks:
            return None, "至少要勾选一条轨道"
        return tracks, ""

    def run(self):
        if self.page._busy:
            return
        try:
            self._run()
        except Exception as e:
            self._err(f"无法开始：{e}")

    def _run(self):
        tracks, err = self.collect_tracks()
        if err:
            self._err(err)
            return
        out = self.row_out.value().strip()
        if not out:
            self._err("请指定输出文件")
            return
        if Path(out).suffix.lower() != ".mkv":
            out = str(Path(out).with_suffix(".mkv"))

        tools = dict(self.page.tools)
        kept = self.table.chapters_kept()
        keep_chapters = True if kept is None else kept
        opts = dict(no_chapters=not keep_chapters,
                    title=self.ed_title.text().strip(),
                    chapters_file=self.ed_chapters.text().strip(),
                    keep_attachments=self.list_att.keep_source(),
                    attach_files=self._extra_attachments())

        self.page.set_busy(True, "正在封装 MKV…")
        self.btn_run.setEnabled(False)

        def work(report, stopped):
            return mux_mkv(tools, tracks, out,
                           progress=lambda pct, txt: report(pct, txt), **opts)

        t = Task(work)
        t.signals.progress.connect(self._on_progress)
        t.signals.done.connect(self._on_done)
        t.signals.failed.connect(self._on_failed)
        QThreadPool.globalInstance().start(t)


class Mp4Tab(_MuxTabBase):

    def __init__(self, page, parent=None):
        super().__init__(parent)
        self.page = page

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        c = Card()
        b = c.body()
        b.addWidget(SectionTitle("选择轨道来源"))
        self.row_v = PathRow("视频", "选择视频文件（留空表示只要音频）", "file",
                             "视频 (*" + " *".join(sorted(VIDEO_EXTS)) + ")")
        self.row_a = PathRow("音频", "可选，选择要合进去的音频", "file",
                             "音频 (*" + " *".join(sorted(AUDIO_EXTS)) + ")")
        self.row_s = PathRow("字幕", "可选，MP4 里会转成可开关的字幕轨", "file",
                             "字幕 (*.ass *.ssa *.srt *.vtt)")
        for r in (self.row_v, self.row_a, self.row_s):
            b.addWidget(r)
        self.lb_note = QLabel("全程流复制，不重新编码，画质与音质无损。")
        self.lb_note.setObjectName("Hint")
        b.addWidget(self.lb_note)
        lay.addWidget(c)

        c2 = Card()
        b = c2.body()
        self.row_out = PathRow("输出文件", "默认为「原名_Mux.mp4」", "save",
                               "MP4 (*.mp4)")
        b.addWidget(self.row_out)
        lay.addWidget(c2)

        lay.addStretch(1)

        foot = QHBoxLayout()
        foot.setSpacing(10)
        self.lb_state = QLabel("等待选择文件")
        self.lb_state.setObjectName("Status")
        foot.addWidget(self.lb_state, 1)
        self.btn_run = QPushButton("开始封装")
        self.btn_run.setObjectName("Primary")
        self.btn_run.setFixedSize(126, 40)
        self.btn_run.clicked.connect(self.run)
        foot.addWidget(self.btn_run)
        host = QWidget()
        host.setLayout(foot)
        lay.addWidget(host)

        self._out_manual = False
        self.row_out.edit.textEdited.connect(self._mark_out)
        self.row_v.changed.connect(self._auto_out)

    def _mark_out(self, *_):
        self._out_manual = True

    def _auto_out(self, path):
        if not path or self._out_manual:
            return
        p = Path(path)
        self.row_out.set_value(str(unique_path(p.parent / f"{p.stem}_Mux.mp4")))
        self._out_manual = False

    def run(self):
        if self.page._busy:
            return
        try:
            self._run()
        except Exception as e:
            self._err(f"无法开始：{e}")

    def _run(self):
        v = self.row_v.value().strip()
        a = self.row_a.value().strip()
        s = self.row_s.value().strip()
        if not v and not a:
            self._err("至少要选择视频或音频")
            return
        out = self.row_out.value().strip()
        if not out:
            base = Path(v or a)
            out = str(unique_path(base.parent / f"{base.stem}_Mux.mp4"))
        if Path(out).suffix.lower() != ".mp4":
            out = str(Path(out).with_suffix(".mp4"))

        tools = dict(self.page.tools)
        self.page.set_busy(True, "正在封装 MP4…")
        self.btn_run.setEnabled(False)

        def work(report, stopped):
            return mux_mp4(tools, v, a, out, subtitle_path=s,
                           progress=lambda pct, txt: report(pct, txt))

        t = Task(work)
        t.signals.progress.connect(self._on_progress)
        t.signals.done.connect(self._on_done)
        t.signals.failed.connect(self._on_failed)
        QThreadPool.globalInstance().start(t)


class MuxPage(Page):
    title = "封装"
    desc = "可处理 MKV、MP4 文件，复制流不转码"

    def build(self):
        seg = QWidget()
        sl = QHBoxLayout(seg)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(6)
        self.btn_mkv = QPushButton("MKV 封装")
        self.btn_mp4 = QPushButton("MP4 封装")
        for b in (self.btn_mkv, self.btn_mp4):
            b.setObjectName("Seg")
            b.setCheckable(True)

            b.setCursor(Qt.PointingHandCursor)
            sl.addWidget(b)
        self.btn_mkv.setChecked(True)
        self.btn_mkv.clicked.connect(lambda: self.switch(0))
        self.btn_mp4.clicked.connect(lambda: self.switch(1))
        sl.addStretch(1)
        self.add_fixed(seg)

        self.stack = HeightStack()
        self.mkv = MkvTab(self)
        self.mp4 = Mp4Tab(self)
        self.stack.addWidget(self.mkv)
        self.stack.addWidget(self.mp4)
        self.body.addWidget(self.stack)
        self.body.addStretch(1)
        self.stack.relayout()

    def switch(self, index):
        if self._busy and self.progress.isVisible():
            self.btn_mkv.setChecked(self.stack.currentIndex() == 0)
            self.btn_mp4.setChecked(self.stack.currentIndex() == 1)
            return
        self.stack.setCurrentIndex(index)
        self.stack.relayout()
        self.btn_mkv.setChecked(index == 0)
        self.btn_mp4.setChecked(index == 1)
        if hasattr(self, "content"):
            self.content.updateGeometry()

    def accept_exts(self):
        return ALL_EXTS

    def take_paths(self, paths):
        idx = self.stack.currentIndex()
        if idx == 1:
            vids = [p for p in paths if Path(p).suffix.lower() in VIDEO_EXTS]
            auds = [p for p in paths if Path(p).suffix.lower() in AUDIO_EXTS]
            subs = [p for p in paths if Path(p).suffix.lower() in SUB_EXTS]
            if vids:
                self.mp4.row_v.set_value(vids[0])
            if auds:
                self.mp4.row_a.set_value(auds[0])
            if subs:
                self.mp4.row_s.set_value(subs[0])
        else:
            self.mkv.add_paths(paths)

    def on_show(self):
        self.refresh_tools()
