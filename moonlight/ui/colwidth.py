from __future__ import annotations

from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QHeaderView, QTableWidget

from ..tools import load_config, save_config

CFG_KEY = "colwidths"

MIN_W = 30
MAX_W = 4000


def _cfg():
    return load_config()


def load_widths(name):
    try:
        data = _cfg().get(CFG_KEY) or {}
        got = data.get(name)
        if isinstance(got, list) and got and all(
                isinstance(v, int) and v >= 0 for v in got):
            return got
    except Exception:
        pass
    return None


def save_widths(name, widths):
    try:
        cfg = _cfg()
        data = cfg.get(CFG_KEY)
        if not isinstance(data, dict):
            data = {}
        data[name] = [max(MIN_W, min(MAX_W, int(w))) for w in widths]
        cfg[CFG_KEY] = data
        save_config(cfg)
    except Exception:
        pass


class _WidthKeeper(QObject):

    def __init__(self, table, name, hh):
        super().__init__(table)
        self.table = table
        self.name = name
        self.hh = hh

        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(600)
        self.timer.timeout.connect(self._flush)

        self.hh.sectionResized.connect(self._on_resized)

    def _on_resized(self, logical, _old, _new):
        if logical == self.table.columnCount() - 1:
            return
        self.timer.start()

    def _flush(self):
        n = self.table.columnCount() - 1
        save_widths(self.name, [self.table.columnWidth(i) for i in range(n)])


def setup_table(table: QTableWidget, name: str, default, grow_col=None):
    hh = table.horizontalHeader()
    n = table.columnCount()

    hh.setStretchLastSection(False)
    hh.setSectionResizeMode(QHeaderView.Interactive)
    hh.setMinimumSectionSize(MIN_W)

    last = n - 1
    saved = load_widths(name)
    base = dict(default)
    for col in range(n):
        if col == last:
            continue
        w = saved[col] if saved and len(saved) > col else base.get(col, 80)
        table.setColumnWidth(col, max(MIN_W, min(MAX_W, int(w))))

    hh.setSectionResizeMode(last, QHeaderView.Stretch)

    keeper = _WidthKeeper(table, name, hh)
    table._width_keeper = keeper
    return keeper
