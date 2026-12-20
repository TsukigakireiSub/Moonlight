from __future__ import annotations

import os
import re
from pathlib import Path

from PySide6.QtCore import (Qt, QThreadPool, QTimer, Signal)

from PySide6.QtGui import QIntValidator
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QGridLayout,
                               QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
                               QPushButton, QSizePolicy, QSpinBox, QVBoxLayout,
                               QWidget)

from ..core_cover import pair_lists
from ..core_encode import (SUBTITLE_EXTS, EncodeControl, EncodeJob, find_subtitles,
                           run_job)
from ..core_mux import unique_path

from ..media import probe
from ..tools import human_size, human_time, save_config
from ..ui.page import Page
from ..ui import theme
from ..presets import (FIELDS as PRESET_KEYS, load_all as load_presets,
                       remove as remove_preset, save as save_preset)

from ..ui.widgets import (Card, HeightStack, ListWithRemove, PathRow, ProgressLine,
                          SectionTitle, Task, ask_info, ask_text, ask_yes,
                          expand_dropped, open_in_explorer)

VIDEO_EXTS = {".mp4", ".mkv", ".mov", ".avi", ".ts", ".flv", ".webm",
              ".m2ts", ".mpg", ".mpeg", ".wmv", ".rmvb", ".m4v"}

PRESET_FFMPEG = ["ultrafast", "superfast", "veryfast", "faster", "fast",
                 "medium", "slow", "slower", "veryslow"]
PRESET_X = PRESET_FFMPEG + ["placebo"]

CODECS = [
    ("libx264", "H.264 / AVC (libx264)"),
    ("libx265", "H.265 / HEVC (libx265)"),
]

AUDIO_CODECS = [("aac", "AAC"), ("libopus", "Opus"), ("flac", "FLAC（无损）")]
LOSSLESS = {"flac"}

VIDEO_FILTER = "视频 (*.mp4 *.mkv *.mov *.avi *.ts *.flv *.webm *.m2ts *.mpg *.wmv *.rmvb)"
SUB_FILTER = "字幕 (*.ass *.ssa *.srt *.vtt *.sup)"
FONT_DIR = "fonts"


class _SizeEdit(QLineEdit):

    def __init__(self, placeholder, maximum, parent=None):
        super().__init__(parent)
        self.setPlaceholderText(placeholder)
        self.setValidator(QIntValidator(0, maximum, self))
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setClearButtonEnabled(False)

    def value(self):
        t = self.text().strip()
        return int(t) if t.isdigit() else 0

    def set_value(self, v):
        self.setText(str(int(v)) if int(v) > 0 else "")


def _lbl(text):
    lb = QLabel(text)
    lb.setObjectName("FieldLabel")
    lb.setMinimumWidth(66)
    return lb


def _auto_fonts_dir(sub_path):
    if not sub_path:
        return ""
    d = Path(sub_path).parent / FONT_DIR
    return str(d) if d.is_dir() else ""


def _job_from_state(state, video, sub, out):
    job = EncodeJob()
    job.input_path = video
    job.output_path = out
    job.encoder = state.get("encoder", "ffmpeg")
    job.codec = state.get("codec", "libx264")
    job.crf = int(state.get("crf", 22))
    job.preset = state.get("preset", "slow")
    job.extra_args = state.get("extra", "")
    job.output_depth = int(state.get("depth", 8))
    job.width = int(state.get("width", 0) or 0)
    job.height = int(state.get("height", 0) or 0)
    job.fps = str(state.get("fps", "") or "").strip()
    job.container = state.get("container", "mp4")
    job.audio_mode = state.get("audio_mode", "copy")
    job.audio_codec = state.get("audio_codec", "aac")
    job.audio_bitrate = state.get("audio_bitrate", "192k")
    job.audio_level = int(state.get("audio_level", 6))
    job.audio_channels = state.get("audio_channels", "source")
    job.sub_path = sub or ""
    job.hardsub = bool(sub)
    job.fonts_dir = _auto_fonts_dir(sub)
    job.deinterlace = bool(state.get("deinterlace", False))
    job.vsfiltermod = bool(state.get("vsfiltermod", False))
    return job


def _default_output(video, container):
    p = Path(video)
    return str(unique_path(p.parent / f"{p.stem}_压制.{container}"))


