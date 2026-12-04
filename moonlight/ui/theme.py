from __future__ import annotations

_LIGHT = {
    "C_BG": "#F4F6FA",
    "C_CARD": "#FFFFFF",
    "C_INPUT": "#FFFFFF",
    "C_LINE": "#E6EAF2",
    "C_LINE2": "#EFF2F7",
    "C_HOVER": "#C9D4E6",
    "C_TEXT": "#1A1F2B",
    "C_TEXT2": "#5A6478",
    "C_TEXT3": "#9AA3B2",
    "C_ACCENT": "#2F6BFF",
    "C_ACCENT_D": "#1F56E0",
    "C_ACCENT_L": "#EAF1FF",
    "C_ON_ACCENT": "#FFFFFF",
    "C_OK": "#12B76A",
    "C_ERR": "#F04438",
    "C_WARN": "#F79009",
    "C_SIDE": "#F8FAFD",
    "C_SIDE_SEL": "#EAF1FF",
    "C_OFF": "#C7D6F5",
    "C_TRACK": "#D7DEEA",
    "C_TIP": "#FFFFFF",
    "C_TIP_TX": "#1A1F2B",
    "C_ACCENT_P": "#1849C4",
    "C_OK_D": "#0EA25D",
    "C_ERR_L": "#FEF3F2",
    "C_SEL_B": "#B9D0FA",
    "C_DIS_BG": "#F7F9FC",
    "C_DIS_TX": "#CFD6E2",
    "C_ROW_H": "#F4F7FD",
    "C_HEAD": "#F8FAFD",
    "C_BAR": "#D3DBE8",
    "C_BAR_H": "#BCC7D8",
    "C_PROG": "#E9EEF7",
    "C_CHK_OFF": "#F1F4F9",
    "C_CHK_LINE": "#DCE3EE",
    "C_SELECT_BG": "#E8EEF9",
    "C_SELECT_TX": "#1A1F2B",
}

_DARK = {
    "C_BG": "#2C2C2E",
    "C_CARD": "#353638",
    "C_INPUT": "#3A3B3E",
    "C_LINE": "#43454A",
    "C_LINE2": "#333437",
    "C_HOVER": "#5A5C61",
    "C_TEXT": "#F4F5F6",
    "C_TEXT2": "#ADB2B8",
    "C_TEXT3": "#7C7F85",
    "C_ACCENT": "#F9FAFB",
    "C_ACCENT_D": "#E4E5E7",
    "C_ACCENT_L": "#43454A",
    "C_ON_ACCENT": "#0F1115",
    "C_OK": "#3DD68C",
    "C_ERR": "#FF6B5E",
    "C_WARN": "#FFA62B",
    "C_SIDE": "#2C2C2E",
    "C_SIDE_SEL": "#43454A",
    "C_OFF": "#4E4E50",
    "C_TRACK": "#4E4E50",
    "C_TIP": "#3A3B3E",
    "C_TIP_TX": "#F4F5F6",
    "C_ACCENT_P": "#D6D8DB",
    "C_OK_D": "#2FB877",
    "C_ERR_L": "#3A2320",
    "C_SEL_B": "#5A5C61",
    "C_DIS_BG": "#303134",
    "C_DIS_TX": "#5F6266",
    "C_ROW_H": "#333437",
    "C_HEAD": "#2C2C2E",
    "C_BAR": "#4E4E50",
    "C_BAR_H": "#616163",
    "C_PROG": "#3A3B3E",
    "C_CHK_OFF": "#3A3B3E",
    "C_CHK_LINE": "#4E4E50",
    "C_SELECT_BG": "#5A5C61",
    "C_SELECT_TX": "#FFFFFF",
}

DARK = False

