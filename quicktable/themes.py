"""Theme palettes, stylesheet generation, and SVG/PNG icon helpers."""

import os
import re
from functools import lru_cache

from qgis.PyQt.QtCore import Qt, QByteArray
from qgis.PyQt.QtGui import QPalette, QColor, QIcon, QPixmap, QPainter
from qgis.PyQt.QtSvg import QSvgRenderer

ICONS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "icons")


def plugin_icon():
    """Return the main QuickTable plugin icon."""
    return QIcon(os.path.join(ICONS_DIR, "icon.png"))


TOOL_ICONS = {
    "settings": '<path d="M4 7h9M19 7h1M4 17h1M11 17h9"/><circle cx="16" cy="7" r="2.6"/><circle cx="8" cy="17" r="2.6"/>',
    "refresh": '<path d="M20 11a8 8 0 0 0-14-5L4 8"/><path d="M4 4v4h4M4 13a8 8 0 0 0 14 5l2-2"/><path d="M20 20v-4h-4"/>',
    "undo": '<path d="m9 8-4 4 4 4"/><path d="M5 12h9a5 5 0 0 1 5 5"/>',
    "redo": '<path d="m15 8 4 4-4 4"/><path d="M19 12h-9a5 5 0 0 0-5 5"/>',
    "copy": '<rect x="8" y="8" width="11" height="12" rx="1"/><path d="M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v11a1 1 0 0 0 1 1h3"/>',
    "export": '<path d="M12 3v11m-4-4 4 4 4-4M5 16v3a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-3"/>',
    "columns": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16M15 4v16"/>',
    "select": '<path d="m4 4 15 6-6 2-2 6z"/>',
    "nearby": '<path d="M19 10c0 5-7 10-7 10S5 15 5 10a7 7 0 0 1 14 0z"/><circle cx="12" cy="10" r="2"/>',
    "save": '<path d="M5 3h12l3 3v14H4V3z"/><path d="M7 3v6h9V3M7 20v-7h10v7"/>',
    "fields": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M8 4v16M11 8h7M11 12h7M11 16h7"/>',
    "fieldAdd": '<path d="M4 5h8M4 10h8M4 15h8M17 11v8M13 15h8"/>',
    "fieldDelete": '<path d="M4 5h8M4 10h8M4 15h8M13 15h8"/>',
    "search": '<circle cx="10.5" cy="10.5" r="6"/><path d="m15 15 5 5"/>',
    "bookmark": '<path d="M6 4h12v16l-6-4-6 4z"/>',
    "down": '<path d="m7 10 5 5 5-5"/>',
    "up": '<path d="m7 14 5-5 5 5"/>',
    "left": '<path d="m14 7-5 5 5 5"/>',
    "right": '<path d="m10 7 5 5-5 5"/>',
    "close": '<path d="m6.5 6.5 11 11M17.5 6.5l-11 11"/>',
    "stats": '<path d="M5 20v-7M12 20V5M19 20v-10"/>',
    "edit": '<path d="M4 20l1-4L16 5l3 3L8 19z"/><path d="m13.5 7.5 3 3"/>',
    "zoom": '<path d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5"/><circle cx="12" cy="12" r="2"/>',
    "trash": '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "warn": '<path d="M12 4 2.5 20h19zM12 10v4.5M12 17.3v.01"/>',
    "cup": '<path d="M5 9h11v6a4 4 0 0 1-4 4H9a4 4 0 0 1-4-4zM16 10.5h1.5a2.25 2.25 0 0 1 0 4.5H16M8.5 3v2.5M12.5 3v2.5"/>',
    "layerPolygon": '<path d="M5 8l8-4 7 7-5 9-9-3z"/>',
    "layerLine": '<path d="m4 18 6-9 5 5 5-9"/>',
    "layerPoint": '<circle cx="7" cy="8" r="2"/><circle cx="17" cy="11" r="2"/><circle cx="10" cy="17" r="2"/>',
    "layerTable": '<rect x="4" y="5" width="16" height="14" rx="1.5"/><path d="M4 10h16M4 14.500h16M10 10v9"/>',
}

