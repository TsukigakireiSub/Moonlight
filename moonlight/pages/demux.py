from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import Qt, QThreadPool
from PySide6.QtWidgets import (QAbstractItemView, QHBoxLayout, QHeaderView, QLabel,
                               QPushButton, QTableWidget, QTableWidgetItem, QWidget)

from ..core_demux import (extract_all_audio, extract_all_subtitles,
                          extract_attachments, extract_chapters, extract_track,
                          list_attachments, list_chapters, list_tracks)

from ..tools import human_size
from ..ui.page import Page
from ..ui.colwidth import setup_table
from ..ui.widgets import Card, PathRow, SectionTitle, Task, _make_check

COLS = ["", "类型", "编码", "规格", "语言", "标题", "导出格式"]
KIND_CN = {"video": "视频", "audio": "音频", "subtitle": "字幕"}
ATTACH_CN = {"font": "字体", "image": "图片", "other": "其他"}
MEDIA_EXTS = {".mp4", ".mkv", ".mov", ".m4v", ".avi", ".ts", ".flv", ".webm",
              ".m2ts", ".mpg", ".mpeg", ".wmv", ".rmvb", ".mka", ".m4a"}


class DemuxPage(Page):
    title = "抽取"
    desc = "单独导出文件里的视频、音频、字幕"

    def build(self):
        self.media = ""
        self.tracks = []
        self.atts = []

        c1 = Card()
        b = c1.body()
        b.addWidget(SectionTitle("源文件"))
        self.row_in = PathRow("文件", "选择要抽取轨道的媒体文件", "file",
                              "媒体 (*" + " *".join(sorted(MEDIA_EXTS)) + ")")
        self.row_in.changed.connect(self.load_tracks)
        b.addWidget(self.row_in)
        self.lb_info = QLabel("")
        self.lb_info.setObjectName("Hint")
        b.addWidget(self.lb_info)
        self.add(c1)

        c2 = Card()
        b = c2.body()
        b.addWidget(SectionTitle("轨道列表"))
        self.table = QTableWidget(0, len(COLS))
        self.table.setHorizontalHeaderLabels(COLS)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        setup_table(self.table, "demux_track",
                    ((0, 34), (1, 58), (2, 120), (3, 150), (4, 76),
                     (5, 140), (6, 96)),
                    grow_col=5)
        self.table.setMinimumHeight(80)
        b.addWidget(self.table)
        self.add(c2)

        c2a = Card()
        b = c2a.body()
        head = QHBoxLayout()
        head.setSpacing(10)
        head.addWidget(SectionTitle("附件"))
        self.lb_att = QLabel("")
        self.lb_att.setObjectName("Hint")
        head.addWidget(self.lb_att)
        head.addStretch(1)
        self.btn_att = QPushButton("导出附件")
        self.btn_att.setObjectName("Ghost")
        self.btn_att.setFixedSize(126, 32)
        self.btn_att.setEnabled(False)
        self.btn_att.clicked.connect(self.run_attachments)
        head.addWidget(self.btn_att)
        b.addLayout(head)
        self.list_att = QTableWidget(0, 4)
        self.list_att.setHorizontalHeaderLabels(["", "文件名", "类型", "大小"])
        self.list_att.verticalHeader().setVisible(False)
        self.list_att.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.list_att.setEditTriggers(QAbstractItemView.NoEditTriggers)
        setup_table(self.list_att, "demux_attach",
                    ((0, 34), (1, 300), (2, 90), (3, 90)),
                    grow_col=1)
        self.list_att.setMinimumHeight(72)
        self.list_att.setVisible(False)
        self.card_att = c2a
        self.card_att.setVisible(False)
        b.addWidget(self.list_att)
        self.add(c2a)

        c2b = Card()
        b = c2b.body()
        head = QHBoxLayout()
        head.setSpacing(10)
        head.addWidget(SectionTitle("章节"))
        self.lb_ch = QLabel("")
        self.lb_ch.setObjectName("Hint")
        head.addWidget(self.lb_ch)
        head.addStretch(1)
        self.btn_ch = QPushButton("导出章节文件")
        self.btn_ch.setObjectName("Ghost")
        self.btn_ch.setFixedSize(126, 32)
        self.btn_ch.setEnabled(False)
        self.btn_ch.clicked.connect(self.run_chapters)
        head.addWidget(self.btn_ch)
        b.addLayout(head)
        self.list_ch = QTableWidget(0, 3)
        self.list_ch.setHorizontalHeaderLabels(["章节", "开始", "结束"])
        self.list_ch.verticalHeader().setVisible(False)
        self.list_ch.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.list_ch.setEditTriggers(QAbstractItemView.NoEditTriggers)
        hh = self.list_ch.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        hh.setSectionResizeMode(1, QHeaderView.Fixed)
        hh.setSectionResizeMode(2, QHeaderView.Fixed)
        self.list_ch.setColumnWidth(1, 110)
        self.list_ch.setColumnWidth(2, 110)
        self.list_ch.setMinimumHeight(72)
        self.list_ch.setVisible(False)
        self.card_ch = c2b
        self.card_ch.setVisible(False)
        b.addWidget(self.list_ch)
        self.add(c2b)

        c3 = Card()
        b = c3.body()
        self.row_out = PathRow("输出目录", "留空则导出到源文件所在的目录", "dir")
        b.addWidget(self.row_out)

        acts = QHBoxLayout()
        acts.setSpacing(10)
        self.btn_sel = QPushButton("抽取勾选的轨道")
        self.btn_sel.setObjectName("Primary")
        self.btn_sel.setFixedSize(150, 40)
        self.btn_sel.clicked.connect(self.run_selected)
        acts.addWidget(self.btn_sel)

        self.btn_all_a = QPushButton("抽取全部音频")
        self.btn_all_a.setObjectName("Ghost")
        self.btn_all_a.setFixedSize(126, 40)
        self.btn_all_a.clicked.connect(self.run_all_audio)
        acts.addWidget(self.btn_all_a)

        self.btn_all_s = QPushButton("抽取全部字幕")
        self.btn_all_s.setObjectName("Ghost")
        self.btn_all_s.setFixedSize(126, 40)
        self.btn_all_s.clicked.connect(self.run_all_sub)
        acts.addWidget(self.btn_all_s)
        acts.addStretch(1)
        b.addLayout(acts)
        self.add(c3)

        self.add_stretch()

        foot = QHBoxLayout()
        self.lb_state = QLabel("等待选择文件")
        self.lb_state.setObjectName("Status")
        foot.addWidget(self.lb_state, 1)
        host = QWidget()
        host.setLayout(foot)
        self.body.addWidget(host)

        self._set_buttons(False)

    @staticmethod
    def _fit(table, max_rows=12, min_rows=4, row=28):
        if table.rowCount():
            row = table.rowHeight(0)
        n = max(min_rows, min(table.rowCount(), max_rows))
        table.setFixedHeight(table.horizontalHeader().height() + row * n + 6)

    def load_tracks(self, path):
        self.media = path or ""
        self.tracks = []
        self.table.setRowCount(0)
        if not path or not os.path.isfile(path):
            self.lb_info.setText("")
            self.lb_state.setText("等待选择文件")
            self._fit(self.table)
            self.atts = []
            self.list_att.setRowCount(0)
            self.card_att.setVisible(False)
            self.lb_att.setText("")
            self.list_ch.setRowCount(0)
            self.card_ch.setVisible(False)
            self.lb_ch.setText("")
            self._set_buttons(False)
            return

        rows = list_tracks(self.tools.get("ffprobe"), path)
        self.tracks = rows
        for tr in rows:
            r = self.table.rowCount()
            self.table.insertRow(r)
            self.table.setCellWidget(r, 0, _make_check(False, center=True))

            spec = ""
            if tr["kind"] == "video":
                spec = f"{tr['width']}×{tr['height']}"
            elif tr["kind"] == "audio":
                spec = f"{tr['channels']} 声道" if tr["channels"] else ""

            fmt = tr["ext"] or ".bin"
            if not fmt.startswith("."):
                fmt = "." + fmt
            for col, text in ((1, KIND_CN.get(tr["kind"], tr["kind"])),
                              (2, tr["codec"]), (3, spec),
                              (4, tr["lang"]), (5, tr["title"]),
                              (6, fmt)):
                cell = QTableWidgetItem(text)
                cell.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                self.table.setItem(r, col, cell)

        self._fit(self.table)
        self._load_attachments(path)
        self._load_chapters(path)

        st = os.path.getsize(path)
        self.lb_info.setText(f"{len(rows)} 条轨道 · {human_size(st)}")
        self.lb_state.setText(f"已读取 {len(rows)} 条轨道")
        self._set_buttons(bool(rows))

    def _load_attachments(self, path):
        self.list_att.setRowCount(0)
        self.atts = list_attachments(self.tools.get("mkvmerge"), path) if path else []
        for att in self.atts:
            r = self.list_att.rowCount()
            self.list_att.insertRow(r)
            self.list_att.setCellWidget(r, 0, _make_check(True, center=True))
            for col, text in ((1, att["name"]), (2, ATTACH_CN.get(att["kind"], "其他")),
                              (3, att["size_text"])):
                cell = QTableWidgetItem(text)
                cell.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                self.list_att.setItem(r, col, cell)
        self._fit(self.list_att, max_rows=8)
        has = bool(self.atts)
        self.card_att.setVisible(has)
        self.list_att.setVisible(has)
        self.btn_att.setEnabled(has)
        self.lb_att.setText(f"共 {len(self.atts)} 个" if has else "这个文件没有附件")

    def _load_chapters(self, path):
        self.list_ch.setRowCount(0)
        chs = list_chapters(self.tools.get("ffprobe"), path) if path else []
        for ch in chs:
            r = self.list_ch.rowCount()
            self.list_ch.insertRow(r)
            for col, text in enumerate(
                    (ch["title"], ch["start_text"], ch["end_text"])):
                cell = QTableWidgetItem(text)
                cell.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                self.list_ch.setItem(r, col, cell)
        self._fit(self.list_ch, max_rows=8)
        has = bool(chs)
        self.card_ch.setVisible(has)
        self.list_ch.setVisible(has)
        self.btn_ch.setEnabled(has)
        self.lb_ch.setText(f"共 {len(chs)} 条" if has else "这个文件没有章节")

    def _set_buttons(self, on):
        self.btn_sel.setEnabled(on and not self._busy)
        self.btn_all_a.setEnabled(on and not self._busy)
        self.btn_all_s.setEnabled(on and not self._busy)
        self.btn_att.setEnabled(bool(self.list_att.rowCount()) and not self._busy)
        self.btn_ch.setEnabled(bool(self.list_ch.rowCount()) and not self._busy)

    def _run(self, title, fn):
        if self._busy:
            return
        tools = dict(self.tools)
        self.set_busy(True, title)
        self._set_buttons(False)

        def work(report, stopped):
            return fn(tools, report)

        t = Task(work)
        t.signals.progress.connect(self._on_progress)
        t.signals.done.connect(self._on_done)
        t.signals.failed.connect(self._on_failed)
        QThreadPool.globalInstance().start(t)

    def run_selected(self):
        picked = []
        for r, tr in enumerate(self.tracks):
            w = self.table.cellWidget(r, 0)
            if w and w.isChecked():
                picked.append(tr)
        if not picked:
            self._err("请至少勾选一条轨道")
            return

        media = self.media
        out_dir = self.row_out.value().strip()
        ffm = self.tools.get("ffmpeg")
        ffs = self.tools.get("ffprobe")

        def work(tools, report):
            ok_count, fails, outs = 0, [], []
            n = len(picked)
            for i, tr in enumerate(picked, 1):
                report(int((i - 1) / n * 100),
                       f"[{i}/{n}] 正在抽取{KIND_CN.get(tr['kind'], '')}轨…")
                name = f"{Path(media).stem}_{KIND_CN.get(tr['kind'], '')}{i}"
                ok, msg = extract_track(
                    tools.get("ffmpeg"), tools.get("ffprobe"), media,
                    tr["index"], tr["kind"], out_dir=out_dir, out_name=name)
                if ok:
                    ok_count += 1
                    outs.append(msg)
                else:
                    fails.append((name, msg))
            return ok_count, fails, outs

        self._run("正在抽取…", work)

    def run_attachments(self):
        media, out_dir = self.media, self.row_out.value().strip()
        if not media:
            return
        picked = []
        for r, att in enumerate(self.atts):
            w = self.list_att.cellWidget(r, 0)
            if w and w.isChecked():
                picked.append(att["id"])
        if not picked:
            self._err("请至少勾选一个附件")
            return

        def work(tools, report):
            return extract_attachments(tools.get("mkvextract"),
                                       tools.get("mkvmerge"), media, ids=picked,
                                       out_dir=out_dir,
                                       progress=lambda p, t: report(p, t))

        self._run("正在导出附件…", work)

    def run_chapters(self):
        media, out_dir = self.media, self.row_out.value().strip()
        if not media:
            return
        ffs = self.tools.get("ffprobe")
        ok, msg = extract_chapters(ffs, media, out_dir=out_dir)
        if ok:
            self.lb_state.setText(f"章节已导出 · {Path(msg).name}")
            self.progress.set_progress(100)
            self.progress.set_status(f"章节已导出 · {Path(msg).name}", "ok")
        else:
            self.lb_state.setText(msg)
            self.progress.set_status(msg, "err")
        self.progress.setVisible(True)

    def run_all_audio(self):
        media, out_dir = self.media, self.row_out.value().strip()

        def work(tools, report):
            report(None, "正在抽取全部音频…")
            return extract_all_audio(tools.get("ffmpeg"), tools.get("ffprobe"),
                                     media, out_dir=out_dir,
                                     progress=lambda p, t: report(p, t))

        self._run("正在抽取音频…", work)

    def run_all_sub(self):
        media, out_dir = self.media, self.row_out.value().strip()

        def work(tools, report):
            report(None, "正在抽取全部字幕…")
            return extract_all_subtitles(tools.get("ffmpeg"),
                                         tools.get("ffprobe"), media,
                                         out_dir=out_dir,
                                         progress=lambda p, t: report(p, t))

        self._run("正在抽取字幕…", work)

    def _on_progress(self, pct, txt):
        self.progress.set_progress(pct)
        self.progress.set_status(txt)

    def _on_done(self, result):
        self.end_busy()
        self._set_buttons(bool(self.tracks))
        ok_count, failures, outputs = result
        total = ok_count + len(failures)
        if failures:
            detail = "；".join(f"{n}：{m.splitlines()[0]}" for n, m in failures[:3])
            self.progress.set_status(
                f"完成 {ok_count}/{total} 条，{len(failures)} 条失败\n{detail}",
                "err")
            self.lb_state.setText(f"完成 {ok_count}/{total}")
        else:
            self.progress.set_progress(100)
            self.progress.set_status(f"全部完成 · 导出 {ok_count} 个文件", "ok")
            self.lb_state.setText(f"导出 {ok_count} 个文件")
        if outputs:
            self.progress.set_status(
                self.progress.status.text() + f"\n{Path(outputs[0]).parent}",
                "ok" if not failures else "err")
        self.progress.setVisible(True)

    def _on_failed(self, msg):
        self.end_busy()
        self._set_buttons(bool(self.tracks))
        self.progress.set_status(f"出错：{msg}", "err")
        self.progress.setVisible(True)
        self.lb_state.setText("出错")

    def _err(self, msg):
        self.lb_state.setText(msg)
        self.progress.set_status(msg, "err")
        self.progress.setVisible(True)

    def accept_exts(self):
        return MEDIA_EXTS

    def take_paths(self, paths):
        if paths:
            self.row_in.set_value(paths[0])

    def on_show(self):
        self.refresh_tools()
