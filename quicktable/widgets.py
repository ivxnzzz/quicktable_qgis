"""Small shared widgets that give QuickTable's windows one consistent look."""

from qgis.PyQt.QtCore import Qt, QEvent, QObject, QRectF, QSize, QUrl, pyqtSignal
from qgis.PyQt.QtGui import (QColor, QDesktopServices, QFontMetrics, QPainter, QPainterPath, QPalette, QPen,
                             QRegion, QTextOption)
from qgis.PyQt.QtWidgets import (QAbstractItemView, QAbstractButton, QButtonGroup, QFrame, QHBoxLayout,
                                 QHeaderView, QLabel, QPushButton, QSizePolicy, QStyledItemDelegate,
                                 QTableWidget, QTableWidgetItem, QToolButton, QVBoxLayout, QWidget)

from .themes import THEMES, toolbar_icon

SUPPORT_URL = "https://buymeacoffee.com/ivxnzzz"
UNDO_HINT = "Undoable until you save edits."


def open_support_page(*args):
    """Open the support page in the user's browser."""
    QDesktopServices.openUrl(QUrl(SUPPORT_URL))


def restyle(widget):
    """Re-read stylesheet rules after a dynamic property changed."""
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


def icon_size(font):
    """Scale 24-unit icons with the interface text."""
    side = max(16, min(24, QFontMetrics(font).height()))
    return QSize(side, side)


class IconButton(QToolButton):
    """Icon-only button. Its text stays available as the accessible name and tooltip."""

    def __init__(self, label, tooltip="", parent=None):
        super().__init__(parent)
        self.setObjectName("iconButton")
        self.setText(label)
        self.setAccessibleName(label)
        self.setToolTip(tooltip or label)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)


class MenuButton(QPushButton):
    """Borderless button that shows a chevron because it opens a menu."""

    def __init__(self, text, parent=None):
        super().__init__(text, parent)
        self.setObjectName("quiet")
        self.setProperty("menuButton", True)
        self.setAutoDefault(False)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(self.palette().color(QPalette.ColorRole.ButtonText), 1.3))
        draw_chevron(painter, self.width() - 17, self.height() / 2 - 1.5)
        painter.end()


def draw_chevron(painter, x, y):
    """Draw an 8 px wide downward chevron whose top-left corner is at x, y."""
    path = QPainterPath()
    path.moveTo(x, y)
    path.lineTo(x + 4, y + 4)
    path.lineTo(x + 8, y)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(path)


class ElidedLabel(QLabel):
    """Single-line label that shortens with an ellipsis instead of widening its window."""

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def minimumSizeHint(self):
        return QSize(40, super().minimumSizeHint().height())

    def paintEvent(self, event):
        text = " ".join(self.text().split())
        shown = self.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, self.contentsRect().width())
        painter = QPainter(self)
        painter.setPen(self.palette().color(QPalette.ColorRole.WindowText))
        painter.drawText(self.contentsRect(), self.alignment() | Qt.AlignmentFlag.AlignVCenter, shown)
        painter.end()

    def event(self, event):
        if event.type() == QEvent.Type.ToolTip:
            fits = self.fontMetrics().horizontalAdvance(self.text()) <= self.contentsRect().width()
            self.setToolTip("" if fits else self.text())
        return super().event(event)


class RoundedBody(QWidget):
    """Clip square children, such as tables, to their panel's rounded corners."""

    def resizeEvent(self, event):
        super().resizeEvent(event)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 5, 5)
        self.setMask(QRegion(path.toFillPolygon().toPolygon()))


class EmptyState(QWidget):
    """Centered explanation and recovery action shown over an empty table."""

    def __init__(self, table, on_clear):
        super().__init__(table)
        self.table = table
        layout = QVBoxLayout(self)
        layout.setSpacing(6)
        layout.addStretch(2)
        self.title = QLabel()
        self.title.setObjectName("emptyTitle")
        self.detail = QLabel()
        self.detail.setObjectName("softLabel")
        self.detail.setWordWrap(True)
        for label in (self.title, self.detail):
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(label)
        layout.addSpacing(6)
        self.button = QPushButton("Clear filters")
        self.button.setAutoDefault(False)
        self.button.clicked.connect(on_clear)
        layout.addWidget(self.button, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch(3)
        table.viewport().installEventFilter(self)
        self.hide()

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Move):
            self.setGeometry(self.table.viewport().geometry())
        return super().eventFilter(watched, event)

    def show_message(self, title, detail, can_clear):
        self.title.setText(title)
        self.detail.setText(detail)
        self.button.setVisible(can_clear)
        self.setGeometry(self.table.viewport().geometry())
        self.show()
        self.raise_()


class SegmentedControl(QFrame):
    """A short list of exclusive choices, with the parts of the combo box API that callers use."""

    currentIndexChanged = pyqtSignal(int)

    def __init__(self, label, parent=None):
        super().__init__(parent)
        self.setObjectName("segmented")
        self.setAccessibleName(label)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.values = []
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(2, 2, 2, 2)
        self.row.setSpacing(2)
        self.group.idToggled.connect(lambda index, checked: self.currentIndexChanged.emit(index) if checked else None)

    def addItem(self, text, value):
        button = QPushButton(text)
        button.setObjectName("segment")
        button.setCheckable(True)
        button.setAutoDefault(False)
        self.group.addButton(button, len(self.values))
        self.row.addWidget(button)
        self.values.append(value)
        if len(self.values) == 1:
            button.setChecked(True)

    def findData(self, value):
        return self.values.index(value) if value in self.values else -1

    def currentIndex(self):
        return self.group.checkedId()

    def currentData(self):
        return self.values[self.group.checkedId()]

    def setCurrentIndex(self, index):
        button = self.group.button(index)
        if button is not None:
            button.setChecked(True)