SCOPE_ICONS = {
    "selected": (
        '<rect x="2.5" y="2.5" width="17" height="16" rx="3" fill="#ffffff" stroke="#111111" stroke-width="2"/>'
        '<path d="M2.5 5.5a3 3 0 0 1 3-3h11a3 3 0 0 1 3 3V8H2.5V5.5z" fill="#0a84ff" stroke="#111111" stroke-width="2"/>'
        '<rect x="3.5" y="8.8" width="15" height="4.5" fill="#ffd400"/>'
        '<path d="M2.5 13.3h17M8.5 8v10.5M14 8v10.5" fill="none" stroke="#111111" stroke-width="1.6"/>'
        '<circle cx="17.5" cy="17.5" r="4.3" fill="#ffd400" stroke="#111111" stroke-width="1.8"/>'
        '<path d="M15.6 17.5l1.3 1.4 2.7-2.8" fill="none" stroke="#111111" stroke-width="1.8" '
        'stroke-linecap="round" stroke-linejoin="round"/>'
    ),
    "visible": (
        '<rect x="2.5" y="2.5" width="17" height="16" rx="3" fill="#ffffff" stroke="#111111" stroke-width="2"/>'
        '<path d="M2.5 5.5a3 3 0 0 1 3-3h11a3 3 0 0 1 3 3V8H2.5V5.5z" fill="#0a84ff" stroke="#111111" stroke-width="2"/>'
        '<path d="M2.5 13.3h17M8.5 8v10.5M14 8v10.5" fill="none" stroke="#111111" stroke-width="1.6"/>'
        '<circle cx="16.5" cy="16.5" r="4.3" fill="#d1fae5" stroke="#111111" stroke-width="1.8"/>'
        '<circle cx="16.5" cy="16.5" r="2.0" fill="#10b981"/>'
        '<path d="M19.7 19.7l2.5 2.5" fill="none" stroke="#111111" stroke-width="2.4" stroke-linecap="round"/>'
    ),
    "edited": (
        '<rect x="2.5" y="2.5" width="17" height="16" rx="3" fill="#ffffff" stroke="#111111" stroke-width="2"/>'
        '<path d="M2.5 5.5a3 3 0 0 1 3-3h11a3 3 0 0 1 3 3V8H2.5V5.5z" fill="#0a84ff" stroke="#111111" stroke-width="2"/>'
        '<rect x="3.5" y="8.8" width="15" height="4.5" fill="#fed7aa"/>'
        '<path d="M2.5 13.3h17M8.5 8v10.5M14 8v10.5" fill="none" stroke="#111111" stroke-width="1.6"/>'
        '<path d="M19.8 9.2l2.3 2.3-7.6 7.6-3.2.9.9-3.2 7.6-7.6z" fill="#f97316" stroke="#111111" '
        'stroke-width="1.7" stroke-linejoin="round"/>'
    ),
}


def scope_launch_icon(scope):
    """Return a QuickTable-styled icon matching a launch scope."""
    body = SCOPE_ICONS.get(scope)
    if body is None:
        return plugin_icon()
    svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">{}</svg>'.format(body)
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    icon = QIcon()
    for logical, scale in ((16, 1), (16, 2), (24, 1), (24, 2)):
        pixmap = QPixmap(logical * scale, logical * scale)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter)
        painter.end()
        pixmap.setDevicePixelRatio(scale)
        icon.addPixmap(pixmap)
    return icon


