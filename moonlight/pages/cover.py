from __future__ import annotations

import math
import os
from pathlib import Path

from PySide6.QtCore import (QPointF, QRectF, QSize, Qt, QThreadPool, Signal)

from PySide6.QtGui import (QColor, QFont, QLinearGradient, QPainter, QPainterPath,
                           QPen, QPixmap)

from PySide6.QtWidgets import (QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QPushButton, QSizePolicy,
                               QStackedWidget, QVBoxLayout, QWidget)

from ..core_cover import (IMAGE_EXTS, VIDEO_EXTS, batch_embed, batch_op, collect_files,
                          embed_cover, extract_cover, make_output_path, pair_lists,
                          remove_cover, tmp_dir)

from ..media import probe
from ..tools import human_size, human_time, run
from ..ui.page import Page
from ..ui import theme
from ..ui.theme import UI_FAMILY

from ..ui.widgets import (HeightStack, ListWithRemove, PathRow, Task, expand_dropped,
                          open_in_explorer)

def _font(px, weight=QFont.Normal):
    f = QFont(UI_FAMILY)
    f.setPixelSize(px)
    f.setWeight(weight)
    return f


def _snap(v, dpr):
    return math.floor(v * dpr + 0.5) / dpr


def _snap_rect(widget, width=1.4):
    dpr = widget.devicePixelRatioF() or 1.0
    pw = max(1, int(round(width * dpr)))
    r = widget.rect()
    left = r.left() * dpr
    top = r.top() * dpr
    right = left + r.width() * dpr
    bottom = top + r.height() * dpr
    x0 = (int(round(left)) + pw / 2.0) / dpr
    y0 = (int(round(top)) + pw / 2.0) / dpr
    x1 = (int(round(right)) - pw / 2.0) / dpr
    y1 = (int(round(bottom)) - pw / 2.0) / dpr
    gap = 1.0 / dpr
    return QRectF(x0, y0, max(gap, x1 - x0), max(gap, y1 - y0))


def _snap_pen(widget, width):
    dpr = widget.devicePixelRatioF() or 1.0
    return max(1, int(round(width * dpr))) / dpr


