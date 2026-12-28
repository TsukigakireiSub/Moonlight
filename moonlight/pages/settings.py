from __future__ import annotations

import os
import sys
import urllib.request
from pathlib import Path

from PySide6.QtCore import Qt, QThreadPool
from PySide6.QtWidgets import (QCheckBox, QComboBox, QGridLayout, QHBoxLayout, QLabel,
                               QLineEdit, QPushButton)

from .. import __version__
from .. import logbook
from ..tools import (TOOL_SPECS, bundled_dir, bundled_tools, cached_health, human_size,
                     load_config, probe_health, probe_version, resolve_tools, save_config)

from ..ui.page import Page
from .. import updater
from ..ui.widgets import (Card, SectionTitle, StatusLine, Task, _repolish,
                          ask_yes, open_in_explorer)

OFFICIAL = {
    "ffmpeg": "https://github.com/GyanD/codexffmpeg/releases",
    "ffprobe": "https://github.com/GyanD/codexffmpeg/releases",
    "x264": "https://artifacts.videolan.org/x264/release-win64/",
    "x265": "http://msystem.waw.pl/x265/",
    "mkvmerge": "https://mkvtoolnix.download/downloads.html",
    "mkvextract": "https://mkvtoolnix.download/downloads.html",
    "mkvpropedit": "https://mkvtoolnix.download/downloads.html",
    "MP4Box": "https://gpac.io/downloads/gpac-nightly-builds/",
}

UPDATE_MODES = [
    ("off", "不检查更新"),
    ("start", "启动时检查一次"),
    ("daily", "每天检查一次"),
]

_DEFAULT_SUBDIR = {
    "ffmpeg": "encoder/ffmpeg",
    "ffprobe": "encoder/ffmpeg",
    "x264": "encoder",
    "x265": "encoder",
    "mkvmerge": "tools/MKVToolNix",
    "mkvextract": "tools/MKVToolNix",
    "mkvpropedit": "tools/MKVToolNix",
    "MP4Box": "tools/MP4Box",
}