@lru_cache(maxsize=512)
def _icon_pixmaps(name, color):
    """Render every size the interface uses, so icons are never scaled and stay sharp."""
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" '
           'fill="none" stroke="{}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">{}</svg>'
           .format(color, TOOL_ICONS[name]))
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    pixmaps = []
    for side in (16, 20, 24, 30, 32, 40, 48, 64):
        pixmap = QPixmap(side, side)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        renderer.render(painter)
        painter.end()
        pixmaps.append(pixmap)
    return tuple(pixmaps)


def toolbar_icon(name, color, disabled=None, checked=None):
    """Return a crisp SVG icon, with optional colors for disabled and checked buttons."""
    icon = QIcon()
    for shade, mode, state in ((color, QIcon.Mode.Normal, QIcon.State.Off),
                               (disabled, QIcon.Mode.Disabled, QIcon.State.Off),
                               (checked, QIcon.Mode.Normal, QIcon.State.On)):
        for pixmap in _icon_pixmaps(name, shade) if shade else ():
            icon.addPixmap(pixmap, mode, state)
    return icon


THEMES = {
    "dark": dict(
        bg="#1f1e1d", surface="#262624", alt="#2a2927", border="#3d3d3a", border_hi="#5a5955",
        text="#e8e6dc", text_hi="#faf9f5", text_soft="#c2c0b6", muted="#9a9992",
        accent="#73bb98", accent_hi="#88caaa", accent_press="#5aa783", accent_text="#1f1e1d", outside="#e08e36",
        sel_bg="#253c31", sel_fg="#d5efdf", sel_input="#345743", hover_bg="#2f2e2c", press_bg="#2a2927",
        danger="#e0675e", danger_hi="#ff8a80", danger_border="#5a3a37",
        dis_text="#5a5955", dis_border="#2e2d2b", pdis_bg="#293d32", pdis_text="#587965", ddis_text="#5a4442",
        grid="#34332f", scroll="#3d3d3a", scroll_hi="#5a5955",
        preview_halo="#1f1e1d", preview_label_selected="#88caaa", preview_label="#e8e6dc",
        edit_bar="#232a26", missing="#e08e36", on_danger="#1f1e1d",
        coffee_bg="#3b2d1a", coffee_hover="#4a3920", coffee_border="#80602f", coffee_text="#f2bd78"),
    "light": dict(
        bg="#faf9f5", surface="#ffffff", alt="#f5f4ee", border="#dedcd1", border_hi="#b8b5a8",
        text="#1f1e1d", text_hi="#000000", text_soft="#4a4943", muted="#73726c",
        accent="#2e7d5b", accent_hi="#256649", accent_press="#1c5139", accent_text="#ffffff", outside="#d97706",
        sel_bg="#e7f3ec", sel_fg="#1e4935", sel_input="#e7f3ec", hover_bg="#f0eee6", press_bg="#f0eee6",
        danger="#c0392b", danger_hi="#a52f23", danger_border="#e7b9b3",
        dis_text="#b0aea5", dis_border="#e8e6dc", pdis_bg="#d4e7db", pdis_text="#6f8b7b", ddis_text="#d9a7a1",
        grid="#e6e3d8", scroll="#d4d1c5", scroll_hi="#b8b5a8",
        preview_halo="#ffffff", preview_label_selected="#174d37", preview_label="#454c47",
        edit_bar="#e7f3ec", missing="#a85507", on_danger="#ffffff",
        coffee_bg="#fdf0d9", coffee_hover="#fbe5c0", coffee_border="#e3b25f", coffee_text="#7a4504"),
}

FONT = '"Segoe UI", "Helvetica Neue", "Noto Sans", Ubuntu, "DejaVu Sans", sans-serif'
MONO_FONT = '"Cascadia Mono", Consolas, Menlo, "DejaVu Sans Mono", monospace'