class DropZone(QFrame):

    picked = Signal(str)
    removed = Signal()

    def __init__(self, kind, title, sub, exts, parent=None):
        super().__init__(parent)
        self.kind = kind
        self.title = title
        self.sub = sub
        self.exts = exts
        self.path = ""
        self._pm = QPixmap()
        self._info = ""
        self._badge = "视频" if kind == "video" else "封面"
        self._hover = False
        self._btn_hover = False
        self._busy = False

        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(488)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def set_media(self, path, pixmap=None, info=""):
        self.path = str(path or "")
        self._info = info
        self._pm = pixmap if pixmap is not None else QPixmap()
        self.update()

    def clear(self):
        self.path = ""
        self._info = ""
        self._pm = QPixmap()
        self._busy = False
        self.update()

    def set_busy(self, busy):
        self._busy = busy
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = _snap_rect(self, 1.4)

        path = QPainterPath()
        path.addRoundedRect(r, 10, 10)

        if self.path and not self._pm.isNull():
            self._draw_image(p, r, path)
        else:
            self._draw_empty(p, r, path, self._hover)

    def _draw_empty(self, p, r, path, active):
        p.fillPath(path, QColor(theme.C_CARD))
        pen = QPen(QColor(theme.C_ACCENT if active else theme.C_HOVER))
        w = _snap_pen(self, 2.0 if active else 1.4)
        pen.setWidthF(w)
        pen.setStyle(Qt.CustomDashLine)
        dpr = self.devicePixelRatioF() or 1.0
        dash = max(1.0, round(5 * dpr)) / dpr / w
        gap = max(1.0, round(4 * dpr)) / dpr / w
        pen.setDashPattern([dash, gap])
        pen.setCapStyle(Qt.FlatCap)
        p.setPen(pen)
        p.drawPath(path)

        cx, cy = r.center().x(), r.center().y() - 30

        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.C_ACCENT_L))
        p.drawRoundedRect(cx - 22, cy - 20, 44, 36, 8, 8)
        p.setBrush(QColor(theme.C_ACCENT))
        if self.kind == "video":
            tri = QPainterPath()
            tri.moveTo(cx - 5, cy - 9)
            tri.lineTo(cx + 9, cy - 2)
            tri.lineTo(cx - 5, cy + 5)
            tri.closeSubpath()
            p.drawPath(tri)
        else:
            p.drawRoundedRect(cx - 12, cy - 10, 24, 19, 3, 3)
            p.setBrush(QColor(theme.C_ACCENT_L))
            p.drawEllipse(cx - 6, cy - 6, 5, 5)

        p.setPen(QColor(theme.C_TEXT))
        p.setFont(_font(14, QFont.DemiBold))
        p.drawText(r.left(), cy + 26, r.width(), 22,
                   Qt.AlignHCenter | Qt.AlignTop, self.title)

        p.setPen(QColor(theme.C_TEXT3))
        p.setFont(_font(12))
        p.drawText(r.left(), cy + 52, r.width(), 20,
                   Qt.AlignHCenter | Qt.AlignTop, self.sub)

        if self._busy:
            p.setPen(QColor(theme.C_ACCENT))
            p.setFont(_font(12))
            p.drawText(r.left(), cy + 78, r.width(), 20,
                       Qt.AlignHCenter | Qt.AlignTop, "读取中…")

    def _draw_image(self, p, r, path):
        p.save()
        p.setClipPath(path)
        p.fillRect(r, QColor(theme.C_CHK_OFF))

        tw, th = r.width(), r.height()
        pw, ph = self._pm.width(), self._pm.height()
        if pw > 0 and ph > 0:
            scale = max(tw / pw, th / ph) if self.kind == "video" \
                else min(tw / pw, th / ph)
            w, h = int(pw * scale), int(ph * scale)
            p.drawPixmap(r.left() + (tw - w) // 2, r.top() + (th - h) // 2,
                         w, h, self._pm)
        p.restore()

        bar_h = 56
        g = QLinearGradient(0, r.bottom() - bar_h, 0, r.bottom())
        g.setColorAt(0.0, QColor(12, 18, 30, 0))
        g.setColorAt(1.0, QColor(12, 18, 30, 210))
        p.save()
        p.setClipPath(path)
        p.fillRect(r.left(), r.bottom() - bar_h, r.width(), bar_h, g)
        p.restore()

        p.setPen(QColor("#FFFFFF"))
        p.setFont(_font(13, QFont.DemiBold))
        p.drawText(r.left() + 14, r.bottom() - 32, r.width() - 28, 18,
                   Qt.AlignLeft | Qt.AlignVCenter, Path(self.path).name)

        if self._info:
            p.setPen(QColor(228, 235, 246, 220))
            p.setFont(_font(11))
            p.drawText(r.left() + 14, r.bottom() - 15, r.width() - 28, 15,
                       Qt.AlignLeft | Qt.AlignVCenter, self._info)

        self._draw_badge(p, r)
        self._draw_remove(p, r)

    def _draw_badge(self, p, r):
        rect = self.rect().adjusted(0, 0, -1, -1)
        rect.setLeft(rect.left() + 12)
        rect.setTop(rect.top() + 12)
        rect.setWidth(34)
        rect.setHeight(20)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(16, 22, 36, 175))
        p.drawRoundedRect(rect, 5, 5)
        p.setPen(QColor("#FFFFFF"))
        p.setFont(_font(11, QFont.DemiBold))
        p.drawText(rect, Qt.AlignCenter, self._badge)

    def _remove_rect(self):
        r = self.rect().adjusted(0, 0, -1, -1)
        rect = r.adjusted(0, 12, -12, 0)
        rect.setLeft(rect.right() - 46)
        rect.setHeight(20)
        return rect

    def _draw_remove(self, p, r):
        rect = self._remove_rect()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(240, 68, 56, 230) if self._btn_hover
                   else QColor(16, 22, 36, 155))
        p.drawRoundedRect(rect, 5, 5)
        p.setPen(QColor("#FFFFFF"))
        p.setFont(_font(11))
        p.drawText(rect, Qt.AlignCenter, "移除")

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self._hover = True
            self.update()

    def dragLeaveEvent(self, e):
        self._hover = False
        self.update()

    def dropEvent(self, e):
        self._hover = False
        self.update()
        for u in e.mimeData().urls():
            if not u.isLocalFile():
                continue
            p = Path(u.toLocalFile())
            if p.is_file() and p.suffix.lower() in self.exts:
                self.picked.emit(str(p))
                return

    def mouseMoveEvent(self, e):
        if self.path:
            inside = self._remove_rect().contains(e.position().toPoint())
            if inside != self._btn_hover:
                self._btn_hover = inside
                self.update()
        super().mouseMoveEvent(e)

    def leaveEvent(self, e):
        if self._btn_hover:
            self._btn_hover = False
            self.update()

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return super().mousePressEvent(e)
        if self.path and self._remove_rect().contains(e.position().toPoint()):
            self.removed.emit()
            return
        self.pick()
        super().mousePressEvent(e)

    def pick(self):
        filt = "媒体文件 (*" + " *".join(sorted(self.exts)) + ")"
        got, _ = QFileDialog.getOpenFileName(self, "选择文件",
                                             str(Path.home()), filt)
        if got:
            self.picked.emit(got)