class EncodeParams(QWidget):

    def __init__(self, app, parent=None):
        super().__init__(parent)
        self.app = app
        self._loading = False
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(700)
        self._save_timer.timeout.connect(self._persist)

        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)

        self._build_audio(lay)
        self._build_video(lay)
        self._load_state({**(self.app.cfg.get("encode_last") or {}), "extra": ""})
        self._refresh_presets()

    def showEvent(self, e):
        super().showEvent(e)
        need = self.sizeHint().height()
        if need > self.minimumHeight():
            self.setMinimumHeight(need)

    def _build_audio(self, lay):
        c = Card()
        b = c.body()
        b.addWidget(SectionTitle("音频"))

        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(_lbl("处理方式"))
        self.cmb_amode = QComboBox()
        self.cmb_amode.addItem("复制音频流", "copy")
        self.cmb_amode.addItem("重新编码", "encode")
        self.cmb_amode.setMinimumWidth(150)
        self.cmb_amode.currentIndexChanged.connect(self._on_amode)
        row.addWidget(self.cmb_amode)
        row.addStretch(1)
        b.addLayout(row)

        self.amore = QWidget()
        r2 = QHBoxLayout(self.amore)
        r2.setContentsMargins(0, 0, 0, 0)
        r2.setSpacing(12)
        r2.addWidget(_lbl("编码"))
        self.cmb_acodec = QComboBox()
        for k, t in AUDIO_CODECS:
            self.cmb_acodec.addItem(t, k)
        self.cmb_acodec.setMinimumWidth(150)
        self.cmb_acodec.currentIndexChanged.connect(self._on_acodec)
        r2.addWidget(self.cmb_acodec)

        self.lb_rate = _lbl("码率")
        r2.addWidget(self.lb_rate)
        self.ed_abitrate = QLineEdit("192k")
        self.ed_abitrate.setFixedWidth(90)
        r2.addWidget(self.ed_abitrate)

        self.lb_level = _lbl("压缩级别")
        r2.addWidget(self.lb_level)
        self.cmb_alevel = QComboBox()
        for i in range(9):
            self.cmb_alevel.addItem(f"level {i}", i)
        self.cmb_alevel.setCurrentIndex(6)
        self.cmb_alevel.setFixedWidth(110)
        r2.addWidget(self.cmb_alevel)

        r2.addWidget(_lbl("声道"))
        self.cmb_ach = QComboBox()
        self.cmb_ach.addItem("与源文件一致", "source")
        self.cmb_ach.addItem("立体声", "stereo")
        self.cmb_ach.setMinimumWidth(130)
        r2.addWidget(self.cmb_ach)
        r2.addStretch(1)
        b.addWidget(self.amore)

        self.lb_audio_hint = QLabel("直接沿用视频里的音轨，不重新编码，速度最快、音质无损。")
        self.lb_audio_hint.setObjectName("Hint")
        self.lb_audio_hint.setWordWrap(True)
        b.addWidget(self.lb_audio_hint)
        lay.addWidget(c)

        for w in (self.cmb_acodec, self.cmb_alevel, self.cmb_ach):
            w.currentIndexChanged.connect(self._touch)
        self.ed_abitrate.textEdited.connect(self._touch)

    def _on_amode(self):
        encode = self.cmb_amode.currentData() == "encode"
        self.amore.setVisible(encode)
        self.lb_audio_hint.setText(
            "直接沿用视频里的音轨，不重新编码，速度最快、音质无损。")
        self.lb_audio_hint.setVisible(not encode)
        self._touch()

    def _on_acodec(self):
        codec = self.cmb_acodec.currentData()
        lossless = codec in LOSSLESS
        self.lb_rate.setVisible(not lossless)
        self.ed_abitrate.setVisible(not lossless)
        self.lb_level.setVisible(lossless)
        self.cmb_alevel.setVisible(lossless)
        self._touch()

    def _build_video(self, lay):
        c = Card()
        b = c.body()

        head = QHBoxLayout()
        head.setSpacing(10)
        head.addWidget(SectionTitle("编码参数"))
        head.addStretch(1)
        head.addWidget(_lbl("参数预设"))
        self.cmb_pset = QComboBox()
        self.cmb_pset.setMinimumWidth(170)
        self.cmb_pset.currentIndexChanged.connect(self._apply_preset)
        head.addWidget(self.cmb_pset)

        self.btn_psave = QPushButton("保存为新的预设")
        self.btn_psave.setObjectName("Mini")
        self.btn_psave.setFixedHeight(24)
        self.btn_psave.clicked.connect(self._save_preset)
        head.addWidget(self.btn_psave)

        self.btn_pupd = QPushButton("保存修改")
        self.btn_pupd.setObjectName("Mini")
        self.btn_pupd.setFixedHeight(24)
        self.btn_pupd.setToolTip("把当前参数直接覆盖到选中的预设上")
        self.btn_pupd.setEnabled(False)
        self.btn_pupd.clicked.connect(self._update_preset)
        head.addWidget(self.btn_pupd)

        self.btn_pdel = QPushButton("删除预设")
        self.btn_pdel.setObjectName("Mini")
        self.btn_pdel.setFixedHeight(24)
        self.btn_pdel.setToolTip("删除当前选中的参数预设")
        self.btn_pdel.clicked.connect(self._delete_preset)
        head.addWidget(self.btn_pdel)
        b.addLayout(head)

        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)

        grid.addWidget(_lbl("编码器"), 0, 0)
        self.cmb_encoder = QComboBox()
        self.cmb_encoder.addItem("ffmpeg（内置 libx264/libx265）", "ffmpeg")
        self.cmb_encoder.addItem("x264", "x264")
        self.cmb_encoder.addItem("x265", "x265")
        self.cmb_encoder.currentIndexChanged.connect(self._on_encoder)
        grid.addWidget(self.cmb_encoder, 0, 1)

        grid.addWidget(_lbl("编码格式"), 0, 2)
        self.cmb_codec = QComboBox()
        for k, t in CODECS:
            self.cmb_codec.addItem(t, k)
        self.cmb_codec.currentIndexChanged.connect(self._on_codec)
        grid.addWidget(self.cmb_codec, 0, 3)

        grid.addWidget(_lbl("CRF"), 1, 0)
        self.sp_crf = QSpinBox()
        self.sp_crf.setRange(0, 51)
        self.sp_crf.setValue(22)
        self.sp_crf.setToolTip("数值越小画质越好、体积越大")
        grid.addWidget(self.sp_crf, 1, 1)

        grid.addWidget(_lbl("预设"), 1, 2)
        self.cmb_preset = QComboBox()
        for p in PRESET_FFMPEG:
            self.cmb_preset.addItem(p)
        grid.addWidget(self.cmb_preset, 1, 3)

        grid.addWidget(_lbl("位深"), 2, 0)
        self.cmb_depth = QComboBox()
        self.cmb_depth.addItem("8 bit", 8)
        self.cmb_depth.addItem("10 bit", 10)
        grid.addWidget(self.cmb_depth, 2, 1)

        grid.addWidget(_lbl("容器"), 2, 2)
        self.cmb_container = QComboBox()
        self.cmb_container.addItem("MP4", "mp4")
        self.cmb_container.addItem("MKV", "mkv")
        grid.addWidget(self.cmb_container, 2, 3)

        grid.addWidget(_lbl("分辨率"), 3, 0)
        wh = QWidget()
        wl = QHBoxLayout(wh)
        wl.setContentsMargins(0, 0, 0, 0)
        wl.setSpacing(2)
        self.sp_w = _SizeEdit("默认宽度", 7680)
        wl.addWidget(self.sp_w, 1)
        x = QLabel("×")
        x.setStyleSheet(f"color:{theme.C_TEXT3};")
        x.setFixedWidth(16)
        x.setAlignment(Qt.AlignCenter)
        wl.addWidget(x)
        self.sp_h = _SizeEdit("默认高度", 4320)
        wl.addWidget(self.sp_h, 1)
        grid.addWidget(wh, 3, 1)

        grid.addWidget(_lbl("帧率"), 3, 2)
        self.ed_fps = QLineEdit()
        self.ed_fps.setPlaceholderText("例如 24000/1001，留空则保持原帧率")
        grid.addWidget(self.ed_fps, 3, 3)

        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        b.addLayout(grid)

        lb_extra = _lbl("附加参数")
        lb_extra.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        grid.addWidget(lb_extra, 4, 0)
        self.ed_extra = QPlainTextEdit()
        self.ed_extra.setPlaceholderText(
            "支持 x264 / x265 原生命令行参数，例如 --deblock 1:1 --keyint 360 --aq-strength 0.6\n"
            "选择 ffmpeg 时会自动将 x264 / x265 命令转换成 ffmpeg 命令")
        self.ed_extra.setFixedHeight(84)
        self.ed_extra.setTabChangesFocus(True)
        grid.addWidget(self.ed_extra, 4, 1, 1, 3)

        lb_other = _lbl("其他设置")
        lb_other.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        grid.addWidget(lb_other, 5, 0)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(18)
        self.ck_deint = QCheckBox("视频反交错")
        self.ck_deint.setToolTip(
            "用 VapourSynth 的 TFM + TDecimate 做反交错，适合隔行的片源")
        self.ck_vsfm = QCheckBox("字幕使用 VSFilterMod")
        self.ck_vsfm.setToolTip(
            "用 VSFilterMod 渲染硬字幕，支持 \\t、\\clip 等 libass 之外的扩展语法")
        row.addWidget(self.ck_deint)
        row.addWidget(self.ck_vsfm)
        row.addStretch(1)
        grid.addLayout(row, 5, 1, 1, 3)

        lay.addWidget(c)

        self.sp_crf.valueChanged.connect(self._touch)
        self.sp_w.textChanged.connect(self._touch)
        self.sp_h.textChanged.connect(self._touch)
        for w in (self.cmb_preset, self.cmb_depth, self.cmb_container):
            w.currentIndexChanged.connect(self._touch)
        self.ed_fps.textEdited.connect(self._touch)
        self.ed_extra.textChanged.connect(self._touch)

    def _on_encoder(self):
        enc = self.cmb_encoder.currentData()
        is_ff = enc == "ffmpeg"
        self.cmb_codec.setEnabled(is_ff)
        if not is_ff:
            self._force_codec()
        cur = self.cmb_preset.currentText()
        self.cmb_preset.clear()
        for p in (PRESET_FFMPEG if is_ff else PRESET_X):
            self.cmb_preset.addItem(p)
        self.cmb_preset.setCurrentText(cur if cur in
                                       (PRESET_FFMPEG if is_ff else PRESET_X)
                                       else "slow")
        self._sync_depth()
        self._touch()

    def _force_codec(self):
        enc = self.cmb_encoder.currentData()
        if enc == "ffmpeg":
            return
        want = "libx265" if enc == "x265" else "libx264"
        for i in range(self.cmb_codec.count()):
            if self.cmb_codec.itemData(i) == want:
                if self.cmb_codec.currentIndex() != i:
                    self.cmb_codec.setCurrentIndex(i)
                break

    def _on_codec(self):
        if self.cmb_encoder.currentData() == "ffmpeg":
            self.cmb_depth.setCurrentIndex(
                1 if self.cmb_codec.currentData() == "libx265" else 0)
        self._sync_depth()
        self._touch()

    def _sync_depth(self):
        enc = self.cmb_encoder.currentData()
        self.cmb_depth.setEnabled(enc in ("x264", "x265") or
                                  self.cmb_codec.currentData() == "libx265")

    def state(self):
        extra = self.ed_extra.toPlainText().strip().replace("\n", " ")
        return {
            "encoder": self.cmb_encoder.currentData(),
            "codec": self.cmb_codec.currentData(),
            "crf": self.sp_crf.value(),
            "preset": self.cmb_preset.currentText(),
            "depth": self.cmb_depth.currentData(),
            "width": self.sp_w.value(),
            "height": self.sp_h.value(),
            "fps": self.ed_fps.text().strip(),
            "container": self.cmb_container.currentData(),
            "extra": extra,
            "audio_mode": self.cmb_amode.currentData(),
            "audio_codec": self.cmb_acodec.currentData(),
            "audio_bitrate": self.ed_abitrate.text().strip() or "192k",
            "audio_level": self.cmb_alevel.currentData(),
            "audio_channels": self.cmb_ach.currentData(),
            "deinterlace": self.ck_deint.isChecked(),
            "vsfiltermod": self.ck_vsfm.isChecked(),
        }

    def _load_state(self, s):
        self.ck_deint.setChecked(False)
        self.ck_vsfm.setChecked(False)
        if not s:
            self.cmb_preset.setCurrentText("slow")
            self._on_amode()
            self._on_acodec()
            self._sync_depth()
            return
        self._loading = True
        try:
            idx = self.cmb_encoder.findData(s.get("encoder", "ffmpeg"))
            if idx >= 0:
                self.cmb_encoder.setCurrentIndex(idx)
            idx = self.cmb_codec.findData(s.get("codec", "libx264"))
            if idx >= 0:
                self.cmb_codec.setCurrentIndex(idx)
            self.sp_crf.setValue(int(s.get("crf", 22)))
            self.cmb_preset.setCurrentText(s.get("preset", "slow"))
            idx = self.cmb_depth.findData(int(s.get("depth", 8)))
            if idx >= 0:
                self.cmb_depth.setCurrentIndex(idx)
            self.sp_w.set_value(int(s.get("width", 0) or 0))
            self.sp_h.set_value(int(s.get("height", 0) or 0))
            self.ed_fps.setText(str(s.get("fps", "")))
            idx = self.cmb_container.findData(s.get("container", "mp4"))
            if idx >= 0:
                self.cmb_container.setCurrentIndex(idx)
            self.ed_extra.setPlainText(str(s.get("extra", "")))
            idx = self.cmb_amode.findData(s.get("audio_mode", "copy"))
            if idx >= 0:
                self.cmb_amode.setCurrentIndex(idx)
            idx = self.cmb_acodec.findData(s.get("audio_codec", "aac"))
            if idx >= 0:
                self.cmb_acodec.setCurrentIndex(idx)
            self.ed_abitrate.setText(str(s.get("audio_bitrate", "192k")))
            self.cmb_alevel.setCurrentIndex(int(s.get("audio_level", 6)))
            idx = self.cmb_ach.findData(s.get("audio_channels", "source"))
            if idx >= 0:
                self.cmb_ach.setCurrentIndex(idx)
        finally:
            self._loading = False
        self._force_codec()
        self._on_amode()
        self._on_acodec()
        self._sync_depth()

    def _touch(self, *_):
        if self._loading:
            return
        self._save_timer.start()
        if hasattr(self, "btn_pupd"):
            self.btn_pupd.setEnabled(
                bool(self.cmb_pset.currentData()) and self._preset_dirty())

    def _persist(self):
        st = self.state()
        st.pop("extra", None)
        st.pop("deinterlace", None)
        st.pop("vsfiltermod", None)
        self.app.cfg["encode_last"] = st
        save_config(self.app.cfg)

    def _presets(self):
        return load_presets()

    def _refresh_presets(self):
        cur = self.cmb_pset.currentData()
        self.cmb_pset.blockSignals(True)
        self.cmb_pset.clear()
        self.cmb_pset.addItem("（不使用预设）", None)
        for p in self._presets():
            self.cmb_pset.addItem(p.get("name", "未命名"), p.get("name"))
        self.cmb_pset.blockSignals(False)
        i = self.cmb_pset.findData(cur) if cur else 0
        self.cmb_pset.setCurrentIndex(i if i > 0 else 0)
        self._sync_preset_buttons()

    def _sync_preset_buttons(self):
        name = self.cmb_pset.currentData()
        has = bool(name)
        self.btn_pdel.setEnabled(has)
        self.btn_pupd.setEnabled(has and self._preset_dirty())

    def _preset_dirty(self):
        name = self.cmb_pset.currentData()
        if not name:
            return False
        for p in self._presets():
            if p.get("name") != name:
                continue
            st = self.state()
            return any(str(st.get(k, "")) != str(p.get(k, ""))
                       for k in PRESET_KEYS)
        return False

    def _apply_preset(self):
        name = self.cmb_pset.currentData()
        if not name:
            self._sync_preset_buttons()
            return
        for p in self._presets():
            if p.get("name") == name:
                self._loading = True
                try:
                    s = dict(p)
                    s.pop("name", None)
                    self._load_state({**self.state(), **s})
                finally:
                    self._loading = False
                break
        self._sync_preset_buttons()

    def _save_preset(self):
        name, ok = ask_text(
            self, "保存参数预设",
            "给这套参数起个名字（同名会直接覆盖）：",
            default=self.cmb_pset.currentData() or "")
        name = (name or "").strip()
        if not ok or not name:
            return
        ok2, where = save_preset(name, self.state())
        if not ok2:
            ask_info(self, "保存失败", f"写不进预设目录：\n{where}")
            return
        self._refresh_presets()
        i = self.cmb_pset.findData(name)
        if i > 0:
            self.cmb_pset.setCurrentIndex(i)
        self._sync_preset_buttons()

    def _update_preset(self):
        name = self.cmb_pset.currentData()
        if not name:
            return
        ok, where = save_preset(name, self.state())
        if not ok:
            ask_info(self, "保存失败", f"写不进预设目录：\n{where}")
            return
        self._refresh_presets()
        i = self.cmb_pset.findData(name)
        if i > 0:
            self.cmb_pset.setCurrentIndex(i)
        self._sync_preset_buttons()

    def _delete_preset(self):
        name = self.cmb_pset.currentData()
        if not name:
            return
        if not ask_yes(self, "删除预设", f"是否删除预设「{name}」？"):
            return
        remove_preset(name)
        self._refresh_presets()