class SettingsPage(Page):
    title = "设置"
    desc = "指定各工具的位置、查看版本、安排更新检查"

    def build(self):
        self.cfg = load_config()

        c = Card()
        b = c.body()
        b.addWidget(SectionTitle("外部程序"))

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(1, 1)

        self.rows = {}
        self.edits = {}
        self.upds = {}
        self.ubtns = {}
        self.manual = {}
        self._latests = {}
        self._health = {}
        self._health_gap = {}
        self._health_unknown = set()
        self._health_done = False
        self._updating = False
        self._checking = False
        self._repairing = False
        self._busy = False
        for r, (key, (label, exe)) in enumerate(TOOL_SPECS.items()):
            lb = QLabel(label)
            lb.setObjectName("FieldLabel")
            lb.setFixedWidth(78)
            grid.addWidget(lb, r, 0)

            ed = QLineEdit()
            ed.setPlaceholderText("自动搜索")
            ed.setText((self.cfg.get("tools", {}).get(key) or "").strip())
            ed.textChanged.connect(lambda t, k=key: self._on_path(k, t))
            grid.addWidget(ed, r, 1)
            self.edits[key] = ed
            self.manual[key] = bool(ed.text())

            ver = QLabel("—")
            ver.setObjectName("Hint")
            ver.setFixedWidth(172)
            ver.setTextInteractionFlags(Qt.TextSelectableByMouse)
            grid.addWidget(ver, r, 2)

            upd = QLabel("")
            upd.setObjectName("Hint")
            upd.setFixedWidth(94)
            grid.addWidget(upd, r, 3)

            btn = QPushButton("浏览")
            btn.setObjectName("Mini")
            btn.setFixedSize(46, 24)
            btn.clicked.connect(lambda _=False, k=key: self._browse(k))
            grid.addWidget(btn, r, 4)

            ubtn = QPushButton("更新")
            ubtn.setObjectName("Mini")
            ubtn.setFixedSize(46, 24)
            ubtn.setEnabled(False)
            if not updater.has_source(key):
                ubtn.setToolTip("这个工具没有自动更新源，请点「下载页」手动更新")
            ubtn.clicked.connect(lambda _=False, k=key: self.update_one(k))
            grid.addWidget(ubtn, r, 5)

            page = QPushButton("下载页")
            page.setObjectName("Mini")
            page.setFixedSize(68, 24)
            page.clicked.connect(
                lambda _=False, k=key: self._open(OFFICIAL.get(k, "")))
            grid.addWidget(page, r, 6)

            if not updater.has_source(key):
                upd.setText("无自动更新")

            self.rows[key] = ver
            self.upds[key] = upd
            self.ubtns[key] = ubtn
            self._latests[key] = ""
        grid.setColumnStretch(1, 1)
        for _c in (0, 2, 3, 4, 5, 6):
            grid.setColumnStretch(_c, 0)
        b.addLayout(grid)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        bar.addStretch(1)
        self.btn_repair = QPushButton("补全缺失")
        self.btn_repair.setObjectName("Ghost")
        self.btn_repair.setFixedSize(94, 32)
        self.btn_repair.setEnabled(False)
        self.btn_repair.setToolTip("下载缺少的外部程序，放回它们各自的目录")
        self.btn_repair.clicked.connect(self.repair_missing)
        bar.addWidget(self.btn_repair)

        self.btn_rescan = QPushButton("重新检测")
        self.btn_rescan.setObjectName("Ghost")
        self.btn_rescan.setFixedSize(94, 32)
        self.btn_rescan.clicked.connect(lambda _=False: self.rescan(force=True))
        bar.addWidget(self.btn_rescan)

        self.btn_check = QPushButton("检查更新")
        self.btn_check.setObjectName("Ghost")
        self.btn_check.setFixedSize(94, 32)
        self.btn_check.clicked.connect(self.check_updates)
        bar.addWidget(self.btn_check)
        b.addLayout(bar)
        self.add(c)

        c2 = Card()
        b = c2.body()
        b.addWidget(SectionTitle("更新"))
        row = QHBoxLayout()
        row.setSpacing(10)
        lb = QLabel("检查频率")
        lb.setObjectName("FieldLabel")
        lb.setFixedWidth(84)
        row.addWidget(lb)
        self.cmb_update = QComboBox()
        for key, text in UPDATE_MODES:
            self.cmb_update.addItem(text, key)
        idx = self.cmb_update.findData(self.cfg.get("update_mode", "start"))
        self.cmb_update.setCurrentIndex(max(0, idx))
        self.cmb_update.currentIndexChanged.connect(self._on_update_mode)
        row.addWidget(self.cmb_update, 1)
        b.addLayout(row)

        self.cb_notify = QCheckBox("发现新版本时在启动后提示")
        self.cb_notify.setChecked(bool(self.cfg.get("update_notify", True)))
        self.cb_notify.toggled.connect(self._on_notify)
        b.addWidget(self.cb_notify)

        self.add(c2)

        c3 = Card()
        b = c3.body()
        b.addWidget(SectionTitle("关于"))
        about = QLabel(f"Moonlight {__version__}")
        about.setObjectName("Hint")
        b.addWidget(about)

        row = QHBoxLayout()
        row.setSpacing(10)
        lb_log = QLabel("崩溃日志")
        lb_log.setFixedWidth(72)
        row.addWidget(lb_log)
        ed_log = QLineEdit(str(logbook.log_dir()))
        ed_log.setReadOnly(True)
        ed_log.setCursorPosition(0)
        row.addWidget(ed_log, 1)
        btn_log = QPushButton("打开目录")
        btn_log.setObjectName("Ghost")
        btn_log.setFixedSize(84, 32)
        btn_log.clicked.connect(lambda: open_in_explorer(str(logbook.log_dir())))
        row.addWidget(btn_log)
        b.addLayout(row)
        self.add(c3)

        self.add_stretch()

        self.lb_state = StatusLine()
        self.body.addWidget(self.lb_state)

        self.rescan()

    def _on_path(self, key, text):
        tools = self.cfg.setdefault("tools", {})
        if text.strip():
            tools[key] = text.strip()
            self.manual[key] = True
        else:
            tools.pop(key, None)
            self.manual[key] = False
        save_config(self.cfg)
        self._refresh_one(key, detect=True)

    def _browse(self, key):
        from PySide6.QtWidgets import QFileDialog

        label, exe = TOOL_SPECS[key]
        got, _ = QFileDialog.getOpenFileName(
            self, f"选择 {label}", "", f"{exe} (*.exe);;所有文件 (*)")
        if got:
            self.cfg.setdefault("tools", {})[key] = got
            self.manual[key] = True
            save_config(self.cfg)
            ed = self.edits.get(key)
            if ed is not None:
                ed.blockSignals(True)
                ed.setText(got)
                ed.setCursorPosition(0)
                ed.blockSignals(False)
            self._refresh_one(key, detect=True)

    def _refresh_one(self, key, tools=None, detect=False):
        if tools is None:
            tools = resolve_tools(self.cfg.get("tools"))
        exe = tools.get(key) or ""
        bnd = self._bundled(key)
        probe = bnd or exe
        unknown = False

        def query(path):
            if not path:
                return False, "", "", []
            if detect:
                return probe_health(key, path, use_cache=False)
            return cached_health(key, path)

        res = query(probe) if probe else (False, "", "", [])
        if res is None:
            unknown = True
            hit, ver, why, lack = None, "", "", []
        else:
            hit, ver, why, lack = res
        if bnd and os.path.normcase(bnd) == os.path.normcase(exe):
            pass
        elif not unknown and not hit and bnd and exe:
            res2 = query(exe)
            if res2 is None:
                unknown = True
                hit, ver, why, lack = None, "", "", []
            elif res2[0]:
                hit2, ver2, why2, _ = res2
                hit, ver, why, lack = True, ver2, "", []
        if unknown:
            self._health_unknown.add(key)
        else:
            self._health_unknown.discard(key)
        self._health[key] = (hit, why)
        self._health_gap[key] = list(lack or [])

        ed = self.edits.get(key)
        if ed is not None and not self.manual.get(key):
            ed.blockSignals(True)
            ed.setText(exe)
            ed.setCursorPosition(0)
            ed.blockSignals(False)

        if unknown:
            text = "未检测"
            tip = "点击「重新检测」确认工具状态与版本；结果会缓存，下次启动直接复用"
        elif hit:
            text = ver or "—"
            tip = f"{ver}\n{probe}" if ver else probe
        elif probe:
            text = why or "无法运行"
            tip = f"无法运行：{why}\n{probe}"
        else:
            text = "未找到"
            tip = "未找到，可在左边手动指定路径"
        self.rows[key].setText(text)
        self.rows[key].setToolTip(tip)
        self.rows[key].setProperty("warn", "true" if hit is False else "false")
        _repolish(self.rows[key])
        self._sync_update_btn(key)

    def _bundled(self, key):
        cached = getattr(self, "_bundled_cache", None)
        if cached is None:
            cached = bundled_tools()
            self._bundled_cache = cached
        return cached.get(key) or ""

    def _ver_target(self, key):
        return self._bundled(key) or (self.tools.get(key) or "")

    def _subdir_of(self, key):
        exe = self._bundled(key)
        root = bundled_dir()
        if exe and root:
            try:
                rel = Path(exe).resolve().relative_to(Path(root).resolve())
                if len(rel.parts) > 1:
                    return str(rel.parent).replace("\\", "/")
            except Exception:
                pass
        return _DEFAULT_SUBDIR.get(key, "tools")

    def rescan(self, force=False):
        self.app.reload_tools()
        self.tools = self.app.tools
        self._bundled_cache = bundled_tools()
        tools = resolve_tools(self.cfg.get("tools"))
        self._health = {}
        self._health_gap = {}
        self._health_unknown = set()
        for key in TOOL_SPECS:
            self._refresh_one(key, tools, detect=force)
        missing = [TOOL_SPECS[k][0] for k in TOOL_SPECS
                   if self._health.get(k, (False, ""))[0] is False]
        unknown = [TOOL_SPECS[k][0] for k in TOOL_SPECS
                   if self._health.get(k, (False, ""))[0] is None]
        if missing:
            self.lb_state.setText("缺少：" + "、".join(missing))
            self.lb_state.setToolTip("点「补全缺失」下载并放回它们各自的目录")
        elif unknown:
            self.lb_state.setText(f"{len(unknown)} 个工具待检测，点「重新检测」")
            self.lb_state.setToolTip("检测只在你点击后执行，结果会缓存，下次启动直接复用")
        else:
            self.lb_state.setText("全部工具就绪")
            self.lb_state.setToolTip("")
        self.lb_state.setProperty("err", "true" if missing else "false")
        self.lb_state.setProperty("ok", "false" if (missing or unknown) else "true")
        _repolish(self.lb_state)
        if getattr(self, "_busy", False) is False:
            self.btn_repair.setEnabled(bool(missing))
            self.btn_repair.setToolTip(
                "下载缺少的外部程序，放回它们各自的目录" if missing
                else "没有缺少的工具")

    def _open(self, url):
        if url:
            import webbrowser

            webbrowser.open(url)

    def _on_update_mode(self, _idx):
        self.cfg["update_mode"] = self.cmb_update.currentData()
        save_config(self.cfg)

    def _on_notify(self, on):
        self.cfg["update_notify"] = bool(on)
        save_config(self.cfg)

    def check_updates(self):
        if getattr(self, "_checking", False):
            return
        self._checking = True
        self.btn_check.setEnabled(False)
        self.lb_state.setText("正在查询最新版本…")
        self.lb_state.setProperty("err", "false")
        _repolish(self.lb_state)

        def work(report, stopped):
            found = {}
            for key in TOOL_SPECS:
                if stopped() or not updater.has_source(key):
                    continue
                report(None, f"正在查询 {TOOL_SPECS[key][0]}…")
                ver, url, note = updater.latest(key)
                found[key] = (ver, url, note)
            return found

        t = Task(work)
        t.signals.progress.connect(lambda p, s: self.progress.set_status(s))
        t.signals.done.connect(self._on_updates)
        t.signals.failed.connect(self._on_check_failed)
        QThreadPool.globalInstance().start(t)

    def _on_updates(self, found):
        self._checking = False
        self.btn_check.setEnabled(True)
        newer = 0
        for key, (ver, _url, note) in found.items():
            self._latests[key] = ver
            cur = probe_version(key, self._ver_target(key))
            lab = self.upds.get(key)
            if not ver:
                if lab is not None:
                    lab.setText("查询失败")
                    lab.setToolTip(note or "可点「下载页」手动更新")
                continue
            if cur and _same_ver(cur, ver):
                if lab is not None:
                    lab.setText("已是最新")
                    lab.setToolTip(f"当前 {cur}")
            elif cur and not updater.is_newer(ver, cur):
                if lab is not None:
                    lab.setText("本机较新")
                    lab.setToolTip(f"当前 {cur}，源上最新只有 {ver}")
            elif cur:
                newer += 1
                if lab is not None:
                    lab.setText(f"新版本 {ver}")
                    lab.setToolTip(f"当前 {cur}，可点「更新」下载替换")
            else:
                newer += 1
                if lab is not None:
                    lab.setText(f"最新 {ver}")
            self._sync_update_btn(key)
        self.cfg["last_update_check"] = _now_iso()
        self.cfg["last_update_found"] = newer
        save_config(self.cfg)
        self.lb_state.setText("检查完成：全部是最新版本" if newer == 0
                              else f"检查完成：{newer} 个工具可以更新")
        self.lb_state.setProperty("ok", "true" if newer == 0 else "false")
        self.lb_state.setProperty("err", "false")
        _repolish(self.lb_state)

    def _on_check_failed(self, msg):
        self._checking = False
        self.btn_check.setEnabled(True)
        self.lb_state.setText(f"检查更新失败：{msg}")
        self.lb_state.setProperty("err", "true")
        _repolish(self.lb_state)

    def _sync_update_btn(self, key):
        btn = self.ubtns.get(key)
        if btn is None:
            return
        if not updater.has_source(key):
            btn.setEnabled(False)
            return
        latest = self._latests.get(key) or ""
        if not latest:
            btn.setEnabled(False)
            return
        cur = probe_version(key, self._ver_target(key))
        btn.setEnabled(bool(latest) and updater.is_newer(latest, cur)
                       and not _same_ver(cur, latest)
                       and not self._updating and not self._repairing)

    def update_one(self, key):
        if getattr(self, "_updating", False):
            return
        if not updater.has_source(key):
            return
        target = self._ver_target(key)
        if not target:
            self.lb_state.setText(f"还没找到 {TOOL_SPECS[key][0]}，先指定路径再更新")
            self.lb_state.setProperty("err", "true")
            _repolish(self.lb_state)
            return
        root = bundled_dir()
        folder = str(Path(root) / self._subdir_of(key)) if root else \
            str(Path(target).parent)
        label = TOOL_SPECS[key][0]
        if not ask_yes(self, "更新外部程序",
                       f"将下载最新版本并替换：\n{folder}\n\n继续吗？"):
            return

        self._updating = True
        for b in self.ubtns.values():
            b.setEnabled(False)
        self.lb_state.setText(f"正在更新 {label}…")
        self.progress.start(f"正在更新 {label}…")

        def work(report, stopped):
            def phase(text):
                report(None, text)

            def on_prog(got, total):
                if total:
                    pct = int(got * 100 / total)
                    report(pct, f"正在下载 {human_size(got)} / {human_size(total)}")

            return updater.update(key, folder, phase, on_prog, stopped)

        t = Task(work)
        t.signals.progress.connect(
            lambda p, s: (self.progress.set_progress(p),
                          self.progress.set_status(s)))
        t.signals.done.connect(lambda r, k=key: self._on_update_done(k, r))
        t.signals.failed.connect(self._on_update_failed)
        QThreadPool.globalInstance().start(t)

    def _on_update_done(self, key, result):
        self._updating = False
        ok, msg = result
        label = TOOL_SPECS[key][0]
        self.progress.finish()
        if ok:
            self.lb_state.setText(f"{label} {_short(msg)}")
            self.lb_state.setProperty("ok", "true")
            self.lb_state.setProperty("err", "false")
            self.app.reload_tools()
            self.tools = self.app.tools
            self._latests[key] = ""
            lab = self.upds.get(key)
            if lab is not None:
                lab.setText("已是最新")
                lab.setToolTip("")
        else:
            self.lb_state.setText(f"{label} 更新失败：{msg}")
            self.lb_state.setProperty("err", "true")
        _repolish(self.lb_state)
        for k in TOOL_SPECS:
            self._refresh_one(k, detect=True)


    def _on_update_failed(self, msg):
        self._updating = False
        self.progress.finish()
        self.lb_state.setText(f"更新失败：{msg}")
        self.lb_state.setProperty("err", "true")
        _repolish(self.lb_state)
        for k in TOOL_SPECS:
            self._sync_update_btn(k)

    def on_show(self):
        self.refresh_tools()

    def _missing(self):
        return [k for k in TOOL_SPECS
                if self._health.get(k, (False, ""))[0] is False]

    def _gap_lines(self, keys):
        lines = []
        for k in keys:
            gap = self._health_gap.get(k) or []
            for name in (gap or [TOOL_SPECS[k][1]]):
                if name and name not in lines:
                    lines.append(name)
        if len(lines) > 12:
            rest = len(lines) - 12
            lines = lines[:12] + [f"……等 {rest} 个文件"]
        return lines

    def _target_dir(self, key):
        root = bundled_dir()
        if not root:
            root = str(Path(__file__).resolve().parents[2])
            if getattr(sys, "frozen", False):
                root = str(Path(sys.executable).parent)
        return str(Path(root) / self._subdir_of(key))

    def repair_missing(self):
        if getattr(self, "_repairing", False):
            return
        missing = self._missing()
        if not missing:
            self.lb_state.setText("没有缺少的工具")
            self.lb_state.setProperty("ok", "true")
            self.lb_state.setProperty("err", "false")
            _repolish(self.lb_state)
            return

        groups = []
        for key in missing:
            g = updater.pack(key)
            if g and g not in groups:
                groups.append(g)
        unsourced = [TOOL_SPECS[k][0] for k in missing
                     if not updater.has_source(k)]
        if not groups:
            self.lb_state.setText(
                "缺少 " + "、".join(unsourced) + "，这些没有下载源，"
                "请点「浏览」指定本机已有的程序")
            self.lb_state.setProperty("err", "true")
            _repolish(self.lb_state)
            return

        names = "、".join(TOOL_SPECS[updater.pack_members(g)[0]][0]
                         for g in groups)
        gap = self._gap_lines(missing)
        head = "\n".join(gap) if gap else "（程序文件）"
        if not ask_yes(self, "补全外部程序",
                       f"缺少以下文件：\n{head}\n\n"
                       f"是否下载 {names} 的发布包？"):
            return

        self._repairing = True
        self._set_busy(True)
        self.lb_state.setText(f"正在补全 {names}…")
        self.lb_state.setProperty("err", "false")
        _repolish(self.lb_state)
        self.progress.start(f"正在补全 {names}…")

        def work(report, stopped):
            done, failed = [], []
            for i, g in enumerate(groups):
                if stopped():
                    failed.append("已取消")
                    break
                label = TOOL_SPECS[updater.pack_members(g)[0]][0]
                folder = self._target_dir(updater.pack_members(g)[0])

                def phase(text, i=i, n=len(groups)):
                    report(None, f"（{i + 1}/{n}）{text}")

                def on_prog(got, total, i=i, n=len(groups)):
                    if not total:
                        return
                    pct = int(got * 100 / total)
                    overall = int((i + got / total) * 100 / n)
                    report(overall, f"正在下载 {human_size(got)} / "
                                    f"{human_size(total)}")

                ok, msg = updater.update(g, folder, phase, on_prog, stopped)
                if ok:
                    done.append(f"{label}：{_short(msg)}")
                else:
                    failed.append(f"{label}：{msg}")
            return done, failed

        t = Task(work)
        t.signals.progress.connect(
            lambda p, s: (self.progress.set_progress(p),
                          self.progress.set_status(s)))
        t.signals.done.connect(self._on_repair_done)
        t.signals.failed.connect(self._on_repair_failed)
        QThreadPool.globalInstance().start(t)

    def _set_busy(self, on):
        self._busy = bool(on)
        if on:
            for b in self.ubtns.values():
                b.setEnabled(False)
        else:
            for k in self.ubtns:
                self._sync_update_btn(k)
        self.btn_repair.setEnabled(not on and bool(self._missing()))
        self.btn_check.setEnabled(not on)
        self.btn_rescan.setEnabled(not on)

    def _on_repair_done(self, result):
        self._repairing = False
        done, failed = result
        self.progress.finish()
        self.rescan(force=True)
        self._set_busy(False)
        if failed:
            self.lb_state.setText("补全未完成：" + "；".join(failed))
            self.lb_state.setProperty("err", "true")
            self.lb_state.setProperty("ok", "false")
        else:
            self.lb_state.setText(
                "补全完成：" + ("；".join(done) if done else "无变化"))
            self.lb_state.setProperty("ok", "true")
            self.lb_state.setProperty("err", "false")
        _repolish(self.lb_state)

    def _on_repair_failed(self, msg):
        self._repairing = False
        self.progress.finish()
        self._set_busy(False)
        self.lb_state.setText(f"补全失败：{msg}")
        self.lb_state.setProperty("err", "true")
        self.lb_state.setProperty("ok", "false")
        _repolish(self.lb_state)


def _short(msg):
    if not msg or "（" not in msg:
        return msg
    head, _, tail = msg.partition("（")
    body = tail.rstrip("）")
    n = len([x for x in body.split("、") if x.strip()])
    return f"{head}（{n} 个文件）"


def _fetch_latest(url, pattern):
    import re

    req = urllib.request.Request(url, headers={"User-Agent": "Moonlight"})
    with urllib.request.urlopen(req, timeout=12) as resp:
        text = resp.read().decode("utf-8", "replace")
    m = re.search(pattern, text)
    return m.group(1).strip() if m else ""


def _strip_n(s):
    t = (s or "").strip().lower()
    if len(t) > 1 and t[0] == "n" and t[1].isdigit():
        return t[1:]
    return t


def _same_ver(cur, latest):
    a = _strip_n(cur)
    b = _strip_n(latest)
    if not a or not b:
        return False
    if a == b:
        return True
    return a.startswith(b + "-") or a.startswith(b + ".") or a.startswith(b + " ")


def _now_iso():
    import datetime

    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
