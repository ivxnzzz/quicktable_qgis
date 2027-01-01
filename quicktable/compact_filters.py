"""Column-header controls and per-column text presentation."""

import math
from decimal import Decimal, InvalidOperation

from .numeric_statistics import format_stat
from .widgets import draw_chevron

from qgis.PyQt.QtCore import Qt, QRect, QRectF, QSize, QDate, QPoint, QEvent, pyqtSignal
from qgis.PyQt.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QTextDocument, QTextOption, QPalette
from qgis.PyQt.QtWidgets import QHeaderView, QStyledItemDelegate, QStyleOptionViewItem, QComboBox, QDateEdit, QLineEdit, QWidget, QToolTip

NULL_ROLE = int(Qt.ItemDataRole.UserRole) + 1
EDITED_ROLE = NULL_ROLE + 1
TYPE_TAGS = {"integer": "123", "number": "123", "boolean": "T/F", "date": "date", "datetime": "date", "time": "time"}


def type_tag(kind):
    """Return the short data-type tag shown beside a column name."""
    return TYPE_TAGS.get(kind, "abc")


def small_font(font):
    """Return the quieter size used for type tags and statistics."""
    result = QFont(font)
    result.setPointSizeF(max(7.5, font.pointSizeF() - 1) if font.pointSizeF() > 0 else 8)
    result.setBold(False)
    return result


def name_font(font):
    result = QFont(font)
    result.setWeight(QFont.Weight.DemiBold)
    return result