# @name tokens are replaced with the colors of the chosen theme
TEMPLATE = """
* { font-family: @font; font-size: @font_size; }
QDialog { background: @bg; }
QWidget { color: @text; }
QToolTip { background: @surface; color: @text; border: 1px solid @border; padding: 3px 6px; }

QFrame#card, QFrame#toolRow { background: transparent; border: none; }
QFrame#toolSeparator { background: @border; border: none; }
QFrame#editBar { background: @edit_bar; border: none; border-top: 1px solid @border; border-bottom: 1px solid @border; }
QFrame#selectionChip { background: @sel_bg; border: none; border-radius: 4px; }
QFrame#selectionChip QLabel { color: @sel_fg; background: transparent; }
QFrame#fieldFilterPopup { background: @surface; border: 1px solid @border_hi; }
QFrame#popupFooter { background: transparent; border: none; border-top: 1px solid @grid; }
QFrame#dialogFooter { background: @surface; border: none; border-top: 1px solid @border; }
QFrame#divider { background: @border; border: none; }
QLabel#status, QLabel#softLabel { color: @text_soft; background: transparent; }
QLabel#softLabel[error="true"] { color: @danger; }
QLabel#typeTag { color: @muted; background: transparent; }
QLabel#sectionTitle { color: @text; font-weight: 600; background: transparent; }
QLabel#popupTitle, QLabel#emptyTitle { color: @text; font-size: @title_size; font-weight: 600; background: transparent; }
QFrame#featurePreview, QFrame#tableArea { background: @surface; border: 1px solid @border; border-radius: 6px; }
QFrame#tableArea[editing="true"] { border-color: @accent; }
QFrame#previewHeader { background: transparent; border: none; border-bottom: 1px solid @grid; }
QLabel#previewTitle { color: @text; font-size: @title_size; font-weight: 600; background: transparent; }
QLabel#previewSecondary { color: @text_soft; background: transparent; }
QLabel#previewSelectedSwatch { background: @sel_bg; border: 1px solid @accent; border-radius: 3px; }
QLabel#previewNearbySwatch { background: @alt; border: 1px solid @border_hi; border-radius: 3px; }
QLabel#previewOutsideSwatch { background: transparent; border: 1px dashed @outside; border-radius: 3px; }
QFrame#previewMapFrame { background: @surface; border: none; border-top: 1px solid @grid; border-bottom: 1px solid @grid; }
QSplitter::handle { background: transparent; }

QLineEdit, QComboBox, QAbstractSpinBox {
    background: @surface; border: 1px solid @border; border-radius: 5px;
    padding: 3px 8px; min-height: 18px; selection-background-color: @sel_input; selection-color: @text_hi;
}
QLineEdit:hover, QComboBox:hover, QAbstractSpinBox:hover { border-color: @border_hi; }
QLineEdit:focus, QComboBox:focus, QAbstractSpinBox:focus { border-color: @accent; }
QLineEdit:disabled, QComboBox:disabled, QAbstractSpinBox:disabled { color: @dis_text; border-color: @dis_border; }
QLineEdit#iconSearch, QLineEdit#globalSearch { padding-left: 1px; }
QComboBox QLineEdit { border: none; padding: 0; min-height: 0; background: transparent; }
QTableWidget QLineEdit, QTableWidget QComboBox, QTableWidget QAbstractSpinBox {
    border: 2px solid @accent; border-radius: 0; padding: 0 5px; min-height: 0;
}
QTableWidget QComboBox QLineEdit, QTableWidget QAbstractSpinBox QLineEdit { border: none; padding: 0; }
QPlainTextEdit {
    background: @surface; color: @text; border: 1px solid @border; border-radius: 5px;
    padding: 3px 5px; selection-background-color: @sel_input; selection-color: @text_hi;
}
QPlainTextEdit#expression { font-family: @mono; }
QPlainTextEdit:hover { border-color: @border_hi; }
QPlainTextEdit:focus { border: 1px solid @accent; }
QPlainTextEdit:disabled { color: @dis_text; border-color: @dis_border; }
QComboBox::drop-down { border: none; width: 22px; subcontrol-origin: padding; subcontrol-position: center right; }
QComboBox::down-arrow { image: url(@down_url); width: 10px; height: 10px; }
QAbstractSpinBox, QAbstractSpinBox:focus { padding-right: 28px; }
QAbstractSpinBox::up-button {
    subcontrol-origin: border; subcontrol-position: top right; width: 24px;
    border: 1px solid @border;
    border-top-right-radius: 5px; background: @alt;
}
QAbstractSpinBox::down-button {
    subcontrol-origin: border; subcontrol-position: bottom right; width: 24px;
    border: 1px solid @border; border-top: none; border-bottom-right-radius: 5px; background: @alt;
}
QAbstractSpinBox::up-button:hover, QAbstractSpinBox::down-button:hover { background: @hover_bg; }
QAbstractSpinBox::up-button:pressed, QAbstractSpinBox::down-button:pressed { background: @sel_bg; }
QAbstractSpinBox::up-arrow { image: url(@up_url); width: 10px; height: 10px; }
QAbstractSpinBox::down-arrow { image: url(@down_url); width: 10px; height: 10px; }
QAbstractItemView {
    background: @surface; color: @text; border: 1px solid @border; outline: 0;
    selection-background-color: @sel_bg; selection-color: @sel_fg;
}
QListWidget { border-radius: 5px; padding: 3px 0; }
QListWidget::item { min-height: 24px; padding: 1px 8px; color: @text; }
QListWidget::item:hover { background: @hover_bg; }
QListWidget::item:selected { background: @hover_bg; color: @text; }

QPushButton {
    background: @surface; border: 1px solid @border; border-radius: 5px;
    padding: 4px 11px; min-height: 18px; color: @text; font-weight: normal; outline: none;
}
QPushButton:hover { background: @hover_bg; border-color: @border_hi; }
QPushButton:pressed { background: @border; }
QPushButton:disabled { background: transparent; color: @dis_text; border-color: @dis_border; }
QPushButton[keyboardFocus="true"] { border-color: @accent; }

QPushButton#quiet, QPushButton#statsToggle, QPushButton#danger {
    background: transparent; border: 1px solid transparent; color: @text_soft; padding: 4px 7px;
}
QPushButton#danger { color: @danger; }
QPushButton#quiet:hover, QPushButton#statsToggle:hover, QPushButton#danger:hover { background: @hover_bg; }
QFrame#editBar QPushButton#quiet:hover, QFrame#editBar QPushButton#danger:hover,
QFrame#editBar QToolButton#iconButton:hover { background: @sel_input; }
QPushButton#quiet:pressed, QPushButton#statsToggle:pressed, QPushButton#danger:pressed { background: @border; }
QPushButton#quiet:disabled, QPushButton#statsToggle:disabled, QPushButton#danger:disabled {
    background: transparent; border-color: transparent; color: @dis_text;
}
QPushButton#quiet[keyboardFocus="true"], QPushButton#statsToggle[keyboardFocus="true"],
QPushButton#danger[keyboardFocus="true"] { border-color: @accent; }
QPushButton#quiet[menuButton="true"] { padding-right: 24px; }
QPushButton#statsToggle:checked, QPushButton#editToggle:checked {
    background: @sel_bg; border-color: @accent; color: @sel_fg;
}
QPushButton#statsToggle:checked:hover, QPushButton#editToggle:checked:hover { background: @sel_input; }
QPushButton#editToggle { padding: 4px 10px 4px 8px; }

QPushButton#primary, QInputDialog QPushButton:default { background: @accent; border-color: @accent; color: @accent_text; font-weight: 600; }
QPushButton#primary:hover, QInputDialog QPushButton:default:hover { background: @accent_hi; border-color: @accent_hi; }
QPushButton#primary:pressed { background: @accent_press; border-color: @accent_press; }
QPushButton#primary:disabled { background: @dis_border; border-color: @dis_border; color: @dis_text; }
QPushButton#primary[keyboardFocus="true"], QPushButton#dangerFill[keyboardFocus="true"] { border-color: @text_hi; }
QPushButton#dangerFill { background: @danger; border-color: @danger; color: @on_danger; font-weight: 600; }
QPushButton#dangerFill:hover, QPushButton#dangerFill:pressed { background: @danger_hi; border-color: @danger_hi; }
QPushButton#support {
    background: @coffee_bg; border-color: @coffee_border; color: @coffee_text; font-weight: 600; padding: 3px 10px 3px 8px;
}
QPushButton#support:hover, QPushButton#support:pressed { background: @coffee_hover; }
QPushButton#support[keyboardFocus="true"] { border-color: @coffee_text; }
QPushButton#segment { background: transparent; border: none; border-radius: 4px; padding: 4px 16px; color: @text_soft; }
QPushButton#segment:hover { background: @hover_bg; }
QPushButton#segment:checked { background: @sel_bg; color: @sel_fg; }
QPushButton#segment[keyboardFocus="true"] { border: 1px solid @accent; padding: 3px 15px; }
QFrame#segmented { background: @surface; border: 1px solid @border; border-radius: 6px; }

QToolButton#iconButton {
    background: transparent; border: 1px solid transparent; border-radius: 5px; padding: 5px; outline: none;
}
QToolButton#iconButton:hover { background: @hover_bg; }
QToolButton#iconButton:pressed { background: @border; }
QToolButton#iconButton:disabled { background: transparent; }
QToolButton#iconButton[keyboardFocus="true"] { border-color: @accent; }
QFrame#selectionChip QToolButton#iconButton { padding: 2px; border-radius: 4px; }
QFrame#selectionChip QToolButton#iconButton:hover { background: @sel_input; }

QMenu { background: @surface; color: @text; border: 1px solid @border_hi; padding: 4px; }
QMenu::item { background: transparent; color: @text; padding: 7px 28px 7px 18px; border-radius: 4px; }
QMenu::item:selected { background: @sel_bg; color: @sel_fg; }
QMenu::item:disabled { color: @dis_text; }
QMenu::separator { height: 1px; background: @border; margin: 4px 8px; }
QMenu::icon { left: 10px; }

QCheckBox { spacing: 6px; background: transparent; color: @text; }
QCheckBox:disabled { color: @dis_text; }
QCheckBox#freezeList { margin-left: 6px; margin-right: 4px; }
QCheckBox::indicator, QListWidget::indicator {
    width: 14px; height: 14px; border: 1px solid @border_hi; border-radius: 3px; background: @surface;
}
QCheckBox::indicator:hover, QListWidget::indicator:hover { border-color: @accent; }
QCheckBox::indicator:disabled { border-color: @dis_border; background: transparent; }
QCheckBox::indicator:checked, QListWidget::indicator:checked {
    background: @accent; border-color: @accent; image: url(@check_url);
}

QTableWidget {
    background: @surface; border: 1px solid @border; border-radius: 5px; gridline-color: @grid;
    selection-background-color: @sel_bg; selection-color: @sel_fg;
}
QFrame#tableArea QTableWidget { border: none; border-radius: 0; }
QTableWidget::item { padding: 0 7px; border: none; border-bottom: 1px solid @grid; }
QTableWidget::item:hover { background: @hover_bg; }
QTableWidget::item:selected { background: @sel_bg; }
QHeaderView { background: @alt; border: none; }
QHeaderView::section {
    background: @alt; color: @text; font-weight: 600;
    padding: 4px 8px; border: none; border-right: 1px solid @grid; border-bottom: 1px solid @border;
}
QHeaderView::section:horizontal:last, QHeaderView::section:horizontal:only-one { border-right: none; }
QHeaderView::section:vertical {
    color: @muted; font-weight: normal; padding: 0 9px; border-bottom: 1px solid @grid;
}
QHeaderView::section:vertical:checked { background: @sel_bg; color: @sel_fg; }
QTableCornerButton::section {
    background: @alt; border: none; border-right: 1px solid @grid; border-bottom: 1px solid @border;
}

QAbstractScrollArea::corner { background: transparent; border: none; }
QScrollBar:vertical { background: transparent; width: 9px; margin: 1px; }
QScrollBar::handle:vertical { background: @scroll; border-radius: 3px; min-height: 24px; }
QScrollBar::handle:vertical:hover { background: @scroll_hi; }
QScrollBar:horizontal { background: transparent; height: 9px; margin: 1px; }
QScrollBar::handle:horizontal { background: @scroll; border-radius: 3px; min-width: 24px; }
QScrollBar::handle:horizontal:hover { background: @scroll_hi; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
"""