class _PaneBase(QWidget):

    def run(self):
        if self.page._busy:
            return
        try:
            self._run()
        except Exception as e:
            self.lb_state.setText(f"无法开始：{e}")
            self.page.progress.set_status(f"无法开始：{e}", "err")
            self.page.progress.setVisible(True)

    def stop(self):
        self.page.stop_jobs()

    def toggle_pause(self):
        self.page.toggle_pause()
        self.sync_pause(self.page.is_paused())

    def sync_pause(self, paused):
        self.btn_pause.setText("继续" if paused else "暂停")


class SinglePane(_PaneBase):

    def __init__(self, page, parent=None):
        super().__init__(parent)
        self.page = page
        self.params = None
        self.video = ""
        self.info = {}
        self._out_manual = False
        self._audio_manual = False

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)

        c = Card()
        b = c.body()
        b.addWidget(SectionTitle("输入"))
        self.row_in = PathRow("视频输入", "选择视频文件", "file",
                              VIDEO_FILTER, label_width=66)
        self.row_in.changed.connect(self.on_input)
        b.addWidget(self.row_in)

        self.row_audio = PathRow(
            "音频输入", "默认使用视频的第一条音轨", "file",
            "音频 (*.aac *.m4a *.mp3 *.flac *.wav *.ac3 *.eac3 *.dts *.opus *.ogg)",
            label_width=66)
        self.row_audio.edit.textEdited.connect(self._mark_audio_manual)
        b.addWidget(self.row_audio)

        self.row_sub = PathRow("字幕文件", "支持 .ass / .srt / .sup，可留空",
                               "file", SUB_FILTER, label_width=66)
        b.addWidget(self.row_sub)

        self.lb_info = QLabel("")
        self.lb_info.setObjectName("Hint")
        self.lb_info.setWordWrap(True)
        b.addWidget(self.lb_info)
        lay.addWidget(c)

        self.params_host = QWidget()
        self.params_host.setSizePolicy(QSizePolicy.Preferred,
                                       QSizePolicy.Minimum)
        self.params_lay = QVBoxLayout(self.params_host)
        self.params_lay.setContentsMargins(0, 0, 0, 0)
        self.params_lay.setSpacing(0)
        lay.addWidget(self.params_host)

        c3 = Card()
        b = c3.body()
        b.addWidget(SectionTitle("输出"))
        self.row_out = PathRow("输出文件", "默认为「原名_压制.mp4」", "save",
                               "视频 (*.mp4 *.mkv)", label_width=66)
        self.row_out.edit.textEdited.connect(self._mark_out_manual)
        b.addWidget(self.row_out)
        lay.addWidget(c3)
        lay.addStretch(1)

        foot = QHBoxLayout()
        foot.setSpacing(10)
        self.lb_state = QLabel("等待选择视频")
        self.lb_state.setObjectName("Status")
        foot.addWidget(self.lb_state, 1)

        self.btn_pause = QPushButton("暂停")
        self.btn_pause.setObjectName("Ghost")
        self.btn_pause.setFixedSize(80, 40)
        self.btn_pause.setEnabled(False)
        self.btn_pause.clicked.connect(self.toggle_pause)
        foot.addWidget(self.btn_pause)

        self.btn_stop = QPushButton("停止")
        self.btn_stop.setObjectName("Danger")
        self.btn_stop.setFixedSize(80, 40)
        self.btn_stop.setEnabled(False)
        self.btn_stop.setToolTip("立即停止当前任务，已编码的部分不会保留")
        self.btn_stop.clicked.connect(self.stop)
        foot.addWidget(self.btn_stop)

        self.btn_run = QPushButton("开始压制")
        self.btn_run.setObjectName("Primary")
        self.btn_run.setFixedSize(126, 40)
        self.btn_run.clicked.connect(self.run)
        foot.addWidget(self.btn_run)
        lay.addLayout(foot)

    def set_params(self, w):
        self.params = w
        self.params_lay.addWidget(w)

    def _mark_out_manual(self, *_):
        self._out_manual = True

    def _mark_audio_manual(self, *_):
        self._audio_manual = True

    def _match_subtitle(self, video_path):
        cands = find_subtitles(video_path)
        if cands:
            self.row_sub.set_value(cands[0][0])
            self.row_sub.setToolTip(
                f"同目录找到的字幕：{Path(cands[0][0]).name}"
                + (f" 等 {len(cands)} 份" if len(cands) > 1 else ""))
        else:
            self.row_sub.set_value("")
            self.row_sub.setToolTip("这个视频旁边没有找到同名字幕")

    def on_input(self, path):
        self.video = path
        self.info = {}
        if path and self.row_in.value() != path:
            self.row_in.set_value(path)
        if not path or not os.path.isfile(path):
            self.lb_info.setText("")
            self.lb_state.setText("等待选择视频")
            return

        info = probe(self.page.tools.get("ffprobe"), path)
        if not info:
            self.lb_info.setText("无法读取视频信息")
            return

        self.info = info
        txt = (f"{info['width']}×{info['height']}　"
               f"{human_time(info['duration'])}　{human_size(info['size'])}　"
               f"{info['format']}")
        aud = [s for s in info["streams"] if s.get("codec_type") == "audio"]
        if aud:
            txt += f"　· 音轨 {len(aud)} 条"
        subs = [s for s in info["streams"] if s.get("codec_type") == "subtitle"]
        if subs:
            txt += f"　· 内嵌字幕 {len(subs)} 条"
        self.lb_info.setText(txt)

        if not self._audio_manual or not self.row_audio.value():
            self.row_audio.set_value(path)
            self._audio_manual = False
        self.row_audio.setToolTip(
            f"默认取这个视频的第 1 条音轨（共 {len(aud)} 条）；"
            f"也可以拖入或填入其它音频文件")

        self._match_subtitle(path)

        if not self._out_manual or not self.row_out.value():
            self.row_out.set_value(
                _default_output(path, self.params.cmb_container.currentData()))
            self._out_manual = False

        self.lb_state.setText("已就绪，点击「开始压制」")

    def collect(self):
        if not self.video or not os.path.isfile(self.video):
            return None, "请先选择视频文件"

        st = self.params.state()
        sub = self.row_sub.value().strip()
        if sub:
            if not os.path.isfile(sub):
                return None, f"字幕文件不存在：{Path(sub).name}"
            if Path(sub).suffix.lower() not in SUBTITLE_EXTS:
                return None, (f"这个字幕格式不能压制进画面：{Path(sub).name}，"
                              f"请换成 ass / srt / vtt")

        ai = self.row_audio.value().strip()
        if ai and os.path.normcase(ai) == os.path.normcase(self.video):
            ai = ""
        if ai and not os.path.isfile(ai):
            return None, f"音频文件不存在：{ai}"

        out = self.row_out.value().strip()
        if not out:
            out = _default_output(self.video, st["container"])
        if Path(out).suffix.lower() != f".{st['container']}":
            out = str(Path(out).with_suffix(f".{st['container']}"))
        out = str(unique_path(out))

        job = _job_from_state(st, self.video, sub, out)
        job.audio_input = ai
        return job, ""

    def _run(self):
        job, err = self.collect()
        if err:
            self.lb_state.setText(err)
            self.page.progress.set_status(err, "err")
            self.page.progress.setVisible(True)
            return
        self.page.start_jobs([(job, "")])

    def set_running(self, running):
        self.btn_run.setEnabled(not running)
        self.btn_stop.setEnabled(running)
        self.btn_pause.setEnabled(running)
        if running:
            self.lb_state.setText("压制中…")
        else:
            self.sync_pause(False)