class SingleMode(QWidget):

    def __init__(self, page, parent=None):
        super().__init__(parent)
        self.page = page
        self.video_path = ""
        self.cover_path = ""
        self.info = {}
        self.output_path = ""
        self._manual_out = False

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)

        zones = QHBoxLayout()
        zones.setSpacing(14)
        self.zone_video = DropZone("video", "拖入视频文件",
                                   "MP4 / MOV / M4V", VIDEO_EXTS)
        self.zone_cover = DropZone("image", "拖入封面图片",
                                   "JPG / PNG / WEBP", IMAGE_EXTS)
        for z in (self.zone_video, self.zone_cover):
            zones.addWidget(z, 1)
        lay.addLayout(zones, 1)

        out = QHBoxLayout()
        out.setSpacing(8)
        lb = QLabel("输出")
        lb.setObjectName("FieldLabel")
        lb.setFixedWidth(34)
        out.addWidget(lb)
        self.out_edit = QLineEdit_ro()
        self.out_edit.setPlaceholderText("默认为视频文件所在目录")
        out.addWidget(self.out_edit, 1)
        self.btn_pick_out = QPushButton("更改")
        self.btn_pick_out.setObjectName("Ghost")
        self.btn_pick_out.setFixedSize(60, 32)
        self.btn_pick_out.clicked.connect(self.pick_output)
        out.addWidget(self.btn_pick_out)
        self.btn_open = QPushButton("打开目录")
        self.btn_open.setObjectName("Ghost")
        self.btn_open.setFixedSize(80, 32)
        self.btn_open.clicked.connect(self.open_dir)
        out.addWidget(self.btn_open)
        lay.addLayout(out)

        btns = QHBoxLayout()
        btns.setSpacing(10)
        self.status = QLabel("等待选择文件")
        self.status.setObjectName("Status")
        btns.addWidget(self.status, 1)

        self.btn_remove = QPushButton("移除封面")
        self.btn_remove.setObjectName("Ghost")
        self.btn_remove.setFixedSize(94, 40)
        self.btn_remove.clicked.connect(self.do_remove)
        btns.addWidget(self.btn_remove)

        self.btn_extract = QPushButton("提取封面")
        self.btn_extract.setObjectName("Ghost")
        self.btn_extract.setFixedSize(94, 40)
        self.btn_extract.clicked.connect(self.do_extract)
        btns.addWidget(self.btn_extract)

        self.btn_go = QPushButton("开始封装")
        self.btn_go.setObjectName("Primary")
        self.btn_go.setFixedSize(126, 40)
        self.btn_go.clicked.connect(self.do_embed)
        btns.addWidget(self.btn_go)
        lay.addLayout(btns)

        self.zone_video.picked.connect(self.set_video)
        self.zone_cover.picked.connect(self.set_cover)
        self.zone_video.removed.connect(self.clear_video)
        self.zone_cover.removed.connect(self.clear_cover)

        self.sync()

    def set_video(self, path):
        path = str(path)
        if not os.path.isfile(path):
            return
        self.video_path = path
        self.info = {}
        self._manual_out = False
        self.output_path = ""
        self.zone_video.set_media(path, QPixmap(), "")
        self.zone_video.set_busy(True)
        self.sync()

        ffprobe = self.page.tools.get("ffprobe")

        def work(report, stopped):
            report("读取视频信息…")
            return probe(ffprobe, path)

        t = Task(work)
        t.signals.done.connect(self._on_video_ready)
        t.signals.failed.connect(self._on_video_fail)
        QThreadPool.globalInstance().start(t)

    def _on_video_ready(self, info):
        self.zone_video.set_busy(False)
        if not info:
            self.zone_video.set_media(self.video_path, QPixmap(), "无法读取")
            self.status.setText("读取视频信息失败")
            self.sync()
            return
        self.info = info
        pm = self._thumb(self.video_path, info)
        meta = (f"{info['width']}×{info['height']}  "
                f"{human_time(info['duration'])}  {human_size(info['size'])}")
        if info["cover_count"]:
            meta += "  · 已有封面"
        self.zone_video.set_media(self.video_path, pm, meta)
        if not self._manual_out:
            self.output_path = str(make_output_path(self.video_path))
            self.out_edit.setText(self.output_path)
        self.sync()

    def _on_video_fail(self, msg):
        self.zone_video.set_busy(False)
        self.status.setText(f"读取失败：{msg}")
        self.sync()

    def _thumb(self, path, info):
        ffmpeg = self.page.tools.get("ffmpeg")
        if not ffmpeg:
            return QPixmap()
        try:
            dst = os.path.join(tmp_dir(), "ml_thumb.png")
            t = 1.0 if info.get("duration", 0) > 2 else 0.0
            run([ffmpeg, "-hide_banner", "-y", "-ss", f"{t}", "-i", path,
                 "-frames:v", "1", "-vf", "scale=640:-2", dst], timeout=60)
            if os.path.isfile(dst):
                return QPixmap(dst)
        except Exception:
            pass
        return QPixmap()

    def set_cover(self, path):
        path = str(path)
        if not os.path.isfile(path):
            return
        self.cover_path = path
        pm = QPixmap(path)
        try:
            meta = f"{pm.width()}×{pm.height()}  {human_size(os.path.getsize(path))}"
        except OSError:
            meta = ""
        self.zone_cover.set_media(path, pm, meta)
        self.sync()

    def clear_video(self):
        self.video_path = ""
        self.info = {}
        self.output_path = ""
        self._manual_out = False
        self.zone_video.clear()
        self.out_edit.clear()
        self.page.progress.setVisible(False)
        self.sync()

    def clear_cover(self):
        self.cover_path = ""
        self.zone_cover.clear()
        self.sync()

    def pick_output(self):
        base = self.output_path or (
            str(make_output_path(self.video_path)) if self.video_path else "")
        got, _ = QFileDialog.getSaveFileName(
            self, "另存为", base or str(Path.home()), "MP4 (*.mp4 *.mov)")
        if got:
            self.output_path = got
            self._manual_out = True
            self.out_edit.setText(got)
            self.sync()

    def open_dir(self):
        t = self.output_path or self.video_path
        if t:
            open_in_explorer(t if os.path.isdir(t) else os.path.dirname(t))

    def sync(self):
        has_v, has_c = bool(self.video_path), bool(self.cover_path)
        busy = self.page._busy

        self.btn_go.setEnabled(has_v and has_c and not busy)
        self.btn_remove.setEnabled(has_v and not busy)
        self.btn_extract.setEnabled(has_v and not busy)
        self.btn_pick_out.setEnabled(has_v and not busy)

        if busy:
            return
        if has_v and has_c:
            txt = "已就绪，点击「开始封装」"
        elif has_v:
            txt = "已选择视频，还需要一张封面图片"
        elif has_c:
            txt = "已选择封面图片，还需要视频文件"
        else:
            txt = "等待选择文件"
        self.status.setText(txt)

    def do_embed(self):
        if self.page._busy or not (self.video_path and self.cover_path):
            return
        video, cover = self.video_path, self.cover_path
        out = self.output_path or str(make_output_path(video))
        tools = self.page.tools
        self.page.set_busy(True, "正在封装…")
        self.sync()

        def work(report, stopped):
            return embed_cover(tools.get("ffmpeg"), tools.get("ffprobe"),
                               video, cover, out,
                               progress=lambda t: report(t))

        t = Task(work)
        t.signals.progress.connect(self._on_progress)
        t.signals.done.connect(self._on_embed_done)
        t.signals.failed.connect(self._on_fail)
        QThreadPool.globalInstance().start(t)

    def _on_progress(self, pct, txt):
        self.page.progress.set_progress(pct)
        self.page.progress.set_status(txt)

    def _on_embed_done(self, result):
        self.page.end_busy()
        ok, msg = result
        if ok:
            self.output_path = msg
            self.out_edit.setText(msg)
            self.page.progress.set_progress(100)
            self.page.progress.set_status(
                f"封装完成 · {Path(msg).name}", "ok")
            self.page.progress.setVisible(True)
            self.status.setText("封装完成")
            self._refresh_info()
        else:
            self.page.progress.set_status(msg, "err")
            self.page.progress.setVisible(True)
            self.status.setText("封装失败")
        self.sync()

    def _on_fail(self, msg):
        self.page.end_busy()
        self.page.progress.set_status(f"出错：{msg}", "err")
        self.page.progress.setVisible(True)
        self.status.setText("出错")
        self.sync()

    def do_remove(self):
        if self.page._busy or not self.video_path:
            return
        out = str(self._sibling("_无封面"))
        tools = self.page.tools
        video = self.video_path
        self._run_job(
            "正在移除封面…",
            lambda report:
            remove_cover(tools.get("ffmpeg"), tools.get("ffprobe"), video, out,
                         progress=report))

    def do_extract(self):
        if self.page._busy or not self.video_path:
            return
        base = str(self._sibling("_封面图").with_suffix(""))
        tools = self.page.tools
        video = self.video_path
        self._run_job(
            "正在提取封面…",
            lambda report:
            extract_cover(tools.get("ffmpeg"), tools.get("ffprobe"), video,
                          base, progress=report))

    def _sibling(self, suffix):
        p = Path(self.video_path)
        cand = p.parent / f"{p.stem}{suffix}{p.suffix}"
        n = 2
        while cand.exists():
            cand = p.parent / f"{p.stem}{suffix}_{n}{p.suffix}"
            n += 1
        return cand

    def _run_job(self, label, fn):
        self.page.set_busy(True, label)
        self.sync()

        def work(report, stopped):
            return fn(report)

        t = Task(work)
        t.signals.progress.connect(self._on_progress)
        t.signals.done.connect(self._on_job_done)
        t.signals.failed.connect(self._on_fail)
        QThreadPool.globalInstance().start(t)

    def _on_job_done(self, result):
        self.page.end_busy()
        ok, msg = result
        if ok:
            self.page.progress.set_progress(100)
            self.page.progress.set_status(f"完成 · {Path(msg).name}", "ok")
            self.page.progress.setVisible(True)
            self.status.setText("操作完成")
            self._refresh_info()
        else:
            self.page.progress.set_status(msg, "err")
            self.page.progress.setVisible(True)
            self.status.setText("操作失败")
        self.sync()

    def _refresh_info(self):
        if not self.video_path:
            return
        info = probe(self.page.tools.get("ffprobe"), self.video_path)
        if info:
            self.info = info
            meta = (f"{info['width']}×{info['height']}  "
                    f"{human_time(info['duration'])}  {human_size(info['size'])}")
            if info["cover_count"]:
                meta += "  · 已有封面"
            self.zone_video.set_media(self.video_path, self.zone_video._pm, meta)