# dropdown lists are separate pop-up windows, so they are styled directly
POPUP_TEMPLATE = """
QListView, QAbstractItemView {
    font-family: @font; font-size: @font_size;
    background-color: @surface; color: @text; border: 1px solid @border; outline: 0;
    selection-background-color: @sel_bg; selection-color: @sel_fg;
}
QListView::item, QAbstractItemView::item {
    min-height: 24px; padding: 1px 8px; border: none; color: @text; background-color: @surface;
}
QListView::item:hover, QAbstractItemView::item:hover { background-color: @hover_bg; color: @sel_fg; }
QListView::item:selected, QAbstractItemView::item:selected { background-color: @sel_bg; color: @sel_fg; }
QScrollBar:vertical { background: transparent; width: 9px; margin: 1px; }
QScrollBar::handle:vertical { background: @scroll; border-radius: 3px; min-height: 24px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
"""


def _fill(template, name, font_family=None, font_size=9):
    t = dict(THEMES[name])
    here = ICONS_DIR
    t["font"] = '"{}"'.format(font_family.replace("\\", "\\\\").replace('"', '\\"')) if font_family else FONT
    t["mono"] = MONO_FONT
    t["font_size"] = "{}pt".format(font_size)
    t["title_size"] = "{}pt".format(font_size + 1)
    t["down_url"] = os.path.join(here, "down_%s.svg" % name).replace("\\", "/")
    t["up_url"] = os.path.join(here, "up_%s.svg" % name).replace("\\", "/")
    t["check_url"] = os.path.join(here, "check_%s.svg" % name).replace("\\", "/")
    return re.sub(r"@(\w+)", lambda m: t[m.group(1)], template)


