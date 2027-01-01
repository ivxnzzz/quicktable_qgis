"""Secondary QuickTable dialogs for settings, schema changes, bulk edits, find/replace, and autofill."""

from qgis.PyQt.QtCore import Qt, QTimer, QMetaType, QSize, QStringListModel
from qgis.PyQt.QtGui import QPalette, QColor, QFont, QFontMetrics
from qgis.PyQt.QtWidgets import (QDialog, QHBoxLayout,
                                 QComboBox, QLineEdit, QTableWidget, QTableWidgetItem,
                                 QLabel, QPushButton, QAbstractItemView, QCompleter,
                                 QCheckBox, QListWidgetItem, QDialogButtonBox,
                                 QFontComboBox, QSpinBox, QStyledItemDelegate, QStyle,
                                 QPlainTextEdit, QFormLayout, QFrame, QHeaderView)
from qgis.core import QgsExpression, QgsFeatureRequest, QgsApplication, QgsTask, QgsVectorLayerFeatureSource, NULL

from .editing import attribute_text, convert_attribute
from .table_actions import evaluate_expression_values
from .tasks import replace_suggestions, replace_columns_snapshot
from .filter_widgets import ClickableCheckList
from .themes import THEMES, _fill, build_css, dark_palette, style_combo_popup, toolbar_icon
from .widgets import (UNDO_HINT, ChangesTable, CheckListDelegate, IconButton, SegmentedControl, dialog_body,
                      dialog_footer, form_row, section_title, set_hint, soft_label, style_support_button,
                      support_button)


def _form():
    """Create a form with the label column and spacing every dialog shares."""
    form = QFormLayout()
    form.setHorizontalSpacing(12)
    form.setVerticalSpacing(8)
    form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    return form


def _beside(field, *others):
    row = QHBoxLayout()
    row.setSpacing(12)
    row.addWidget(field, 1)
    for other in others:
        row.addWidget(other)
    return row


def _ok_cancel(dialog, text):
    """Return the dialog's buttons and its named primary action."""
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    primary = buttons.button(QDialogButtonBox.StandardButton.Ok)
    primary.setText(text)
    primary.setObjectName("primary")
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    return buttons, primary


def _display(value):
    return "NULL" if value is None or value == NULL else attribute_text(value)


def _preview_detail(total):
    return "First 10 of {:,} rows".format(total) if total > 10 else ""