class _ListCard(Card):

    changed = Signal()

    def __init__(self, title, hint, exts, parent=None):
        super().__init__(parent)
        self.exts = exts
        b = self.body()

        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(SectionTitle(title))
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
        b.addLayout(head)

        self.list = ListWithRemove(numbered=True)
        self.list.setMinimumHeight(196)
        b.addWidget(self.list, 1)

        self.hint = QLabel(hint)
        self.hint.setObjectName("Hint")
        self.hint.setWordWrap(True)
        b.addWidget(self.hint)

        self.list.remove_at.connect(self._on_remove)
        self.list.files_dropped.connect(
            lambda paths: self.add(expand_dropped(paths, self.exts)))
        self.list.order_changed.connect(self.sync)

    def pick(self):
        filt = "文件 (" + " ".join(f"*{e}" for e in sorted(self.exts)) + ")"
        got, _ = QFileDialog.getOpenFileNames(self, "选择文件",
                                              str(Path.home()), filt)
        if got:
            self.add(got)

    def add(self, paths):
        n = self.list.add_paths(paths, self.exts)
        self.sync()
        if n:
            self.changed.emit()
        return n

    def clear(self):
        if not self.list.count():
            return
        self.list.clear()
        self.sync()
        self.changed.emit()

    def _on_remove(self, row):
        self.list.takeItem(row)
        self.sync()
        self.changed.emit()

    def files(self):
        return self.list.paths()

    def sync(self):
        n = len(self.files())
        self.lb_count.setText(f"{n} 个")
        self.btn_clear.setEnabled(n > 0)