def QLineEdit_ro():
    e = QLineEdit()
    e.setObjectName("OutEdit")
    e.setReadOnly(True)
    return e


class FileListCard(QFrame):

    changed = Signal()

    def __init__(self, title, hint, exts, parent=None):
        super().__init__(parent)
        self.exts = exts
        self.setObjectName("Card")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)

        head = QHBoxLayout()
        head.setSpacing(8)
        lb = QLabel(title)
        lb.setObjectName("Section")
        head.addWidget(lb)
        self.lb_count = QLabel("0 个")
        self.lb_count.setObjectName("Hint")
        head.addWidget(self.lb_count)
        head.addStretch(1)

        self.btn_pick = QPushButton("选择")
        self.btn_pick.setObjectName("Mini")
        self.btn_pick.setFixedSize(52, 24)
        self.btn_pick.clicked.connect(self.pick)
        head.addWidget(self.btn_pick)

        self.btn_clear = QPushButton("清空")
        self.btn_clear.setObjectName("Mini")
        self.btn_clear.setFixedSize(52, 24)
        self.btn_clear.clicked.connect(self.clear)
        head.addWidget(self.btn_clear)
        lay.addLayout(head)

        self.list = ListWithRemove(numbered=True)
        self.list.setMinimumHeight(382)
        self.list.order_changed.connect(self._on_moved)
        self.list.remove_at.connect(self.remove_row)
        self.list.files_dropped.connect(self._on_drop)
        lay.addWidget(self.list, 1)

        self.hint = QLabel(hint)
        self.hint.setObjectName("Hint")
        self.hint.setWordWrap(True)
        lay.addWidget(self.hint)

        self.setMinimumWidth(300)

    def _on_moved(self):
        self.sync()
        self.changed.emit()

    def _on_drop(self, paths):
        self.add_files(expand_dropped(paths, self.exts))

    def pick(self):
        filt = "媒体文件 (*" + " *".join(sorted(self.exts)) + ")"
        got, _ = QFileDialog.getOpenFileNames(self, "选择文件",
                                              str(Path.home()), filt)
        if got:
            self.add_files(got)

    def add_files(self, paths):
        exist = {os.path.normcase(str(self.list.item(i).data(Qt.UserRole)))
                 for i in range(self.list.count())}
        added = 0
        for p in paths:
            p = str(p)
            if os.path.normcase(p) in exist:
                continue
            it = QListWidgetItem(Path(p).name)
            it.setData(Qt.UserRole, p)
            it.setToolTip(p)
            it.setSizeHint(QSize(0, 24))
            self.list.addItem(it)
            exist.add(os.path.normcase(p))
            added += 1
        self.sync()
        if added:
            self.changed.emit()
        return added

    def files(self):
        return [str(self.list.item(i).data(Qt.UserRole))
                for i in range(self.list.count())]

    def clear(self):
        self.list.clear()
        self.sync()
        self.changed.emit()

    def remove_row(self, row):
        if 0 <= row < self.list.count():
            self.list.takeItem(row)
            self.list.viewport().update()
            self.sync()
            self.changed.emit()

    def sync(self):
        n = self.list.count()
        self.lb_count.setText(f"{n} 个")
        self.btn_clear.setEnabled(n > 0)