class CheckListDelegate(QStyledItemDelegate):
    """Tint checked rows so a choice is visible without reading every checkbox."""

    def __init__(self, parent, theme):
        super().__init__(parent)
        self.theme = theme

    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        if option.checkState == Qt.CheckState.Checked:
            colors = THEMES[self.theme]
            option.backgroundBrush = QColor(colors["sel_bg"])
            option.palette.setColor(QPalette.ColorRole.Text, QColor(colors["sel_fg"]))


class ChangesTable(QTableWidget):
    """Read-only before/after preview. The last two columns are the old and new values."""

    def __init__(self, headers, theme, placeholder=""):
        super().__init__(0, len(headers))
        self.theme = theme
        self.placeholder = placeholder
        self.setHorizontalHeaderLabels(headers)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.verticalHeader().hide()
        header = self.horizontalHeader()
        header.setHighlightSections(False)
        header.setSectionsClickable(False)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        for column in range(len(headers)):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Stretch if column >= len(headers) - 2
                                        else QHeaderView.ResizeMode.ResizeToContents)
        self.setMinimumHeight(90)

    def set_rows(self, rows):
        colors = THEMES[self.theme]
        self.setRowCount(len(rows))
        for r, values in enumerate(rows):
            changed = values[-1] != values[-2]
            for c, text in enumerate(values):
                item = QTableWidgetItem(str(text))
                item.setToolTip(str(text))
                color = ("accent" if changed else "text_soft") if c == len(values) - 1 else (
                    "text" if c == len(values) - 2 and changed else "text_soft")
                item.setForeground(QColor(colors[color]))
                self.setItem(r, c, item)
            self.setRowHeight(r, max(26, self.fontMetrics().height() + 10))

    def clear_rows(self):
        self.setRowCount(0)

    def summary(self):
        """Return the previewed changes as text, one per line."""
        return "\n".join("{}: {} → {}".format(" · ".join(texts[:-2]), texts[-2], texts[-1]) for texts in (
            [self.item(r, c).text() for c in range(self.columnCount())] for r in range(self.rowCount())))

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.placeholder and not self.rowCount():
            painter = QPainter(self.viewport())
            painter.setPen(QColor(THEMES[self.theme]["muted"]))
            painter.drawText(QRectF(self.viewport().rect().adjusted(12, 8, -12, -8)), self.placeholder,
                             QTextOption(Qt.AlignmentFlag.AlignCenter))
            painter.end()


class KeyboardFocusRing(QObject):
    """Mark buttons reached by keyboard, so mouse clicks do not leave a focus outline behind."""

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.FocusIn:
            if event.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason,
                                  Qt.FocusReason.ShortcutFocusReason):
                watched.setProperty("keyboardFocus", True)
                restyle(watched)
        elif event.type() == QEvent.Type.FocusOut and watched.property("keyboardFocus"):
            watched.setProperty("keyboardFocus", False)
            restyle(watched)
        return False


def finish_buttons(window):
    """Give every button in a window the same cursor and keyboard focus outline."""
    ring = KeyboardFocusRing(window)
    for button in window.findChildren(QAbstractButton):
        button.installEventFilter(ring)
        if isinstance(button, (QPushButton, QToolButton)):
            button.setCursor(Qt.CursorShape.PointingHandCursor)


def separator():
    line = QFrame()
    line.setObjectName("toolSeparator")
    line.setFixedSize(1, 16)
    return line


def soft_label(text="", wrap=False):
    label = QLabel(text)
    label.setObjectName("softLabel")
    label.setWordWrap(wrap)
    return label


def section_title(text, detail=""):
    """Return a bold heading row and the quiet label beside it."""
    row = QHBoxLayout()
    row.setSpacing(8)
    title = QLabel(text)
    title.setObjectName("sectionTitle")
    row.addWidget(title)
    label = soft_label(detail)
    row.addWidget(label, 1)
    return row, label


def form_row(form, text, field):
    """Add a labelled row to a QFormLayout and return its label."""
    label = soft_label(text)
    form.addRow(label, field)
    return label


def set_hint(label, text, error=False):
    label.setText(text)
    if bool(label.property("error")) != error:
        label.setProperty("error", error)
        restyle(label)


def dialog_body(dialog):
    """Create a dialog's padded content area above a full-width footer."""
    outer = QVBoxLayout(dialog)
    outer.setContentsMargins(0, 0, 0, 0)
    outer.setSpacing(0)
    body = QVBoxLayout()
    body.setContentsMargins(16, 16, 16, 16)
    body.setSpacing(12)
    outer.addLayout(body, 1)
    return body


def dialog_footer(dialog, buttons, hint=None, left=None):
    """Add the action strip: optional left button, a hint, then the dialog buttons."""
    footer = QFrame()
    footer.setObjectName("dialogFooter")
    row = QHBoxLayout(footer)
    row.setContentsMargins(16, 12, 16, 12)
    row.setSpacing(8)
    if left is not None:
        row.addWidget(left)
    if hint is not None:
        row.addWidget(hint, 1)
    else:
        row.addStretch(1)
    row.addWidget(buttons)
    dialog.layout().addWidget(footer)
    finish_buttons(dialog)


def support_button(theme):
    """Create the highlighted support button used in the main window and Settings."""
    button = QPushButton("Buy me a coffee")
    button.setObjectName("support")
    button.setAutoDefault(False)
    button.setToolTip("Support QuickTable: opens " + SUPPORT_URL + " in your browser")
    button.clicked.connect(open_support_page)
    style_support_button(button, theme)
    return button


def style_support_button(button, theme):
    button.setIcon(toolbar_icon("cup", THEMES[theme]["coffee_text"]))
    button.setIconSize(QSize(16, 16))