class BatchPane(_PaneBase):

    def __init__(self, page, parent=None):
        super().__init__(parent)
        self.page = page
        self.params = None
        self._task = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)

        row = QHBoxLayout()
        row.setSpacing(14)
        self.card_v = _ListCard(
            "视频列表", "可直接拖入文件或文件夹，按住文件拖动可调整顺序",
            VIDEO_EXTS)
        self.card_s = _ListCard(
            "字幕列表（可选）", "可选，添加后按顺序压制，留空则不压制字幕",
            SUBTITLE_EXTS)
        row.addWidget(self.card_v, 1)
        row.addWidget(self.card_s, 1)
        lay.addLayout(row)

        self.lb_note = QLabel("")
        self.lb_note.setObjectName("Note")
        self.lb_note.setWordWrap(True)
        self.lb_note.setVisible(False)
        lay.addWidget(self.lb_note)

        self.params_host = QWidget()
        self.params_host.setSizePolicy(QSizePolicy.Preferred,
                                       QSizePolicy.Minimum)
        self.params_lay = QVBoxLayout(self.params_host)
        self.params_lay.setContentsMargins(0, 0, 0, 0)
        self.params_lay.setSpacing(0)
        lay.addWidget(self.params_host)

        c = Card()
        b = c.body()
        b.addWidget(SectionTitle("输出"))
        self.row_out = PathRow("输出目录", "留空则输出到各视频所在目录", "dir",
                               label_width=66)
        b.addWidget(self.row_out)
        lay.addWidget(c)
        lay.addStretch(1)

        foot = QHBoxLayout()
        foot.setSpacing(10)
        self.lb_state = QLabel("等待添加视频")
        self.lb_state.setObjectName("Status")
        foot.addWidget(self.lb_state, 1)

        self.btn_pause = QPushButton("暂停")
        self.btn_pause.setObjectName("Ghost")
        self.btn_pause.setFixedSize(80, 40)
        self.btn_pause.setEnabled(False)
        self.btn_pause.clicked.connect(self.toggle_pause)
        foot.addWidget(self.btn_pause)

        self.btn_stop = QPushButton("停止")
        self.btn_stop.setObjectName("Danger")
        self.btn_stop.setFixedSize(80, 40)
        self.btn_stop.setEnabled(False)
        self.btn_stop.setToolTip("立即停止当前任务，剩余视频不再处理")
        self.btn_stop.clicked.connect(self.stop)
        foot.addWidget(self.btn_stop)

        self.btn_run = QPushButton("开始批量压制")
        self.btn_run.setObjectName("Primary")
        self.btn_run.setFixedSize(140, 40)
        self.btn_run.clicked.connect(self.run)
        foot.addWidget(self.btn_run)
        lay.addLayout(foot)

        for c_ in (self.card_v, self.card_s):
            c_.changed.connect(self.refresh)
            c_.list.order_changed.connect(self.refresh)
        self.refresh()

    def refresh(self):
        vs = self.card_v.files()
        ss = self.card_s.files()
        self.card_v.sync()
        self.card_s.sync()

        if not vs:
            self.lb_note.setVisible(False)
            self.lb_state.setText("等待添加视频")
            self.btn_run.setEnabled(False)
            return

        if not ss:
            self.lb_note.setVisible(False)
            self.lb_state.setText(f"已就绪，共 {len(vs)} 个视频（不压制字幕）")
        elif len(ss) == len(vs):
            self.lb_note.setVisible(False)
            self.lb_state.setText(f"已就绪，共 {len(vs)} 组")
        else:
            n = min(len(vs), len(ss))
            self.lb_note.setVisible(True)
            self.lb_note.setText(
                f"视频 {len(vs)} 个、字幕 {len(ss)} 个，数量不一致，"
                f"只会压制前 {n} 组")
            self.lb_note.setProperty("warn", True)
            self.lb_state.setText("视频与字幕数量不一致")
        self.btn_run.setEnabled(not self.page._busy)

    def take_paths(self, paths):
        vids = [p for p in paths if Path(p).suffix.lower() in VIDEO_EXTS]
        subs = [p for p in paths if Path(p).suffix.lower() in SUBTITLE_EXTS]
        if vids:
            self.card_v.add(vids)
        if subs:
            self.card_s.add(subs)
        self.refresh()

    def _run(self):
        vs = self.card_v.files()
        if not vs:
            self.lb_state.setText("请先添加视频")
            return
        ss = self.card_s.files()

        st = self.params.state()
        ext = st["container"]
        outdir = self.row_out.value().strip()
        if outdir:
            try:
                Path(outdir).mkdir(parents=True, exist_ok=True)
            except Exception:
                self.lb_state.setText(f"无法创建输出目录：{outdir}")
                return

        jobs = []
        total = min(len(vs), len(ss)) if ss else len(vs)
        used = set()
        for i in range(total):
            v = vs[i]
            s = ss[i] if ss else ""
            if outdir:
                base = Path(outdir) / f"{Path(v).stem}_压制.{ext}"
            else:
                base = Path(v).parent / f"{Path(v).stem}_压制.{ext}"
            out = str(unique_path(base))
            n = 1
            while os.path.normcase(out) in used:
                out = str(unique_path(base.with_name(
                    f"{base.stem} ({n}){base.suffix}")))
                n += 1
            used.add(os.path.normcase(out))
            jobs.append((_job_from_state(st, v, s, out), Path(v).name))
        self.page.start_jobs(jobs)

    def set_running(self, running):
        self.btn_run.setEnabled(not running and bool(self.card_v.files()))
        self.btn_stop.setEnabled(running)
        self.btn_pause.setEnabled(running)
        if running:
            self.lb_state.setText("压制中…")
        else:
            self.sync_pause(False)