class BatchMode(QWidget):

    def __init__(self, page, parent=None):
        super().__init__(parent)
        self.page = page
        self.single_cover = False
        self.mismatch = False
        self.pairs = []
        self._order = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        cols = QHBoxLayout()
        cols.setSpacing(14)
        self.card_video = FileListCard(
            "视频文件", "按住行上下拖动可调整顺序，点行尾 ✕ 移除", VIDEO_EXTS)
        self.card_image = FileListCard(
            "封面图片", "一张图片可套用到全部视频（选「同一张封面」）", IMAGE_EXTS)
        cols.addWidget(self.card_video, 1)
        cols.addWidget(self.card_image, 1)
        lay.addLayout(cols, 1)

        mode = QHBoxLayout()
        mode.setSpacing(8)
        lb = QLabel("配对方式")
        lb.setObjectName("FieldLabel")
        lb.setFixedWidth(58)
        mode.addWidget(lb)
        self.btn_seq = QPushButton("按顺序匹配")
        self.btn_seq.setObjectName("Seg")
        self.btn_seq.setCheckable(True)
        self.btn_seq.setChecked(True)

        self.btn_seq.clicked.connect(lambda: self.set_single(False))
        mode.addWidget(self.btn_seq)
        self.btn_one = QPushButton("同一张封面")
        self.btn_one.setObjectName("Seg")
        self.btn_one.setCheckable(True)

        self.btn_one.clicked.connect(lambda: self.set_single(True))
        mode.addWidget(self.btn_one)
        mode.addStretch(1)
        self.lb_summary = QLabel("")
        self.lb_summary.setObjectName("Tip")
        mode.addWidget(self.lb_summary)
        lay.addLayout(mode)

        self.lb_note = QLabel("视频文件数量与图片数量要保持一致")
        self.lb_note.setObjectName("Hint")
        self.lb_note.setVisible(False)
        lay.addWidget(self.lb_note)

        self.out_row = PathRow("输出到", "默认为各视频所在的原目录", mode="dir")
        lay.addWidget(self.out_row)

        btns = QHBoxLayout()
        btns.setSpacing(10)
        self.status = QLabel("等待选择文件")
        self.status.setObjectName("Status")
        btns.addWidget(self.status, 1)

        self.btn_rm = QPushButton("批量移除封面")
        self.btn_rm.setObjectName("Ghost")
        self.btn_rm.setFixedSize(118, 40)
        self.btn_rm.clicked.connect(lambda: self.run_op("remove"))
        btns.addWidget(self.btn_rm)

        self.btn_ex = QPushButton("批量提取封面")
        self.btn_ex.setObjectName("Ghost")
        self.btn_ex.setFixedSize(118, 40)
        self.btn_ex.clicked.connect(lambda: self.run_op("extract"))
        btns.addWidget(self.btn_ex)

        self.btn_run = QPushButton("开始批量封装")
        self.btn_run.setObjectName("Primary")
        self.btn_run.setFixedSize(132, 40)
        self.btn_run.clicked.connect(self.run_embed)
        btns.addWidget(self.btn_run)
        lay.addLayout(btns)

        self.card_video.changed.connect(self.refresh)
        self.card_image.changed.connect(self.refresh)
        self.refresh()

    def set_single(self, single):
        self.single_cover = bool(single)
        self.btn_seq.setChecked(not self.single_cover)
        self.btn_one.setChecked(self.single_cover)
        self.refresh()

    def refresh(self):
        videos = self.card_video.files()
        images = self.card_image.files()
        self.pairs, self.mismatch, nv, ni = pair_lists(
            videos, images, single=self.single_cover)

        if self.single_cover:
            self.lb_note.setVisible(False)
        else:
            self.lb_note.setVisible(self.mismatch)

        if self.mismatch:
            self.lb_summary.setText(f"视频 {nv} 个 · 图片 {ni} 张 · 无法配对")
        elif self.single_cover and videos and images:
            self.lb_summary.setText(
                f"共 {len(self.pairs)} 组，全部使用 {Path(images[0]).name}")
        elif self.pairs:
            self.lb_summary.setText(f"共 {len(self.pairs)} 组，顺序与上方两栏一致")
        else:
            self.lb_summary.setText("")

        if self._busy():
            return
        if self.mismatch:
            self.status.setText("视频文件数量与图片数量不匹配")
        elif not videos and not images:
            self.status.setText("等待选择文件")
        elif not images:
            self.status.setText("还缺封面图片")
        elif not videos:
            self.status.setText("还缺视频文件")
        else:
            self.status.setText(f"已就绪，共 {len(self.pairs)} 组")
        self.sync()

    def _busy(self):
        return self.page._busy

    def sync(self):
        busy = self._busy()
        ready = bool(self.pairs) and not busy and (
            self.single_cover or not self.mismatch)
        self.btn_run.setEnabled(ready)
        has_v = bool(self.card_video.files())
        self.btn_rm.setEnabled(has_v and not busy)
        self.btn_ex.setEnabled(has_v and not busy)
        self.card_video.btn_pick.setEnabled(not busy)
        self.card_image.btn_pick.setEnabled(not busy)
        self.card_video.list.setEnabled(not busy)
        self.card_image.list.setEnabled(not busy)

    def _prepare(self):
        videos = self.card_video.files()
        images = self.card_image.files()
        if self.single_cover:
            if not videos or not images:
                return None, "请先选择视频和至少一张图片"
        elif self.mismatch:
            return None, "视频文件数量与图片数量不匹配"
        elif not self.pairs:
            return None, "请先选择视频和封面图片"
        out_dir = self.out_row.value() or None
        return out_dir, ""

    def run_embed(self):
        if self._busy():
            return
        out_dir, err = self._prepare()
        if err:
            self.status.setText(err)
            self.page.progress.set_status(err, "err")
            self.page.progress.setVisible(True)
            return

        pairs = list(self.pairs)
        tools = self.page.tools
        self.page.set_busy(True, "正在批量封装…")
        self.sync()

        def work(report, stopped):
            def prog(i, total, name, ok):
                if ok is None:
                    report(int((i - 1) / max(total, 1) * 100),
                           f"[{i}/{total}] {name}")
                elif ok:
                    report(int(i / max(total, 1) * 100),
                           f"[{i}/{total}] 完成 {name}")
                else:
                    report(int(i / max(total, 1) * 100),
                           f"[{i}/{total}] 失败 {name}")
            return batch_embed(tools.get("ffmpeg"), tools.get("ffprobe"),
                               pairs, out_dir, progress=prog,
                               should_stop=stopped)

        t = Task(work)
        t.signals.progress.connect(lambda p, txt: (
            self.page.progress.set_progress(p),
            self.page.progress.set_status(txt)))
        t.signals.done.connect(self._on_embed_done)
        t.signals.failed.connect(self._on_fail)
        QThreadPool.globalInstance().start(t)

    def _on_embed_done(self, result):
        self.page.end_busy()
        ok_count, failures = result
        total = len(self.pairs)
        if failures:
            head = f"完成 {ok_count}/{total} 个，{len(failures)} 个失败"
            detail = "；".join(f"{n}：{m.splitlines()[0]}"
                              for n, m in failures[:3])
            self.page.progress.set_status(f"{head}\n{detail}", "err")
        else:
            self.page.progress.set_progress(100)
            self.page.progress.set_status(
                f"全部完成 · 共 {ok_count} 个视频已添加封面", "ok")
        self.page.progress.setVisible(True)
        self.status.setText(f"完成 {ok_count}/{total}")
        self.sync()

    def run_op(self, action):
        if self._busy():
            return
        videos = self.card_video.files()
        if not videos:
            self.status.setText("请先选择视频")
            return
        out_dir = self.out_row.value() or None
        tools = self.page.tools
        label = "正在批量移除封面…" if action == "remove" else "正在批量提取封面…"
        self.page.set_busy(True, label)
        self.sync()

        def work(report, stopped):
            def prog(i, total, name, ok):
                if ok is None:
                    report(int((i - 1) / max(total, 1) * 100),
                           f"[{i}/{total}] {name}")
                else:
                    report(int(i / max(total, 1) * 100),
                           f"[{i}/{total}] {'完成' if ok else '失败'} {name}")
            return batch_op(tools.get("ffmpeg"), tools.get("ffprobe"),
                            videos, action, out_dir, progress=prog,
                            should_stop=stopped)

        t = Task(work)
        t.signals.progress.connect(lambda p, txt: (
            self.page.progress.set_progress(p),
            self.page.progress.set_status(txt)))
        t.signals.done.connect(self._on_op_done)
        t.signals.failed.connect(self._on_fail)
        QThreadPool.globalInstance().start(t)

    def _on_op_done(self, result):
        self.page.end_busy()
        ok_count, failures, outputs = result
        total = ok_count + len(failures)
        if failures:
            detail = "；".join(f"{n}：{m.splitlines()[0]}"
                              for n, m in failures[:3])
            self.page.progress.set_status(
                f"完成 {ok_count}/{total} 个，{len(failures)} 个失败\n{detail}",
                "err")
        else:
            self.page.progress.set_progress(100)
            self.page.progress.set_status(
                f"全部完成 · 共 {ok_count} 个文件", "ok")
        self.page.progress.setVisible(True)
        self.status.setText(f"完成 {ok_count}/{total}")
        self.sync()

    def _on_fail(self, msg):
        self.page.end_busy()
        self.page.progress.set_status(f"出错：{msg}", "err")
        self.page.progress.setVisible(True)
        self.sync()