class FontPreviewDelegate(QStyledItemDelegate):
    """Paint each font explicitly, bypassing the interface's stylesheet font."""

    def __init__(self, theme, point_size, parent):
        super().__init__(parent)
        self.theme = theme
        self.point_size = point_size

    def preview_font(self, index):
        return QFont(str(index.data(Qt.ItemDataRole.DisplayRole)), self.point_size)

    def paint(self, painter, option, index):
        colors = THEMES[self.theme]
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)
        painter.save()
        try:
            painter.setClipRect(option.rect)
            painter.fillRect(option.rect, QColor(colors["sel_bg" if selected else "hover_bg" if hover else "surface"]))
            painter.setPen(QColor(colors["sel_fg" if selected else "text"]))
            painter.setFont(self.preview_font(index))
            painter.drawText(option.rect.adjusted(8, 0, -8, 0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                             str(index.data(Qt.ItemDataRole.DisplayRole)))
        finally:
            painter.restore()

    def sizeHint(self, option, index):
        metrics = QFontMetrics(self.preview_font(index))
        return QSize(max(280, metrics.horizontalAdvance(str(index.data(Qt.ItemDataRole.DisplayRole))) + 20),
                     max(24, metrics.height() + 8))


class SettingsDialog(QDialog):
    """Dialog for configuring font family, size, theme, and window pinning."""

    def __init__(self, parent, family, size, theme, pinned=True):
        super().__init__(parent)
        self.setWindowTitle("QuickTable Settings")
        self.setModal(True)
        self.setFont(QFont(family, size))
        self.setStyleSheet(build_css(theme, family, size))
        self.resize(440, 250)
        layout = dialog_body(self)
        form = _form()
        self.font_picker = QFontComboBox()
        self.font_picker.setCurrentFont(QFont(family))
        self.font_picker.setMinimumContentsLength(18)
        self.font_picker.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.font_size_spin = QSpinBox()
        self.font_size_spin.setAccessibleName("Text size")
        self.font_size_spin.setRange(8, 24)
        self.font_size_spin.setSuffix(" pt")
        self.font_size_spin.setValue(size)
        self.font_size_spin.setKeyboardTracking(False)
        self.font_size_spin.setMinimumWidth(90)
        self.font_size_spin.setButtonSymbols(QSpinBox.ButtonSymbols.UpDownArrows)
        form_row(form, "Font", _beside(self.font_picker, self.font_size_spin))
        self.preview = QLabel("Aa Bb Cc  0123456789")
        self.preview.setWordWrap(True)
        form.addRow("", self.preview)
        self.theme_picker = SegmentedControl("Theme")
        self.theme_picker.addItem("Light", "light")
        self.theme_picker.addItem("Dark", "dark")
        self.theme_picker.setCurrentIndex(self.theme_picker.findData(theme))
        row = QHBoxLayout()
        row.addWidget(self.theme_picker)
        row.addStretch(1)
        form_row(form, "Theme", row)
        self.pin_cb = QCheckBox("Keep QuickTable on top")
        self.pin_cb.setChecked(pinned)
        form.addRow("", self.pin_cb)
        layout.addLayout(form)
        layout.addStretch(1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setObjectName("primary")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.support_button = support_button(theme)
        dialog_footer(self, buttons, left=self.support_button)

        self.font_delegate = FontPreviewDelegate(theme, size, self.font_picker)
        self.font_picker.setItemDelegate(self.font_delegate)
        self.updating_preview = False

        def preview_font(*args):
            if self.updating_preview:
                return
            self.updating_preview = True
            try:
                selected_theme = self.theme_picker.currentData()
                self.setStyleSheet(build_css(selected_theme, family, size))
                self.preview.setStyleSheet(_fill(
                    "font-family: @font; font-size: @font_size; color: @text; background: @surface; "
                    "border: 1px solid @border; border-radius: 5px; padding: 8px 12px;", selected_theme,
                    self.font_picker.currentFont().family(), self.font_size_spin.value()))
                self.font_delegate.theme = selected_theme
                self.font_delegate.point_size = self.font_size_spin.value()
                style_combo_popup(self.font_picker, selected_theme, family, size)
                style_support_button(self.support_button, selected_theme)
                self.font_picker.view().doItemsLayout()
                self.font_picker.view().viewport().update()
            finally:
                self.updating_preview = False

        self.font_picker.currentFontChanged.connect(preview_font)
        self.font_size_spin.valueChanged.connect(preview_font)
        self.theme_picker.currentIndexChanged.connect(preview_font)
        preview_font()


class AddFieldDialog(QDialog):
    """Dialog for queuing one or more new typed attributes to add to the layer."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Add fields")
        self.setStyleSheet(parent.styleSheet())
        colors = THEMES[parent.theme]
        layout = dialog_body(self)
        self.resize(640, 480)
        self.queued = []
        layout.addLayout(section_title("New field")[0])
        form = _form()
        self.name = QLineEdit()
        self.name.setPlaceholderText("Field name")
        self.field_type = QComboBox()
        for label, value in (("Text", QMetaType.Type.QString), ("Whole number (32-bit)", QMetaType.Type.Int),
                             ("Whole number (64-bit)", QMetaType.Type.LongLong), ("Decimal number", QMetaType.Type.Double),
                             ("Date", QMetaType.Type.QDate), ("True / False", QMetaType.Type.Bool)):
            self.field_type.addItem(label, value)
        self.length = QSpinBox()
        self.length.setRange(0, 255)
        self.length.setSpecialValueText("Default")
        self.precision = QSpinBox()
        self.precision.setRange(0, 30)
        for spin in (self.length, self.precision):
            spin.setMinimumWidth(96)
        add = QPushButton("Add to list")
        add.setIcon(toolbar_icon("plus", colors["text"]))
        add.setToolTip("Queue this field and enter another one")
        add.clicked.connect(self.add_to_list)
        sizes = QHBoxLayout()
        sizes.setSpacing(12)
        sizes.addWidget(self.length)
        sizes.addWidget(soft_label("Decimal precision"))
        sizes.addWidget(self.precision)
        sizes.addStretch(1)
        sizes.addWidget(add)
        form_row(form, "Name", self.name)
        form_row(form, "Type", self.field_type)
        form_row(form, "Length", sizes)
        layout.addLayout(form)
        divider = QFrame()
        divider.setObjectName("divider")
        divider.setFixedHeight(1)
        layout.addWidget(divider)
        heading, self.field_count = section_title("Fields list")
        for label, icon, action in (("Move field up", "up", lambda: self.move_selected(-1)),
                                    ("Move field down", "down", lambda: self.move_selected(1)),
                                    ("Remove selected field", "trash", self.remove_selected)):
            button = IconButton(label)
            button.setIcon(toolbar_icon(icon, colors["text_soft"]))
            button.setIconSize(QSize(16, 16))
            button.clicked.connect(action)
            heading.addWidget(button)
        layout.addLayout(heading)
        self.fields_list = QTableWidget(0, 4)
        self.fields_list.setHorizontalHeaderLabels(["Name", "Type", "Length", "Precision"])
        self.fields_list.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.fields_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.fields_list.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.fields_list.setShowGrid(False)
        self.fields_list.verticalHeader().hide()
        header = self.fields_list.horizontalHeader()
        header.setHighlightSections(False)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.fields_list, 1)
        self.field_type.currentIndexChanged.connect(self.update_type)
        self.update_type()
        self.update_count()
        buttons, _primary = _ok_cancel(self, "Add Fields")
        dialog_footer(self, buttons, soft_label("Each field starts empty. Save edits to commit.", wrap=True))

    def update_count(self):
        count = len(self.queued)
        self.field_count.setText("{} field{}".format(count, "" if count == 1 else "s") if count else
                                 "Empty. Add several fields at once, or just the one above.")

    def current_spec(self):
        return (self.name.text().strip(), self.field_type.currentData(),
                self.length.value() if self.length.isEnabled() else 0,
                self.precision.value() if self.precision.isEnabled() else 0)

    def field_specs(self):
        current = self.current_spec()
        return self.queued + ([current] if current[0] else [])

    def add_to_list(self):
        spec = self.current_spec()
        if not spec[0]:
            self.name.setFocus()
            return
        self.queued.append(spec)
        row = self.fields_list.rowCount()
        self.fields_list.insertRow(row)
        for col, text in enumerate((spec[0], self.field_type.currentText(), str(spec[2]) if spec[2] else "Default", str(spec[3]))):
            self.fields_list.setItem(row, col, QTableWidgetItem(text))
        self.update_count()
        self.name.clear()
        self.name.setFocus()

    def remove_selected(self):
        row = self.fields_list.currentRow()
        if row >= 0:
            self.queued.pop(row)
            self.fields_list.removeRow(row)
            self.update_count()

    def move_selected(self, direction):
        row = self.fields_list.currentRow()
        target = row + direction
        if row < 0 or target < 0 or target >= len(self.queued):
            return
        self.queued[row], self.queued[target] = self.queued[target], self.queued[row]
        for column in range(self.fields_list.columnCount()):
            first = self.fields_list.takeItem(row, column)
            second = self.fields_list.takeItem(target, column)
            self.fields_list.setItem(row, column, second)
            self.fields_list.setItem(target, column, first)
        self.fields_list.selectRow(target)

    def update_type(self):
        kind = self.field_type.currentData()
        self.length.setEnabled(kind in (QMetaType.Type.QString, QMetaType.Type.Int, QMetaType.Type.LongLong, QMetaType.Type.Double))
        self.precision.setEnabled(kind == QMetaType.Type.Double)


class DeleteFieldsDialog(QDialog):
    """Dialog for selecting deletable layer attributes."""

    def __init__(self, parent, names):
        super().__init__(parent)
        self.setWindowTitle("Delete fields")
        self.setStyleSheet(parent.styleSheet())
        self.resize(300, 340)
        layout = dialog_body(self)
        layout.addWidget(soft_label("Check the fields you want to delete.", wrap=True))
        self.list = ClickableCheckList()
        self.list.setItemDelegate(CheckListDelegate(self.list, parent.theme))
        for name in names:
            item = QListWidgetItem(name, self.list)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
        layout.addWidget(self.list, 1)
        buttons, _primary = _ok_cancel(self, "Continue")
        dialog_footer(self, buttons)

    def selected_names(self):
        return [self.list.item(i).text() for i in range(self.list.count())
                if self.list.item(i).checkState() == Qt.CheckState.Checked]


class BulkEditDialog(QDialog):
    """Choose a field and value and review the changes in a single window."""

    def __init__(self, parent, layer, field_names, fids):
        super().__init__(parent)
        self.setWindowTitle("Bulk edit")
        self.setStyleSheet(parent.styleSheet())
        self.resize(480, 350)
        self.layer = layer
        self.fids = fids
        request = QgsFeatureRequest().setFilterFids(fids)
        request.setFlags(QgsFeatureRequest.Flag.NoGeometry)
        iterator = layer.getFeatures(request)
        try:
            self.features = {feature.id(): feature for feature in iterator}
        finally:
            iterator.close()
        self.value = None
        self.original_values = {}
        layout = dialog_body(self)
        layout.addLayout(section_title("{:,} selected row{}".format(len(fids), "" if len(fids) == 1 else "s"),
                                       "on this page")[0])
        form = _form()
        self.field = QComboBox()
        self.field.addItems(field_names)
        self.input = QLineEdit()
        self.input.setPlaceholderText("Enter a value")
        self.input.setToolTip("Spaces at the start and end of text are kept")
        self.set_null = QCheckBox("Set NULL")
        self.set_null.toggled.connect(lambda checked: self.input.setEnabled(not checked))
        form_row(form, "Column", self.field)
        form_row(form, "New value", _beside(self.input, self.set_null))
        layout.addLayout(form)
        layout.addLayout(section_title("Preview", _preview_detail(len(fids)))[0])
        self.preview = ChangesTable(["Feature", "Before", "After"], parent.theme)
        layout.addWidget(self.preview, 1)
        self.hint = soft_label(UNDO_HINT, wrap=True)
        buttons, self.apply_button = _ok_cancel(self, "Apply changes")
        dialog_footer(self, buttons, self.hint)
        self.field.currentIndexChanged.connect(self.update_preview)
        self.input.textChanged.connect(self.update_preview)
        self.set_null.toggled.connect(self.update_preview)
        self.update_preview()

    def update_preview(self):
        index = self.layer.fields().indexFromName(self.field.currentText())
        try:
            if index < 0:
                raise ValueError("The selected field is no longer available.")
            value = convert_attribute(self.layer.fields()[index], None if self.set_null.isChecked() else self.input.text())
            if len(self.features) != len(self.fids):
                raise ValueError("Some selected features are no longer available.")
            self.value = value
            self.original_values = {fid: self.features[fid][index] for fid in self.fids}

            self.preview.set_rows([(fid, _display(self.original_values[fid]), _display(value))
                                   for fid in self.fids[:10]])
            set_hint(self.hint, UNDO_HINT)
            self.apply_button.setEnabled(True)
        except (ValueError, OverflowError) as exc:
            self.preview.clear_rows()
            set_hint(self.hint, "Invalid value: {}".format(exc), error=True)
            self.apply_button.setEnabled(False)


class FindReplaceDialog(QDialog):
    """Background-previewed find and replace dialog for writable text columns."""

    def __init__(self, parent, layer, names):
        super().__init__(parent)
        self.setWindowTitle("Find and replace")
        self.setStyleSheet(parent.styleSheet())
        self.resize(560, 480)
        self.layer = layer
        self.task = None
        self.suggestion_task = None
        self.preview_result = None
        layout = dialog_body(self)
        form = _form()
        self.find = QLineEdit()
        self.find.setToolTip("Suggestions come from up to 2,000 features in the selected scope.")
        self.suggestion_model = QStringListModel(self)
        self.completer = QCompleter(self.suggestion_model, self.find)
        self.completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self.find.setCompleter(self.completer)
        self.replacement = QLineEdit()
        self.field = QComboBox()
        self.field.addItem("All writable text columns", None)
        for name in names:
            self.field.addItem(name, name)
        self.scope = QComboBox()
        self.scope.addItem("Filtered results", "filtered")
        self.scope.addItem("Entire layer", "layer")
        if parent.selected_fids():
            self.scope.addItem("Selected rows", "selected")
        self.case = QCheckBox("Match case")
        form_row(form, "Find", self.find)
        form_row(form, "Replace with", self.replacement)
        form_row(form, "Columns", self.field)
        form_row(form, "Search in", _beside(self.scope, self.case))
        layout.addLayout(form)
        heading, self.preview_detail = section_title("Preview")
        self.preview_button = QPushButton("Refresh")
        self.preview_button.setObjectName("quiet")
        self.preview_button.setAutoDefault(False)
        self.preview_button.setToolTip("Find the matches again")
        colors = THEMES[parent.theme]
        self.preview_button.setIcon(toolbar_icon("refresh", colors["text_soft"], colors["dis_text"]))
        self.preview_button.clicked.connect(self.start_preview)
        heading.addWidget(self.preview_button)
        layout.addLayout(heading)
        self.preview = ChangesTable(["Feature", "Column", "Before", "After"], parent.theme,
                                    "Matches appear here before anything changes.")
        layout.addWidget(self.preview, 1)
        self.notice = soft_label(UNDO_HINT, wrap=True)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.apply_button = buttons.addButton("Replace all", QDialogButtonBox.ButtonRole.AcceptRole)
        self.apply_button.setObjectName("primary")
        self.apply_button.setEnabled(False)
        self.apply_button.clicked.connect(self.apply_preview)
        buttons.rejected.connect(self.reject)
        dialog_footer(self, buttons, self.notice)
        self.preview_timer = QTimer(self)
        self.preview_timer.setSingleShot(True)
        self.preview_timer.setInterval(350)
        self.preview_timer.timeout.connect(self.start_preview)
        self.suggestion_timer = QTimer(self)
        self.suggestion_timer.setSingleShot(True)
        self.suggestion_timer.setInterval(300)
        self.suggestion_timer.timeout.connect(self.update_suggestions)
        self.find.textChanged.connect(self.schedule_preview)
        self.replacement.textChanged.connect(self.schedule_preview)
        self.field.currentIndexChanged.connect(self.schedule_preview)
        self.scope.currentIndexChanged.connect(self.schedule_preview)
        self.case.toggled.connect(self.schedule_preview)
        self.find.textChanged.connect(self.schedule_suggestions)
        self.field.currentIndexChanged.connect(self.schedule_suggestions)
        self.scope.currentIndexChanged.connect(self.schedule_suggestions)
        self.case.toggled.connect(self.schedule_suggestions)

    def schedule_preview(self, *args):
        self.invalidate_preview()
        if self.find.text():
            self.notice.setText("Updating preview…")
            self.preview_timer.start()
        else:
            self.notice.setText("Enter text to find.")

    def schedule_suggestions(self, *args):
        self.completer.setCaseSensitivity(Qt.CaseSensitivity.CaseSensitive if self.case.isChecked()
                                          else Qt.CaseSensitivity.CaseInsensitive)
        self.suggestion_timer.stop()
        if self.suggestion_task is not None:
            self.suggestion_task.cancel()
            self.suggestion_task = None
        self.suggestion_model.setStringList([])
        if self.find.text():
            self.suggestion_timer.start()

    def update_suggestions(self):
        parent = self.parent()
        if parent.closing or parent.current_layer() != self.layer or not self.layer.isValid():
            return
        names = ([self.field.currentData()] if self.field.currentData() else
                 [self.field.itemData(i) for i in range(1, self.field.count())])
        columns = [self.layer.fields().indexFromName(name) for name in names]
        if any(index < 0 for index in columns):
            return
        scope = self.scope.currentData()
        if scope == "filtered" and parent.result_ids is None:
            return
        ids = (None if scope == "layer" else tuple(parent.selected_fids()) if scope == "selected"
               else tuple(parent.result_ids))
        selected = set(ids) if scope == "selected" else None
        needle, version = self.find.text(), parent.query_version

        def finished(exception, result=None):
            if self.suggestion_task is not task:
                return
            self.suggestion_task = None
            if (exception or result is None or parent.closing or parent.current_layer() != self.layer
                    or parent.query_version != version or self.find.text() != needle
                    or (selected is not None and set(parent.selected_fids()) != selected)):
                return
            self.suggestion_model.setStringList(result)
            if result and self.find.hasFocus() and self.isVisible():
                self.completer.complete()

        try:
            task = QgsTask.fromFunction("QuickTable: find suggestions", replace_suggestions,
                                        source=QgsVectorLayerFeatureSource(self.layer), ids=ids,
                                        columns=columns, needle=needle, case_sensitive=self.case.isChecked(),
                                        on_finished=finished)
            task.setDependentLayers([self.layer])
            self.suggestion_task = task
            QgsApplication.taskManager().addTask(task)
        except Exception:
            self.suggestion_task = None

    def invalidate_preview(self, *args):
        self.preview_timer.stop()
        if self.task is not None:
            self.task.cancel()
            self.task = None
        self.preview_result = None
        self.apply_button.setEnabled(False)
        self.preview_button.setEnabled(True)
        self.preview_detail.clear()
        self.preview.clear_rows()

    def reject(self):
        self.invalidate_preview()
        self.suggestion_timer.stop()
        if self.suggestion_task is not None:
            self.suggestion_task.cancel()
            self.suggestion_task = None
        super().reject()

    def start_preview(self):
        self.invalidate_preview()
        parent = self.parent()
        if not self.find.text():
            self.notice.setText("Enter text to find.")
            return
        if parent.current_layer() != self.layer or not self.layer.isValid() or not self.layer.isEditable():
            self.notice.setText("The layer or edit mode changed.")
            return
        names = ([self.field.currentData()] if self.field.currentData() else
                 [self.field.itemData(i) for i in range(1, self.field.count())])
        columns = [self.layer.fields().indexFromName(name) for name in names]
        if any(index < 0 for index in columns):
            self.notice.setText("A column is no longer available.")
            return
        column_names = {index: name for index, name in zip(columns, names)}
        scope = self.scope.currentData()
        if scope == "filtered" and parent.result_ids is None:
            self.notice.setText("Wait for filtered results.")
            return
        ids = (None if scope == "layer" else tuple(parent.selected_fids()) if scope == "selected"
               else tuple(parent.result_ids))
        version = parent.query_version
        selected = set(parent.selected_fids()) if scope == "selected" else None
        self.notice.setText("Preparing preview…")
        self.preview_button.setEnabled(False)

        def finished(exception, result=None):
            if self.task is not task:
                return
            self.task = None
            self.preview_button.setEnabled(True)
            if parent.closing or parent.current_layer() != self.layer or parent.query_version != version:
                self.notice.setText("The layer or results changed. Preview again.")
                return
            if exception or result is None:
                self.notice.setText("Preview failed: {}".format(exception) if exception else "Preview canceled.")
                return
            originals, changes = result
            if not changes:
                self.notice.setText("No matching values found.")
                return
            rows = [(fid, column_names.get(column, str(column)), str(originals[fid][column])[:100], str(value)[:100])
                    for fid, values in changes.items() for column, value in values.items()]
            count = len(rows)
            self.preview.set_rows(rows[:20])
            self.preview_detail.setText("{:,} cell{} in {:,} feature{} will change{}".format(
                count, "" if count == 1 else "s", len(changes), "" if len(changes) == 1 else "s",
                ". Showing 20." if count > 20 else ""))
            self.notice.setText(UNDO_HINT)
            self.preview_result = (originals, changes, names, scope, version, selected)
            self.apply_button.setEnabled(True)

        try:
            task = QgsTask.fromFunction("QuickTable: preview replacements", replace_columns_snapshot,
                     source=QgsVectorLayerFeatureSource(self.layer), ids=ids, columns=columns,
                     needle=self.find.text(), replacement=self.replacement.text(), case_sensitive=self.case.isChecked(),
                     on_finished=finished)
            task.setDependentLayers([self.layer])
            self.task = task
            QgsApplication.taskManager().addTask(task)
        except Exception as exc:
            self.task = None
            self.preview_button.setEnabled(True)
            self.notice.setText("Preview failed: {}".format(exc))

    def apply_preview(self):
        if self.preview_result is None:
            return
        originals, changes, names, scope, version, selected = self.preview_result
        parent = self.parent()
        if (parent.current_layer() != self.layer or parent.query_version != version
                or (scope == "selected" and set(parent.selected_fids()) != selected)):
            self.invalidate_preview()
            self.notice.setText("The layer or selection changed. Preview again.")
            return
        if parent.apply_multi_replacements(self.layer, names, originals, changes, scope == "layer"):
            self.suggestion_timer.stop()
            if self.suggestion_task is not None:
                self.suggestion_task.cancel()
                self.suggestion_task = None
            self.accept()
        else:
            self.invalidate_preview()
            self.notice.setText(parent.status.text())


class AutofillDialog(QDialog):
    """Dialog for filling selected rows or the current page with values or sequences."""

    def __init__(self, parent, field_names, selected_count, page_count):
        super().__init__(parent)
        self.setWindowTitle("Autofill")
        self.setStyleSheet(parent.styleSheet())
        self.resize(420, 330)
        layout = dialog_body(self)
        form = _form()
        self.scope = QComboBox()
        self.scope.addItem("Selected rows on this page ({})".format(selected_count), "selected")
        self.scope.addItem("Entire column on this page ({})".format(page_count), "page")
        if not selected_count:
            self.scope.setCurrentIndex(1)
        self.field = QComboBox()
        self.field.addItems(field_names)
        self.mode = QComboBox()
        self.mode.addItem("Same value", "same")
        self.mode.addItem("Number sequence", "sequence")
        self.mode.addItem("Repeat values", "repeat")
        self.mode.addItem("Set NULL", "null")
        self.values = QPlainTextEdit()
        dark_palette(self.values, parent.theme)
        palette = self.values.palette()
        palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(THEMES[parent.theme]["muted"]))
        self.values.setPalette(palette)
        self.step = QLineEdit("1")
        self.step.setPlaceholderText("e.g. 1")
        form_row(form, "Column", self.field)
        form_row(form, "Fill", self.scope)
        form_row(form, "Pattern", self.mode)
        self.values_label = form_row(form, "Value", self.values)
        self.step_label = form_row(form, "Step", self.step)
        layout.addLayout(form)
        self.hint = soft_label(wrap=True)
        layout.addWidget(self.hint)
        layout.addStretch(1)
        buttons, _primary = _ok_cancel(self, "Preview…")
        dialog_footer(self, buttons)
        self.mode.currentIndexChanged.connect(self.update_mode)
        self.update_mode()

    def update_mode(self):
        mode = self.mode.currentData()
        self.values.ensurePolished()
        lines = 2 if mode == "repeat" else 1
        self.values.setFixedHeight(max(72 if mode == "repeat" else 32,
                                       lines * self.values.fontMetrics().lineSpacing() + 20))
        self.values_label.setText({"sequence": "Start at", "repeat": "Values"}.get(mode, "Value"))
        self.step.setVisible(mode == "sequence")
        self.step_label.setVisible(mode == "sequence")
        self.values.setEnabled(mode != "null")
        self.hint.setText("Values follow the current table order. " + {
            "null": "Every target value becomes NULL.",
            "same": "Empty text and spaces are kept.",
            "sequence": "Number sequences work on numeric fields only.",
            "repeat": "Enter one value per line; they repeat in order."}[mode])
        self.layout().activate()
        if self.height() < self.sizeHint().height():
            self.resize(self.width(), self.sizeHint().height())
        self.values.setPlaceholderText({"null": "", "same": "e.g. Residential", "sequence": "e.g. 1",
                                        "repeat": "e.g. Residential\nCommercial"}[mode])


class CalculateDialog(QDialog):
    """Evaluate a QGIS expression for a writable column with automatic preview."""

    def __init__(self, parent, layer, field_names, scope_fids):
        super().__init__(parent)
        self.setWindowTitle("Calculate field")
        self.setStyleSheet(parent.styleSheet())
        self.resize(540, 440)
        self.layer = layer
        self.scope_fids = scope_fids
        self.preview_originals = {}
        layout = dialog_body(self)
        form = _form()
        self.field = QComboBox()
        self.field.addItems(field_names)
        self.scope = QComboBox()
        if scope_fids.get("selected"):
            self.scope.addItem("Selected rows on this page ({})".format(len(scope_fids["selected"])), "selected")
        self.scope.addItem("Current page ({})".format(len(scope_fids.get("page") or ())), "page")
        if scope_fids.get("filtered"):
            self.scope.addItem("All filtered results ({})".format(len(scope_fids["filtered"])), "filtered")
        self.insert_field = QComboBox()
        self.insert_field.addItems(layer.fields().names())
        self.insert_button = QPushButton("Insert field")
        self.insert_button.setAutoDefault(False)
        self.insert_button.clicked.connect(self.insert_selected_field)
        self.expression = QPlainTextEdit()
        self.expression.setObjectName("expression")
        self.expression.setFixedHeight(72)
        self.expression.setPlaceholderText('e.g. upper("name") or "value" * 2')
        dark_palette(self.expression, parent.theme)
        form_row(form, "Target column", self.field)
        form_row(form, "Scope", self.scope)
        form_row(form, "Fields", _beside(self.insert_field, self.insert_button))
        form_row(form, "Expression", self.expression)
        layout.addLayout(form)
        heading, self.preview_detail = section_title("Preview")
        layout.addLayout(heading)
        self.preview = ChangesTable(["Feature", "Before", "After"], parent.theme,
                                    "Enter a QGIS expression to preview changes.")
        layout.addWidget(self.preview, 1)
        self.hint = soft_label(UNDO_HINT, wrap=True)
        buttons, self.apply_button = _ok_cancel(self, "Apply")
        self.apply_button.setEnabled(False)
        dialog_footer(self, buttons, self.hint)
        self.preview_timer = QTimer(self)
        self.preview_timer.setSingleShot(True)
        self.preview_timer.setInterval(200)
        self.preview_timer.timeout.connect(self.update_preview)
        self.field.currentIndexChanged.connect(self.schedule_preview)
        self.scope.currentIndexChanged.connect(self.schedule_preview)
        self.expression.textChanged.connect(self.schedule_preview)

    def insert_selected_field(self):
        name = self.insert_field.currentText()
        if name:
            self.expression.insertPlainText(QgsExpression.quotedColumnRef(name))
            self.expression.setFocus()

    def schedule_preview(self, *args):
        self.apply_button.setEnabled(False)
        self.preview_timer.start()

    def update_preview(self):
        self.preview_timer.stop()
        self.preview_originals = {}
        text = self.expression.toPlainText().strip()
        if not text:
            self.preview.clear_rows()
            self.preview_detail.clear()
            set_hint(self.hint, UNDO_HINT)
            self.apply_button.setEnabled(False)
            return
        index = self.layer.fields().indexFromName(self.field.currentText())
        fids = list((self.scope_fids.get(self.scope.currentData()) or ())[:10])
        total = len(self.scope_fids.get(self.scope.currentData()) or ())
        if index < 0 or not fids:
            self.preview.clear_rows()
            set_hint(self.hint, "No target rows or field available.", error=True)
            self.apply_button.setEnabled(False)
            return
        try:
            features, values = evaluate_expression_values(self.layer, index, text, fids)
        except (ValueError, OverflowError) as exc:
            self.preview.clear_rows()
            set_hint(self.hint, "Expression error: {}".format(exc), error=True)
            self.apply_button.setEnabled(False)
            return
        self.preview_originals = {fid: features[fid][index] for fid in fids}

        self.preview.set_rows([(fid, _display(self.preview_originals[fid]), _display(values[fid])) for fid in fids])
        self.preview_detail.setText(_preview_detail(total))
        set_hint(self.hint, UNDO_HINT)
        self.apply_button.setEnabled(True)