class StatisticsStrip(QWidget):
    """Paint statistics in the same viewport coordinates as the table headers."""
    def __init__(self, table, parent=None):
        super().__init__(parent)
        self.table = table
        self.summaries = {}
        self.state = "loading"
        self.message = "Calculating…"
        self.background = "#ffffff"
        self.grid = "#e6e3d8"
        self.foreground = "#4a4943"
        self.missing = "#a85507"
        self.accent = "#2e7d5b"
        self.setMouseTracking(True)
        table.horizontalScrollBar().valueChanged.connect(self.geometry_changed)
        table.horizontalHeader().sectionResized.connect(self.geometry_changed)
        table.horizontalHeader().geometriesChanged.connect(self.geometry_changed)
        table.viewport().installEventFilter(self)
        self.update_height()

    def geometry_changed(self, *args):
        self.update()

    def line_height(self):
        return QFontMetrics(small_font(self.font())).height() + 4

    def update_height(self):
        self.setFixedHeight(max(96, 4 * self.line_height() + 22))
        self.update()

    def eventFilter(self, watched, event):
        if watched is self.table.viewport() and event.type() in (QEvent.Type.Resize, QEvent.Type.Move, QEvent.Type.Show):
            self.update()
        return super().eventFilter(watched, event)

    def viewport_offset(self):
        return self.mapFromGlobal(self.table.viewport().mapToGlobal(QPoint(0, 0))).x()

    def set_state(self, state, summaries=None, message=""):
        self.state = state
        self.summaries = summaries or {}
        self.message = message
        self.update()

    def lines_for(self, index):
        if self.state != "ready":
            return [self.message or "Calculating…"]
        summary = self.summaries.get(index)
        if summary is None:
            return ["No statistics"]
        count, nulls, total, minimum, maximum, numeric = summary[:6]
        info = summary[6] if len(summary) > 6 else {}
        distinct = ">={:,}".format(info["distinct"]) if info.get("capped") else "{:,}".format(info.get("distinct", 0))
        lines = ["Non-null: {}".format(count), "NULL: {}".format(nulls)]
        lines.append("Distinct: {}".format(distinct))
        if numeric:
            numeric_count = info.get("numeric_count", count)
            lines.extend(["Sum: {}".format(format_stat(total) if numeric_count else "—"),
                          "Avg: {}".format(format(Decimal(total) / numeric_count, ".12g") if numeric_count else "—"),
                          "Min: {}".format(format_stat(minimum) if numeric_count else "—"),
                          "Max: {}".format(format_stat(maximum) if numeric_count else "—")])
            if info.get("nonfinite"):
                lines.append("Non-finite values excluded: {}".format(info["nonfinite"]))
        for value, frequency in info.get("top", []):
            lines.append("{}: {}".format(value or "(empty string)", frequency))
        return lines

    @staticmethod
    def percent(value, total):
        if not total:
            return "0%"
        percentage = value * 100.0 / total
        if 0 < percentage < 1:
            return "<1%"
        return "{}%".format(round(percentage))

    def draw_line(self, painter, rect, text, color=None, align=Qt.AlignmentFlag.AlignLeft):
        painter.setPen(QColor(color or self.foreground))
        painter.drawText(rect, align | Qt.AlignmentFlag.AlignVCenter,
                         painter.fontMetrics().elidedText(str(text), Qt.TextElideMode.ElideRight, max(0, rect.width())))

    def draw_column(self, painter, index, rect):
        """Draw one column's summary inside the same edges as its table column."""
        inner = rect.adjusted(10, 10, -10, -8)
        line = self.line_height()
        rows = [QRect(inner.left(), inner.top() + i * line, inner.width(), line) for i in range(4)]
        summary = self.summaries.get(index)
        if self.state != "ready" or summary is None:
            self.draw_line(painter, rows[0], self.message or "Calculating…")
            return
        count, nulls, _total, minimum, maximum, numeric = summary[:6]
        info = summary[6] if len(summary) > 6 else {}
        all_count = count + nulls
        distinct = info.get("distinct", 0)
        if info.get("capped"):
            heading = "≥{:,} distinct".format(distinct)
        elif not numeric and all_count > 1 and distinct == all_count:
            heading = "All unique"
        else:
            heading = "{:,} distinct".format(distinct)
        missing = "{:,} missing".format(nulls) if nulls else ""
        used = 0
        if missing:
            used = min(inner.width(), painter.fontMetrics().horizontalAdvance(missing))
            self.draw_line(painter, rows[0], missing, self.missing, Qt.AlignmentFlag.AlignRight)
        # In a narrow column the missing count matters more than the distinct count.
        if inner.width() - used > painter.fontMetrics().horizontalAdvance("0…") + 6:
            self.draw_line(painter, rows[0].adjusted(0, 0, -used - 6 if used else 0, 0), heading)
        if numeric and info.get("histogram"):
            bins = info["histogram"]
            tallest = max(bins) or 1
            top, bottom = rows[1].top() + 1, rows[3].top() - 2
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(self.accent))
            for i, amount in enumerate(bins):
                left = inner.left() + i * inner.width() // len(bins)
                right = inner.left() + (i + 1) * inner.width() // len(bins)
                height = max(1, round((bottom - top) * amount / tallest)) if amount else 0
                if height:
                    painter.drawRect(left, bottom - height, max(1, right - left - 2), height)
            low, high = format_stat(minimum, 8), format_stat(maximum, 8)
            high_width = min(inner.width(), painter.fontMetrics().horizontalAdvance(high))
            self.draw_line(painter, rows[3], high, align=Qt.AlignmentFlag.AlignRight)
            if painter.fontMetrics().horizontalAdvance(low) + high_width + 6 <= inner.width():
                self.draw_line(painter, rows[3], low)
        elif info.get("range"):
            self.draw_line(painter, rows[1], "From " + info["range"][0])
            self.draw_line(painter, rows[2], "To " + info["range"][1])
        elif distinct < all_count:
            for row, (value, frequency) in zip(rows[1:], info.get("top", [])):
                percent = self.percent(frequency, all_count)
                width = min(row.width(), painter.fontMetrics().horizontalAdvance(percent))
                self.draw_line(painter, row, percent, align=Qt.AlignmentFlag.AlignRight)
                self.draw_line(painter, row.adjusted(0, 0, -width - 6, 0), value or "(empty string)")

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(self.background))
        painter.setFont(small_font(self.font()))
        header = self.table.horizontalHeader()
        offset = self.viewport_offset()
        bottom = self.height() - 1
        grid = QPen(QColor(self.grid), 1)
        painter.setPen(grid)
        painter.drawLine(offset - 1, 0, offset - 1, bottom)
        painter.drawLine(offset, bottom, self.width(), bottom)
        painter.setClipRect(QRect(offset, 0, self.table.viewport().width(), self.height()))
        if self.table.columnCount() == 0 and self.message:
            self.draw_line(painter, QRect(offset + 10, 10, max(0, self.table.viewport().width() - 20),
                                          self.line_height()), self.message)
        for index in range(self.table.columnCount()):
            if self.table.isColumnHidden(index):
                continue
            x = offset + header.sectionViewportPosition(index)
            width = header.sectionSize(index)
            if x + width < offset or x > offset + self.table.viewport().width():
                continue
            painter.setPen(grid)
            painter.drawLine(x + width - 1, 0, x + width - 1, bottom)
            self.draw_column(painter, index, QRect(x, 0, width, self.height()))
        painter.end()

    def event(self, event):
        if event.type() == QEvent.Type.ToolTip:
            x = event.pos().x() - self.viewport_offset()
            index = self.table.horizontalHeader().logicalIndexAt(x)
            if index >= 0 and not self.table.isColumnHidden(index):
                name = self.table.horizontalHeaderItem(index)
                title = name.text() if name else "Column"
                QToolTip.showText(event.globalPos(), title + "\n" + "\n".join(self.lines_for(index)), self)
                return True
        return super().event(event)