class CoverPage(Page):
    title = "封面"
    desc = "给 MP4 / MOV 写入、移除或提取内嵌封面，支持批量处理"

    def build(self):
        seg = QWidget()
        sl = QHBoxLayout(seg)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(6)
        self.btn_single = QPushButton("单个")
        self.btn_single.setObjectName("Seg")
        self.btn_single.setCheckable(True)
        self.btn_single.setChecked(True)

        self.btn_single.setCursor(Qt.PointingHandCursor)
        self.btn_single.clicked.connect(lambda: self.switch(0))
        sl.addWidget(self.btn_single)

        self.btn_batch = QPushButton("批量")
        self.btn_batch.setObjectName("Seg")
        self.btn_batch.setCheckable(True)

        self.btn_batch.setCursor(Qt.PointingHandCursor)
        self.btn_batch.clicked.connect(lambda: self.switch(1))
        sl.addWidget(self.btn_batch)
        sl.addStretch(1)
        self.add_fixed(seg)

        self.stack = HeightStack()
        self.single = SingleMode(self)
        self.batch = BatchMode(self)
        self.stack.addWidget(self.single)
        self.stack.addWidget(self.batch)
        self.body.addWidget(self.stack)
        self.body.addStretch(1)
        self.stack.relayout()

    def switch(self, index):
        if self._busy and self.progress.isVisible():
            self.btn_single.setChecked(self.stack.currentIndex() == 0)
            self.btn_batch.setChecked(self.stack.currentIndex() == 1)
            return
        self.stack.setCurrentIndex(index)
        self.stack.relayout()
        self.btn_single.setChecked(index == 0)
        self.btn_batch.setChecked(index == 1)

    def on_show(self):
        self.refresh_tools()
        self.single.sync()
        self.batch.sync()

    def accept_exts(self):
        return VIDEO_EXTS | IMAGE_EXTS

    def take_paths(self, paths):
        vids = [p for p in paths if Path(p).suffix.lower() in VIDEO_EXTS]
        imgs = [p for p in paths if Path(p).suffix.lower() in IMAGE_EXTS]
        if self.stack.currentIndex() == 0:
            if vids:
                self.single.set_video(vids[0])
            if imgs:
                self.single.set_cover(imgs[0])
            return
        if vids:
            self.batch.card_video.add_files(vids)
        if imgs:
            self.batch.card_image.add_files(imgs)
        self.batch.refresh()

    def can_leave(self):
        return not self._busy