def build_css(name, font_family=None, font_size=9):
    """Build the dialog stylesheet for the named theme and font."""
    return _fill(TEMPLATE, name, font_family, font_size)


def dark_palette(widget, name):
    """Apply theme surface/text colors to a widget's QPalette."""
    t = THEMES[name]
    pal = widget.palette()
    pal.setColor(QPalette.ColorRole.Base, QColor(t["surface"]))
    pal.setColor(QPalette.ColorRole.Window, QColor(t["surface"]))
    pal.setColor(QPalette.ColorRole.Text, QColor(t["text"]))
    pal.setColor(QPalette.ColorRole.WindowText, QColor(t["text"]))
    pal.setColor(QPalette.ColorRole.Highlight, QColor(t["sel_bg"]))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor(t["sel_fg"]))
    widget.setPalette(pal)


def style_combo_popup(combo, name, font_family=None, font_size=9):
    """Style a combo box's popup list view and completer popup."""
    css = _fill(POPUP_TEMPLATE, name, font_family, font_size)
    view = combo.view()
    view.setStyleSheet(css)
    dark_palette(view, name)
    box = view.parentWidget()  # the frame around the list
    if box is not None:
        dark_palette(box, name)
        box.setAutoFillBackground(True)
    comp = combo.completer()   # typing suggestions of editable boxes
    if comp is not None and comp.popup() is not None:
        comp.popup().setStyleSheet(css)
        dark_palette(comp.popup(), name)