C_BG = _LIGHT["C_BG"]
C_CARD = _LIGHT["C_CARD"]
C_INPUT = _LIGHT["C_INPUT"]
C_LINE = _LIGHT["C_LINE"]
C_LINE2 = _LIGHT["C_LINE2"]
C_HOVER = _LIGHT["C_HOVER"]
C_TEXT = _LIGHT["C_TEXT"]
C_TEXT2 = _LIGHT["C_TEXT2"]
C_TEXT3 = _LIGHT["C_TEXT3"]
C_ACCENT = _LIGHT["C_ACCENT"]
C_ACCENT_D = _LIGHT["C_ACCENT_D"]
C_ACCENT_L = _LIGHT["C_ACCENT_L"]
C_ON_ACCENT = _LIGHT["C_ON_ACCENT"]
C_OK = _LIGHT["C_OK"]
C_ERR = _LIGHT["C_ERR"]
C_WARN = _LIGHT["C_WARN"]
C_SIDE = _LIGHT["C_SIDE"]
C_SIDE_SEL = _LIGHT["C_SIDE_SEL"]
C_OFF = _LIGHT["C_OFF"]
C_TRACK = _LIGHT["C_TRACK"]
C_TIP = _LIGHT["C_TIP"]
C_TIP_TX = _LIGHT["C_TIP_TX"]
C_ACCENT_P = _LIGHT["C_ACCENT_P"]
C_OK_D = _LIGHT["C_OK_D"]
C_ERR_L = _LIGHT["C_ERR_L"]
C_SEL_B = _LIGHT["C_SEL_B"]
C_DIS_BG = _LIGHT["C_DIS_BG"]
C_DIS_TX = _LIGHT["C_DIS_TX"]
C_ROW_H = _LIGHT["C_ROW_H"]
C_HEAD = _LIGHT["C_HEAD"]
C_BAR = _LIGHT["C_BAR"]
C_BAR_H = _LIGHT["C_BAR_H"]
C_PROG = _LIGHT["C_PROG"]
C_CHK_OFF = _LIGHT["C_CHK_OFF"]
C_CHK_LINE = _LIGHT["C_CHK_LINE"]
C_SELECT_BG = _LIGHT["C_SELECT_BG"]
C_SELECT_TX = _LIGHT["C_SELECT_TX"]

UI_FAMILY = "Microsoft YaHei UI"

SIDEBAR_W = 200
NAV_W = 188
RADIUS = 10

_ARROW = {"path": ""}
_SPIN = {"up": "", "down": ""}
_CHECK = {"path": ""}

_ICON_CSS = 16


def _dpr():
    try:
        from PySide6.QtWidgets import QApplication

        scr = QApplication.primaryScreen()
        if scr is not None:
            return float(scr.devicePixelRatio()) or 1.0
    except Exception:
        pass
    return 1.0