class EncodePage(Page):
    title = "压制"
    desc = "重编码视频，可自定义参数"

    def build(self):
        self._task = None
        self._control = None
        self._paused = False

        top = QWidget()
        tl = QHBoxLayout(top)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(8)
        self.btn_single = QPushButton("单个压制")
        self.btn_batch = QPushButton("批量压制")
        for b in (self.btn_single, self.btn_batch):
            b.setObjectName("Seg")
            b.setCheckable(True)

            b.setCursor(Qt.PointingHandCursor)
            tl.addWidget(b)
        self.btn_single.setChecked(True)
        tl.addStretch(1)
        self.add_fixed(top)

        self.single = SinglePane(self)
        self.batch = BatchPane(self)
        self.params = EncodeParams(self.app)
        self.single.set_params(self.params)
        self.batch.params = self.params

        self.stack = HeightStack()
        self.stack.addWidget(self.single)
        self.stack.addWidget(self.batch)
        self.add(self.stack)
        self.stack.relayout()

        self.btn_single.clicked.connect(lambda: self.switch(0))
        self.btn_batch.clicked.connect(lambda: self.switch(1))

    def switch(self, idx):
        if idx == 1:
            self.batch.params_lay.addWidget(self.params)
        else:
            self.single.params_lay.addWidget(self.params)
        self.stack.setCurrentIndex(idx)
        self.stack.relayout()
        self.btn_single.setChecked(idx == 0)
        self.btn_batch.setChecked(idx == 1)
        if idx == 1:
            self.batch.refresh()

    def current_pane(self):
        return self.single if self.stack.currentIndex() == 0 else self.batch

    def start_jobs(self, jobs):
        if self._busy or not jobs:
            return
        tools = dict(self.tools)
        total = len(jobs)
        ctl = EncodeControl()
        self._control = ctl
        self._paused = False
        self.set_busy(True, f"准备压制 1/{total}…")
        self.single.set_running(True)
        self.batch.set_running(True)
        self.progress.setVisible(True)
        self.progress.set_progress(0)
        QTimer.singleShot(60, lambda: self.scroll.ensureWidgetVisible(self.progress, 0, 40))

        def work(report, stopped):
            done = 0
            fails = []
            outs = []
            for i, (job, name) in enumerate(jobs):
                if stopped() or ctl.stopped():
                    break
                tag = f"[{i + 1}/{total}] " if total > 1 else ""

                def on_p(pct, txt, _i=i, _n=name, _t=tag):
                    if total == 1:
                        report(pct, f"{_t}{txt}")
                    else:
                        base = _i * 100.0 / total
                        span = 100.0 / total
                        v = None if pct is None else base + pct * span / 100.0
                        report(v, f"{_t}{_n} · {txt}")

                ok, msg = run_job(tools, job, on_progress=on_p, control=ctl)
                if ok:
                    done += 1
                    outs.append(msg)
                else:
                    fails.append(f"{Path(job.input_path).name}：{msg}")
                    if stopped() or ctl.stopped():
                        break
            return done, total, fails, outs

        t = Task(work)
        self._task = t
        t.signals.progress.connect(self._on_progress)
        t.signals.done.connect(self._on_done)
        t.signals.failed.connect(self._on_failed)
        QThreadPool.globalInstance().start(t)

    def is_paused(self):
        return bool(self._paused)

    def toggle_pause(self):
        ctl = self._control
        if not ctl or not self._busy:
            return
        if ctl.paused():
            ctl.resume()
            self._paused = False
            self.progress.set_status("已继续")
        else:
            ctl.pause()
            self._paused = True
            self.progress.set_status("已暂停")
        for pane in (self.single, self.batch):
            pane.sync_pause(self._paused)

    def stop_jobs(self):
        ctl = self._control
        if not ctl:
            return
        ctl.stop()
        self._paused = False
        self.progress.set_status("正在停止…")

    def shutdown(self):
        ctl = self._control
        if ctl:
            ctl.stop()
        t = self._task
        if t is not None:
            t.stop()
            t.wait(8.0)

    def _on_progress(self, pct, txt):
        self.progress.set_progress(pct)
        self.progress.set_status(txt)

    def _on_done(self, result):
        was_stopped = bool(self._control and self._control.stopped())
        self.end_busy()
        self._control = None
        self._paused = False
        self.current_pane().set_running(False)
        self.single.set_running(False)
        self.batch.set_running(False)
        done, total, fails, outs = result
        self.progress.set_progress(100)
        self.progress.setVisible(True)

        if was_stopped:
            self.progress.set_status(f"已停止 · 完成 {done} / {total} 个", "err")
            self.single.lb_state.setText("已停止")
            self.batch.refresh()
            self.batch.lb_state.setText(f"已停止 · 完成 {done} 个")
            return

        if total == 1 and done == 1:
            self.progress.set_status(f"压制完成 · {Path(outs[0]).name}", "ok")
            self.single.lb_state.setText("压制完成")
            self.batch.refresh()
            return
        if fails:
            self.progress.set_status(
                f"完成 {done}/{total} 个，失败 {len(fails)} 个：\n"
                + "\n".join(fails[:6]), "err")
            self.single.lb_state.setText(f"失败 {len(fails)} 个")
            self.batch.refresh()
            self.batch.lb_state.setText(f"完成 {done} 个，失败 {len(fails)} 个")
            return
        self.progress.set_status(f"全部完成 · 共 {done} 个视频", "ok")
        self.batch.refresh()
        self.batch.lb_state.setText(f"全部完成 · 共 {done} 个视频")

    def _on_failed(self, msg):
        self.end_busy()
        self._control = None
        self._paused = False
        self.single.set_running(False)
        self.batch.set_running(False)
        self.progress.set_status(f"出错：{msg}", "err")
        self.progress.setVisible(True)

    def accept_exts(self):
        return VIDEO_EXTS | SUBTITLE_EXTS

    def take_paths(self, paths):
        vids = [p for p in paths if Path(p).suffix.lower() in VIDEO_EXTS]
        subs = [p for p in paths if Path(p).suffix.lower() in SUBTITLE_EXTS]

        if self.stack.currentIndex() == 0:
            if len(vids) == 1 and not subs:
                self.single.row_in.set_value(vids[0])
                return
            if not vids and subs and len(subs) == 1:
                self.single.row_sub.set_value(subs[0])
                return
            self.switch(1)
        self.batch.take_paths(paths)

    def on_show(self):
        self.refresh_tools()

    def can_leave(self):
        return True