class ColumnTextDelegate(QStyledItemDelegate):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.wrapped = False
        self.field_kind = "text"
        self.value_map = []
        self.number_format = "original"
        self.edit_color = "#2e7d5b"
        self._size_document = QTextDocument()
        self._size_document.setDocumentMargin(0)

    def displayText(self, value, locale):
        text = super().displayText(value, locale)
        if self.field_kind not in ("integer", "number") or self.number_format == "original" or not text:
            return text
        try:
            number = Decimal(str(value))
            if not number.is_finite():
                return text
            if self.number_format == "trim":
                formatted = format(number, "f")
                return formatted.rstrip("0").rstrip(".") if "." in formatted else formatted
            if self.number_format == "whole":
                return format(number, ".0f")
            if self.number_format in ("1", "2", "3"):
                return format(number, ".{}f".format(self.number_format))
        except (InvalidOperation, ValueError):
            pass
        return text

    def createEditor(self, parent, option, index):
        if self.value_map:
            editor = QComboBox(parent)
            editor.addItem("(NULL)", None)
            for label, value in self.value_map:
                editor.addItem(label, str(value))
            return editor
        if self.field_kind == "boolean":
            editor = QComboBox(parent)
            editor.addItem("(NULL)", None)
            editor.addItem("True", "true")
            editor.addItem("False", "false")
            return editor
        if self.field_kind == "date" and QDate.fromString(str(index.data(Qt.ItemDataRole.EditRole) or ""), Qt.DateFormat.ISODate).isValid():
            editor = QDateEdit(parent)
            editor.setDateRange(QDate(1, 1, 1), QDate(9999, 12, 31))
            editor.setCalendarPopup(True)
            editor.setDisplayFormat("yyyy-MM-dd")
            return editor
        return super().createEditor(parent, option, index)

    def setEditorData(self, editor, index):
        if isinstance(editor, QComboBox):
            original = index.data(Qt.ItemDataRole.EditRole)
            value = None if index.data(NULL_ROLE) or original is None else str(original)
            if self.field_kind == "boolean" and not self.value_map:
                value = value.lower() if value is not None else None
                value = {"1": "true", "0": "false"}.get(value, value)
            match = next((i for i in range(editor.count())
                          if (None if editor.itemData(i) is None else str(editor.itemData(i))) == value), -1)
            if match < 0:
                editor.addItem(str(original), str(original))
                match = editor.count() - 1
            editor.setCurrentIndex(match)
        elif isinstance(editor, QDateEdit):
            date = QDate.fromString(str(index.data(Qt.ItemDataRole.EditRole)), Qt.DateFormat.ISODate)
            editor.setDate(date if date.isValid() else QDate.currentDate())
        else:
            super().setEditorData(editor, index)
            if isinstance(editor, QLineEdit):
                editor.setProperty("initialNull", bool(index.data(NULL_ROLE)))
                editor.textEdited.connect(lambda: editor.setProperty("initialNull", False))

    def setModelData(self, editor, model, index):
        if isinstance(editor, QComboBox):
            value = editor.currentData()
        elif isinstance(editor, QDateEdit):
            value = editor.date().toString(Qt.DateFormat.ISODate)
        elif isinstance(editor, QLineEdit):
            value = None if editor.property("initialNull") and not editor.text() else editor.text()
        else:
            super().setModelData(editor, model, index)
            return
        previous_null = bool(index.data(NULL_ROLE))
        previous_text = index.data(Qt.ItemDataRole.EditRole)
        model.setData(index, value is None, NULL_ROLE)
        text = "" if value is None else value
        model.setData(index, text, Qt.ItemDataRole.EditRole)
        if previous_text == text and previous_null != (value is None):
            model.dataChanged.emit(index, index, [int(Qt.ItemDataRole.EditRole)])

    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        if index.data(EDITED_ROLE):
            painter.save()
            painter.setPen(QPen(QColor(self.edit_color), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.SquareCap,
                                Qt.PenJoinStyle.MiterJoin))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(option.rect.adjusted(1, 1, -1, -1))
            painter.restore()

    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        if self.field_kind in ("integer", "number") and not self.value_map:
            option.displayAlignment = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        if index.data(NULL_ROLE):
            option.text = "NULL"
            option.font.setItalic(True)
            for role in (QPalette.ColorRole.Text, QPalette.ColorRole.HighlightedText):
                color = option.palette.color(role)
                color.setAlphaF(color.alphaF() * 0.6)
                option.palette.setColor(role, color)
        if self.wrapped:
            option.features |= QStyleOptionViewItem.ViewItemFeature.WrapText
            option.textElideMode = Qt.TextElideMode.ElideNone
        else:
            option.features &= ~QStyleOptionViewItem.ViewItemFeature.WrapText
            option.textElideMode = Qt.TextElideMode.ElideRight

    def sizeHint(self, option, index):
        size = super().sizeHint(option, index)
        if not self.wrapped or option.rect.width() <= 1:
            return size
        styled = QStyleOptionViewItem(option)
        self.initStyleOption(styled, index)
        document = self._size_document
        document.setDefaultFont(styled.font)
        text_option = QTextOption()
        text_option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        document.setDefaultTextOption(text_option)
        document.setPlainText(styled.text)
        document.setTextWidth(max(1, option.rect.width() - 20))
        return QSize(size.width(), max(size.height(), math.ceil(document.size().height()) + 8))