def _icon_canvas(css_px, design):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage

    phys = max(4, round(css_px * _dpr()))
    img = QImage(phys, phys, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    return img, phys / float(design)


def arrow_path():
    if _ARROW["path"] and _ARROW.get("dark") == DARK:
        return _ARROW["path"]

    import tempfile
    from pathlib import Path

    import tempfile
    from pathlib import Path

    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QImage, QPainter, QPen

    cands = []
    try:
        cands.append(Path(__file__).resolve().parents[2] / "assets")
    except Exception:
        pass
    try:
        cands.append(Path(tempfile.gettempdir()) / "moonlight_cache")
    except Exception:
        pass
    cands.append(Path.cwd())

    img, s = _icon_canvas(_ICON_CSS, 18)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    pen = QPen(QColor(C_TEXT2), 1.7 * s)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.drawPolyline([QPointF(x * s, y * s) for x, y in
                    ((4.5, 7.0), (9.0, 11.5), (13.5, 7.0))])
    p.end()

    for d in cands:
        try:
            d.mkdir(parents=True, exist_ok=True)
            f = d / ("_arrow_dark.png" if DARK else "_arrow_down.png")
            if img.save(str(f), "PNG"):
                _ARROW["path"] = str(f).replace("\\", "/")
                _ARROW["dark"] = DARK
                return _ARROW["path"]
        except Exception:
            continue
    return ""


def spin_arrows():
    if _SPIN["up"] and _SPIN.get("dark") == DARK:
        return _SPIN["up"], _SPIN["down"]

    import tempfile
    from pathlib import Path

    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QImage, QPainter, QPen

    cands = []
    try:
        cands.append(Path(__file__).resolve().parents[2] / "assets")
    except Exception:
        pass
    try:
        cands.append(Path(tempfile.gettempdir()) / "moonlight_cache")
    except Exception:
        pass
    cands.append(Path.cwd())

    def make(up):
        img, s = _icon_canvas(_ICON_CSS, 14)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        pen = QPen(QColor(C_TEXT3), 1.6 * s)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        pts = (((3.6, 8.6), (7.0, 5.2), (10.4, 8.6)) if up
               else ((3.6, 5.4), (7.0, 8.8), (10.4, 5.4)))
        p.drawPolyline([QPointF(x * s, y * s) for x, y in pts])
        p.end()
        return img

    for d in cands:
        try:
            d.mkdir(parents=True, exist_ok=True)
            fu = d / ("_spin_up_dark.png" if DARK else "_spin_up.png")
            fd = d / ("_spin_down_dark.png" if DARK else "_spin_down.png")
            if make(True).save(str(fu), "PNG") and make(False).save(str(fd), "PNG"):
                _SPIN["up"] = str(fu).replace("\\", "/")
                _SPIN["down"] = str(fd).replace("\\", "/")
                _SPIN["dark"] = DARK
                return _SPIN["up"], _SPIN["down"]
        except Exception:
            continue
    return "", ""


def check_icon():
    if _CHECK["path"] and _CHECK.get("dark") == DARK:
        return _CHECK["path"]

    import tempfile
    from pathlib import Path

    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QImage, QPainter, QPen

    cands = []
    try:
        cands.append(Path(__file__).resolve().parents[2] / "assets")
    except Exception:
        pass
    try:
        cands.append(Path(tempfile.gettempdir()) / "moonlight_cache")
    except Exception:
        pass
    cands.append(Path.cwd())

    img, _S = _icon_canvas(_ICON_CSS, 32)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    pen = QPen(QColor(C_ON_ACCENT), 3.8 * _S)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.drawPolyline([QPointF(x * _S, y * _S) for x, y in
                    ((8.4, 16.4), (13.6, 21.6), (23.6, 10.8))])
    p.end()

    for d in cands:
        try:
            d.mkdir(parents=True, exist_ok=True)
            f = d / ("_check_dark.png" if DARK else "_check_v2.png")
            if img.save(str(f), "PNG"):
                _CHECK["path"] = str(f).replace("\\", "/")
                _CHECK["dark"] = DARK
                return _CHECK["path"]
        except Exception:
            continue
    return ""


def set_dark(on):
    global DARK
    DARK = bool(on)
    src = _DARK if DARK else _LIGHT
    g = globals()
    for k, v in src.items():
        g[k] = v
    return DARK


def current():
    return _DARK if DARK else _LIGHT


def apply_font(app, family=UI_FAMILY):
    from PySide6.QtGui import QFont

    f = QFont(family)
    f.setPixelSize(13)
    f.setStyleStrategy(QFont.PreferDefault)
    f.setHintingPreference(QFont.PreferDefaultHinting)
    app.setFont(f)
    return f


def stylesheet():
    arrow = arrow_path().replace("\\", "/")
    arrow_css = f'image: url("{arrow}");' if arrow else ""
    check = check_icon().replace("\\", "/")
    check_css = f'image: url("{check}");' if check else ""
    sp_up, sp_down = spin_arrows()
    up_css = f'image: url("{sp_up}");' if sp_up else "image: none;"
    down_css = f'image: url("{sp_down}");' if sp_down else "image: none;"
    return f"""
* {{
    font-family: "{UI_FAMILY}", "Microsoft YaHei", sans-serif;
}}

QWidget {{
    color: {C_TEXT};
    font-size: 13px;
}}

QWidget#Root {{
    background: {C_BG};
}}

QDialog {{
    background: {C_BG};
    color: {C_TEXT};
}}
QDialog QLabel {{
    background: transparent;
    color: {C_TEXT};
}}
QFrame#DlgTitle {{
    background: transparent;
    border: none;
}}
QLabel#DlgTitleText {{
    font-size: 13px;
    font-weight: 600;
    color: {C_TEXT};
}}
QPushButton#DlgClose {{
    border: none;
    background: transparent;
    border-radius: 0;
    padding: 0;
}}

QWidget#Outer, QWidget#Right {{
    background: transparent;
}}

QFrame#TitleBar {{
    background: {C_BG};
    border: none;
}}

QLabel#TitleText {{
    font-size: 12px;
    color: {C_TEXT3};
}}


QFrame#Sidebar {{
    background: transparent;
    border: none;
}}

QLabel#Brand {{
    font-size: 20px;
    font-weight: 700;
    color: {C_TEXT};
    letter-spacing: 0.2px;
}}

QLabel#BrandSub {{
    font-size: 12px;
    color: {C_TEXT3};
}}

QLabel#SwitchLabel {{
    font-size: 12px;
    color: {C_TEXT2};
}}

QPushButton#Nav {{
    text-align: left;
    padding: 0 12px;
    border: none;
    border-radius: 8px;
    background: transparent;
    color: {C_TEXT2};
    font-size: 13px;
    min-height: 38px;
    max-height: 38px;
}}
QPushButton#Nav:hover {{
    background: {C_LINE};
    color: {C_TEXT};
}}
QPushButton#Nav:checked {{
    background: {C_SIDE_SEL};
    color: {C_ACCENT};
    font-weight: 600;
}}

QLabel#NavGroup {{
    font-size: 11px;
    color: {C_TEXT3};
    font-weight: 600;
    padding-left: 12px;
}}

QScrollArea#PageScroll {{
    background: transparent;
    border: none;
}}
QScrollArea#PageScroll > QWidget > QWidget {{
    background: transparent;
}}

QFrame#Card {{
    background: {C_CARD};
    border: 1px solid {C_LINE};
    border-radius: 10px;
}}

QLabel#PageTitle {{
    font-size: 20px;
    font-weight: 600;
    color: {C_TEXT};
}}

QLabel#PageDesc {{
    font-size: 12px;
    color: {C_TEXT2};
}}

QLabel#Section {{
    font-size: 13px;
    font-weight: 600;
    color: {C_TEXT};
}}

QLabel#FieldLabel {{
    font-size: 12px;
    color: {C_TEXT2};
}}

QLabel#Hint {{
    font-size: 12px;
    color: {C_TEXT3};
}}

QLabel#Hint[warn="true"] {{
    color: {C_ERR};
}}

QLabel#Status {{
    font-size: 12px;
    color: {C_TEXT2};
}}
QLabel#Status[ok="true"] {{
    color: {C_OK};
}}
QLabel#Status[err="true"] {{
    color: {C_ERR};
}}

QLabel#Mono {{
    font-family: "Consolas", "Courier New", monospace;
    font-size: 12px;
    color: {C_TEXT2};
}}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background: {C_INPUT};
    border: 1px solid {C_LINE};
    border-radius: 7px;
    padding: 6px 10px;
    min-height: 22px;
    color: {C_TEXT};
    selection-background-color: {C_SELECT_BG};
    selection-color: {C_SELECT_TX};
}}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{
    border-color: {C_ACCENT};
}}
QLineEdit:read-only {{
    background: {C_HEAD};
    color: {C_TEXT2};
}}
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled {{
    background: {C_BG};
    color: {C_TEXT3};
}}

QPlainTextEdit, QTextEdit {{
    background: {C_INPUT};
    border: 1px solid {C_LINE};
    border-radius: 7px;
    padding: 5px 8px;
    color: {C_TEXT};
    selection-background-color: {C_SELECT_BG};
    selection-color: {C_SELECT_TX};
}}
QPlainTextEdit:focus, QTextEdit:focus {{
    border-color: {C_ACCENT};
}}
QPlainTextEdit:disabled, QTextEdit:disabled {{
    background: {C_BG};
    color: {C_TEXT3};
}}

QLineEdit#CellEdit {{
    border: 1px solid transparent;
    border-radius: 5px;
    background: transparent;
    padding: 1px 4px;
    min-height: 18px;
}}
QLineEdit#CellEdit:hover {{
    border-color: {C_HOVER};
    background: {C_INPUT};
}}
QLineEdit#CellEdit:focus {{
    border-color: {C_ACCENT};
    background: {C_INPUT};
}}

QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: center right;
    border: none;
    background: transparent;
    width: 24px;
    margin-right: 2px;
}}
QComboBox::down-arrow {{
    width: 16px;
    height: 16px;
    {arrow_css}
}}
QComboBox::down-arrow:on {{
    {arrow_css}
}}
QComboBox QAbstractItemView {{
    background: {C_INPUT};
    border: 1px solid {C_LINE};
    border-radius: 7px;
    selection-background-color: {C_SELECT_BG};
    selection-color: {C_SELECT_TX};
    outline: none;
    padding: 4px;
}}
QComboBox QAbstractItemView::item {{
    min-height: 26px;
    padding: 2px 6px;
    border-radius: 5px;
}}

QSpinBox::up-button, QDoubleSpinBox::up-button {{
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 18px;
    border: none;
    background: transparent;
    margin: 3px 3px 0 0;
}}
QSpinBox::down-button, QDoubleSpinBox::down-button {{
    subcontrol-origin: border;
    subcontrol-position: bottom right;
    width: 18px;
    border: none;
    background: transparent;
    margin: 0 3px 3px 0;
}}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{
    width: 16px;
    height: 16px;
    {up_css}
}}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{
    width: 16px;
    height: 16px;
    {down_css}
}}
QSpinBox::up-arrow:hover, QDoubleSpinBox::up-arrow:hover {{
    border-bottom-color: {C_ACCENT};
}}
QSpinBox::down-arrow:hover, QDoubleSpinBox::down-arrow:hover {{
    border-top-color: {C_ACCENT};
}}

QPushButton {{
    border-radius: 8px;
    padding: 0 14px;
    min-height: 30px;
    border: 1px solid {C_LINE};
    background: {C_INPUT};
    color: {C_TEXT};
    font-size: 13px;
}}
QPushButton:hover {{
    background: {C_LINE2};
    border-color: {C_HOVER};
}}
QPushButton:pressed {{
    background: {C_LINE};
}}
QPushButton:disabled {{
    background: {C_BG};
    color: {C_TEXT3};
    border-color: {C_LINE2};
}}

QPushButton#Primary {{
    background: {C_ACCENT};
    border: 1px solid {C_ACCENT};
    color: {C_ON_ACCENT};
    font-weight: 600;
    min-height: 38px;
}}
QPushButton#Primary:hover {{
    background: {C_ACCENT_D};
    border-color: {C_ACCENT_D};
}}
QPushButton#Primary:pressed {{
    background: {C_ACCENT_P};
}}
QPushButton#Primary:disabled {{
    background: {C_OFF};
    border-color: {C_OFF};
    color: {C_ON_ACCENT};
}}
QPushButton#Primary[ok="true"] {{
    background: {C_OK};
    border-color: {C_OK};
}}
QPushButton#Primary[ok="true"]:hover {{
    background: {C_OK_D};
}}

QPushButton#Ghost {{
    background: {C_INPUT};
    border: 1px solid {C_LINE};
    color: {C_TEXT2};
}}
QPushButton#Ghost:hover {{
    border-color: {C_HOVER};
    color: {C_TEXT};
}}

QPushButton#Danger {{
    background: {C_INPUT};
    border: 1px solid {C_ERR};
    color: {C_ERR};
}}
QPushButton#Danger:hover {{
    background: {C_ERR_L};
}}

QPushButton#Seg {{
    background: {C_INPUT};
    border: 1px solid {C_LINE};
    color: {C_TEXT2};
    min-height: 30px;
    max-height: 30px;
    padding: 0 14px;
    border-radius: 7px;
    font-size: 12px;
}}
QPushButton#Seg:hover {{
    border-color: {C_HOVER};
}}
QPushButton#Seg:checked {{
    background: {C_ACCENT_L};
    border-color: {C_SEL_B};
    color: {C_ACCENT};
    font-weight: 600;
}}

QPushButton#Mini {{
    min-height: 22px;
    max-height: 22px;
    padding: 0 10px;
    font-size: 12px;
    border-radius: 6px;
}}

QPushButton#Browse {{
    background: {C_INPUT};
    border: 1px solid {C_LINE};
    color: {C_TEXT2};
    min-height: 22px;
    max-height: 22px;
    padding: 0 10px;
    font-size: 12px;
    border-radius: 6px;
}}
QPushButton#Browse:hover {{
    border-color: {C_HOVER};
    color: {C_TEXT};
}}
QPushButton#Browse:disabled {{
    background: {C_DIS_BG};
    color: {C_TEXT3};
    border-color: {C_LINE2};
}}
QPushButton#Tiny {{
    background: transparent;
    border: none;
    color: {C_TEXT3};
    min-height: 24px;
    max-height: 24px;
    min-width: 24px;
    max-width: 24px;
    padding: 0;
    font-size: 13px;
    border-radius: 5px;
}}
QPushButton#Tiny:hover {{
    background: {C_ERR_L};
    color: {C_ERR};
}}
QPushButton#Tiny:disabled {{
    color: {C_DIS_TX};
    background: transparent;
}}

QPushButton#WinBtn, QPushButton#CloseBtn {{
    border: none;
    background: transparent;
    border-radius: 0;
    min-height: 40px;
    max-height: 40px;
    min-width: 46px;
    max-width: 46px;
    padding: 0;
}}

QListWidget, QTreeWidget, QTableWidget {{
    background: {C_INPUT};
    border: 1px solid {C_LINE};
    border-radius: 8px;
    outline: none;
    font-size: 12px;
}}
QListWidget::item {{
    padding: 3px 8px;
    border-radius: 5px;
}}
QListWidget::item:hover {{
    background: {C_ROW_H};
}}
QListWidget::item:selected {{
    background: {C_ACCENT_L};
    color: {C_ACCENT};
}}
QListWidget::indicator {{
    width: 16px;
    height: 16px;
    border: 1px solid {C_HOVER};
    border-radius: 4px;
    background: {C_INPUT};
    margin-right: 6px;
}}
QListWidget::indicator:hover {{
    border-color: {C_ACCENT};
}}
QListWidget::indicator:checked {{
    background: {C_ACCENT};
    border-color: {C_ACCENT};
    {check_css}
}}
QListWidget::indicator:checked:hover {{
    background: {C_ACCENT_D};
    border-color: {C_ACCENT_D};
}}

QHeaderView::section {{
    background: {C_HEAD};
    border: none;
    border-bottom: 1px solid {C_LINE};
    padding: 6px 8px;
    font-size: 12px;
    color: {C_TEXT2};
    font-weight: 600;
}}
QTableWidget {{
    gridline-color: {C_LINE2};
}}
QTableWidget::item {{
    padding: 4px 6px;
}}

QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {C_BAR};
    border-radius: 4px;
    min-height: 30px;
}}
QScrollBar::handle:vertical:hover {{
    background: {C_BAR_H};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
}}

QScrollBar:horizontal {{
    background: transparent;
    height: 8px;
    margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background: {C_BAR};
    border-radius: 4px;
    min-width: 30px;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0;
}}

QProgressBar {{
    background: {C_LINE2};
    border: 1px solid {C_LINE};
    border-radius: 6px;
    height: 16px;
    text-align: center;
    color: {C_TEXT2};
    font-size: 11px;
}}
QProgressBar::chunk {{
    background: {C_ACCENT};
    border-radius: 5px;
}}
QProgressBar#Bar {{
    background: {C_PROG};
    border: none;
    border-radius: 5px;
    height: 12px;
    text-align: center;
    color: {C_TEXT2};
    font-size: 11px;
}}
QProgressBar#Bar::chunk {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                                stop:0 {C_ACCENT}, stop:1 {C_ACCENT});
    border-radius: 5px;
}}
QProgressBar#Bar[busy="true"]::chunk {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                                stop:0 {C_ACCENT_D}, stop:1 {C_ACCENT});
}}

QCheckBox {{
    font-size: 12px;
    spacing: 7px;
    color: {C_TEXT};
}}
QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border: 1px solid {C_HOVER};
    border-radius: 4px;
    background: {C_INPUT};
}}
QCheckBox::indicator:hover {{
    border-color: {C_ACCENT};
}}
QCheckBox::indicator:checked {{
    background: {C_ACCENT};
    border-color: {C_ACCENT};
    {check_css}
}}
QCheckBox::indicator:checked:hover {{
    background: {C_ACCENT_D};
    border-color: {C_ACCENT_D};
}}
QCheckBox::indicator:disabled {{
    background: {C_CHK_OFF};
    border-color: {C_CHK_LINE};
}}

QCheckBox#CellCheck {{
    background: transparent;
}}
QCheckBox#CellCheck::indicator {{
    width: 16px;
    height: 16px;
    border: 1px solid {C_HOVER};
    border-radius: 4px;
    background: rgba(255, 255, 255, 0.72);
}}
QCheckBox#CellCheck::indicator:hover {{
    border-color: {C_ACCENT};
    background: {C_INPUT};
}}
QCheckBox#CellCheck::indicator:checked {{
    background: {C_ACCENT};
    border-color: {C_ACCENT};
    {check_css}
}}
QCheckBox#CellCheck::indicator:checked:hover {{
    background: {C_ACCENT_D};
    border-color: {C_ACCENT_D};
}}

QGroupBox {{
    border: 1px solid {C_LINE};
    border-radius: 10px;
    margin-top: 10px;
    padding-top: 10px;
    font-size: 13px;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 14px;
    padding: 0 6px;
    color: {C_TEXT2};
}}

QTabWidget::pane {{
    border: 1px solid {C_LINE};
    border-radius: 10px;
    background: {C_INPUT};
    top: -1px;
}}
QTabBar::tab {{
    background: transparent;
    border: none;
    padding: 8px 16px;
    color: {C_TEXT2};
    font-size: 13px;
}}
QTabBar::tab:selected {{
    color: {C_ACCENT};
    font-weight: 600;
}}

QToolTip {{
    background: {C_TIP};
    color: {C_TIP_TX};
    border: 1px solid {C_LINE};
    border-radius: 6px;
    padding: 5px 9px;
    font-size: 12px;
}}

QSplitter::handle {{
    background: {C_LINE};
    width: 1px;
}}
"""