class FilterHeader(QHeaderView):
    filterRequested = pyqtSignal(int)
    sortRequested = pyqtSignal(int)

    def __init__(self, orientation, parent=None):
        super().__init__(orientation, parent)
        self.filtered_columns = set()
        self.filter_labels = {}
        self.column_kinds = []
        self.background = "#f5f4ee"
        self.text_color = "#1f1e1d"
        self.tag_color = "#73726c"
        self.grid = "#e6e3d8"
        self.border = "#dedcd1"
        self.active_color = "#2e7d5b"
        self.active_background = "#e7f3ec"
        self.active_text = "#1e4935"
        self.filter_background = "#ffffff"
        self.pressed_part = None
        self.setToolTip("Click a column name to sort. Click the filter below it for filtering and column options. Drag a border to resize.")

    def sizeHint(self):
        size = super().sizeHint()
        return QSize(size.width(), max(32, self.fontMetrics().height() + 15) * 2)

    def kind(self, index):
        return self.column_kinds[index] if index < len(self.column_kinds) else "text"

    def width_for_name(self, name, kind="text"):
        """Return the width that shows a column's type, whole name and sort arrow."""
        tag = QFontMetrics(small_font(self.font())).horizontalAdvance(type_tag(kind))
        return QFontMetrics(name_font(self.font())).horizontalAdvance(name) + tag + 48

    def draw_name(self, painter, rect, index):
        area = rect.adjusted(10, 4, -10, 0)
        if self.isSortIndicatorShown() and self.sortIndicatorSection() == index:
            painter.setPen(QPen(QColor(self.active_color), 1.5))
            x, middle = area.right() - 4, area.center().y() + 1
            up = self.sortIndicatorOrder() == Qt.SortOrder.AscendingOrder
            tip, tail = (middle - 5, middle + 5) if up else (middle + 5, middle - 5)
            turn = 4 if up else -4
            painter.drawLine(x, tip, x, tail)
            painter.drawLine(x, tip, x - 4, tip + turn)
            painter.drawLine(x, tip, x + 4, tip + turn)
            area.setRight(area.right() - 16)
        name = str(self.model().headerData(index, self.orientation(), Qt.ItemDataRole.DisplayRole) or "")
        tag_font, title_font = small_font(self.font()), name_font(self.font())
        tag = type_tag(self.kind(index))
        tag_width = QFontMetrics(tag_font).horizontalAdvance(tag) + 6
        title_metrics = QFontMetrics(title_font)
        # When space is short, the column name takes priority over its type tag.
        if title_metrics.horizontalAdvance(name) + tag_width <= area.width():
            painter.setFont(tag_font)
            painter.setPen(QColor(self.tag_color))
            painter.drawText(area, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, tag)
            area.setLeft(area.left() + tag_width)
        painter.setFont(title_font)
        painter.setPen(QColor(self.text_color))
        numeric = self.kind(index) in ("integer", "number")
        painter.drawText(area, (Qt.AlignmentFlag.AlignRight if numeric else Qt.AlignmentFlag.AlignLeft)
                         | Qt.AlignmentFlag.AlignVCenter,
                         title_metrics.elidedText(name, Qt.TextElideMode.ElideRight, max(0, area.width())))

    def draw_filter(self, painter, rect, index):
        area = rect.adjusted(6, 0, -6, -8)
        active = index in self.filtered_columns
        color = QColor(self.active_text if active else self.tag_color)
        painter.setPen(QPen(QColor(self.active_color if active else self.border), 1))
        painter.setBrush(QColor(self.active_background if active else self.filter_background))
        painter.drawRoundedRect(QRectF(area).adjusted(0.5, 0.5, -0.5, -0.5), 4, 4)
        painter.setFont(self.font())
        painter.setPen(color)
        text_area = area.adjusted(8, 0, -22, 0)
        painter.drawText(text_area, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                         self.fontMetrics().elidedText(self.filter_labels.get(index, "Filter"),
                                                       Qt.TextElideMode.ElideRight, max(0, text_area.width())))
        painter.setPen(QPen(color, 1.3))
        draw_chevron(painter, area.right() - 16, area.center().y() - 1)

    def paintSection(self, painter, rect, logical_index):
        half = rect.height() // 2
        painter.save()
        try:
            painter.fillRect(rect, QColor(self.background))
            painter.setPen(QPen(QColor(self.grid), 1))
            painter.drawLine(rect.right(), rect.top(), rect.right(), rect.bottom())
            painter.setPen(QPen(QColor(self.border), 1))
            painter.drawLine(rect.left(), rect.bottom(), rect.right(), rect.bottom())
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            self.draw_name(painter, QRect(rect.left(), rect.top(), rect.width(), half), logical_index)
            self.draw_filter(painter, QRect(rect.left(), rect.top() + half, rect.width(), rect.height() - half),
                             logical_index)
        finally:
            painter.restore()

    def paintEvent(self, event):
        super().paintEvent(event)
        end = self.length() - self.offset()
        if end < self.viewport().width():
            painter = QPainter(self.viewport())
            painter.fillRect(QRect(end, 0, self.viewport().width() - end, self.height()), QColor(self.background))
            painter.setPen(QPen(QColor(self.border), 1))
            painter.drawLine(end, self.height() - 1, self.viewport().width(), self.height() - 1)
            painter.end()

    def part_at(self, position):
        column = self.logicalIndexAt(position)
        if column < 0:
            return None
        start = self.sectionViewportPosition(column)
        end = start + self.sectionSize(column)
        # Keep the section edges available for the normal resize interaction.
        if not start + 3 < position.x() < end - 4:
            return None
        return (column, "sort" if position.y() < self.height() // 2 else "filter")

    def mousePressEvent(self, event):
        self.pressed_part = self.part_at(event.pos()) if event.button() == Qt.MouseButton.LeftButton else None
        if self.pressed_part is not None:
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        part = self.pressed_part
        self.pressed_part = None
        if part is not None and event.button() == Qt.MouseButton.LeftButton:
            if self.part_at(event.pos()) == part:
                (self.sortRequested if part[1] == "sort" else self.filterRequested).emit(part[0])
            event.accept()
            return
        super().mouseReleaseEvent(event)
