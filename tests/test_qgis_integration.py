"""Run using QGIS's Python environment; skipped under plain Python."""

import importlib
import os
import pathlib
import sys
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from priority_checks import PriorityChecks
from provider_checks import ProviderChecks

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from qgis.core import (QgsApplication, QgsExpression, QgsFeature, QgsField, QgsGeometry,
                           QgsProject, QgsFeatureRequest, QgsVectorLayer, QgsVectorLayerFeatureSource)
    from qgis.PyQt.QtCore import Qt, QMetaType, QSettings, QLocale, QPoint, QPointF, QDate, QTimer
    from qgis.PyQt.QtGui import QFont, QFontDatabase, QFontMetrics, QWheelEvent
    from qgis.PyQt.QtTest import QTest
    from qgis.PyQt.QtWidgets import QComboBox, QLineEdit, QAbstractItemView, QDialog
except ImportError:
    QgsApplication = None


@unittest.skipIf(QgsApplication is None, "Requires QGIS Python environment")
class QgisIntegrationTests(PriorityChecks, ProviderChecks, unittest.TestCase):
    def test_date_editor_preserves_dates_before_qt_default_minimum(self):
        from qgis.PyQt.QtWidgets import QStyleOptionViewItem

        layer = QgsVectorLayer('None?field=day:date', 'historical dates', 'memory')
        dates = [QDate(1, 1, 1), QDate(1600, 1, 1), QDate(1752, 9, 13),
                 QDate(2026, 11, 12), QDate(9999, 12, 31)]
        for date in dates:
            feature = QgsFeature(layer.fields())
            feature.setAttributes([date])
            layer.dataProvider().addFeatures([feature])
        dialog = self.create_dialog(layer)
        dialog.edit_cb.setChecked(True)
        delegate = dialog.table.itemDelegateForColumn(0)
        for row, date in enumerate(dates):
            with self.subTest(date=date.toString(Qt.DateFormat.ISODate)):
                fid = dialog.row_fid(row)
                index = dialog.table.model().index(row, 0)
                editor = delegate.createEditor(dialog.table, QStyleOptionViewItem(), index)
                try:
                    delegate.setEditorData(editor, index)
                    delegate.setModelData(editor, dialog.table.model(), index)
                    self.assertEqual(layer.getFeature(fid)[0], date)
                finally:
                    editor.deleteLater()

    def test_removing_previewed_layer_cleans_up_without_deleted_object_access(self):
        from qgis.PyQt import sip

        layer, ids = self.make_preview_lots()
        dialog = self.create_dialog(layer)
        dialog.show()
        dialog.btn_nearby.setChecked(True)
        layer.selectByIds([ids['first']])
        panel = self.wait_for_lot_preview(dialog, [ids['first']], [ids['second']])
        errors = []
        with patch.object(sys, 'excepthook', side_effect=lambda *args: errors.append(args)):
            QgsProject.instance().removeMapLayer(layer.id())
            QgsApplication.processEvents()
        self.assertEqual(errors, [], [str(error[1]) for error in errors])
        self.assertIsNone(dialog.nearby_preview_dialog)
        if not sip.isdeleted(panel):
            self.assertIsNone(panel.parent())
            self.assertFalse(panel.isVisible())
        self.assertIsNone(dialog.current_layer())
        self.assertEqual(dialog.table.rowCount(), 0)

    def test_selected_lot_automatically_previews_touching_lots_without_filtering_table(self):
        layer = QgsVectorLayer('Polygon?crs=EPSG:3857&field=name:string', 'lots', 'memory')
        for name, x in (('origin', 0), ('touching', 1), ('far', 20)):
            feature = QgsFeature(layer.fields())
            feature.setAttributes([name])
            feature.setGeometry(QgsGeometry.fromWkt(
                'POLYGON (({0} 0,{1} 0,{1} 1,{0} 1,{0} 0))'.format(x, x + 1)))
            layer.dataProvider().addFeatures([feature])
        ids = {f['name']: f.id() for f in layer.getFeatures()}
        dialog = self.create_dialog(layer)
        dialog.show()
        dialog.btn_nearby.setChecked(True)
        layer.selectByIds([ids['origin']])
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            QgsApplication.processEvents()
            if dialog.nearby_preview_dialog is not None:
                break
            time.sleep(0.01)
        self.assertIsNotNone(dialog.nearby_preview_dialog)
        self.assertEqual(set(dialog.nearby_origin_ids), {ids['origin']})
        self.assertEqual(set(dialog.nearby_match_ids), {ids['touching']})
        self.assertEqual(set(dialog.result_ids), set(ids.values()))
        self.assertEqual(set(layer.selectedFeatureIds()), {ids['origin']})

    def test_nearby_preview_snapshot_is_bounded_and_cancellable(self):
        layer = QgsVectorLayer('Point?crs=EPSG:3857', 'preview', 'memory')
        for x in range(4):
            feature = QgsFeature(layer.fields())
            feature.setGeometry(QgsGeometry.fromWkt('POINT ({} 0)'.format(x)))
            layer.dataProvider().addFeatures([feature])
        ids = [f.id() for f in layer.getFeatures()]
        source = QgsVectorLayerFeatureSource(layer)
        task = SimpleNamespace(isCanceled=lambda: False)
        result = self.plugin.collect_nearby_preview(task, source, ids[:1], ids[1:], 1, 2)
        self.assertEqual(set(result['selected']), {ids[0]})
        self.assertEqual(len(result['nearby']), 2)
        self.assertTrue(result['truncated'])
        self.assertIsNone(self.plugin.collect_nearby_preview(
            SimpleNamespace(isCanceled=lambda: True), source, ids[:1], ids[1:], 1, 2))

    def test_nearby_preview_renders_point_and_polygon_without_changing_selection(self):
        for geometry_type, wkts in (
                ('Point', ['POINT (0 0)', 'POINT (1 1)']),
                ('LineString', ['LINESTRING (0 0, 1 1)', 'LINESTRING (1 1, 2 2)']),
                ('Polygon', ['POLYGON ((0 0,1 0,1 1,0 1,0 0))',
                             'POLYGON ((1 0,2 0,2 1,1 1,1 0))'])):
            with self.subTest(geometry_type=geometry_type):
                layer = QgsVectorLayer(geometry_type + '?crs=EPSG:3857', 'preview', 'memory')
                for wkt in wkts:
                    feature = QgsFeature(layer.fields())
                    feature.setGeometry(QgsGeometry.fromWkt(wkt))
                    layer.dataProvider().addFeatures([feature])
                ids = [f.id() for f in layer.getFeatures()]
                layer.selectByIds([ids[0]])
                parent = self.create_dialog(layer)
                snapshot = self.plugin.collect_nearby_preview(SimpleNamespace(isCanceled=lambda: False),
                    QgsVectorLayerFeatureSource(layer), ids[:1], ids[1:])
                preview = self.plugin.NearbyPreviewPanel(parent, layer, snapshot, 1)
                self.addCleanup(preview.deleteLater)
                preview.show()
                QgsApplication.processEvents()
                self.assertGreater(preview.selected_band.numberOfVertices(), 0)
                self.assertGreater(preview.nearby_band.numberOfVertices(), 0)
                self.assertFalse(preview.canvas.extent().isEmpty())
                self.assertEqual(set(layer.selectedFeatureIds()), {ids[0]})
                preview.close()

    def test_nearby_preview_extent_handles_single_point_at_large_coordinates(self):
        layer = QgsVectorLayer('Point?crs=EPSG:3857', 'preview', 'memory')
        feature = QgsFeature(layer.fields())
        feature.setGeometry(QgsGeometry.fromWkt('POINT (10000000 10000000)'))
        layer.dataProvider().addFeatures([feature])
        fid = next(layer.getFeatures()).id()
        parent = self.create_dialog(layer)
        snapshot = self.plugin.collect_nearby_preview(SimpleNamespace(isCanceled=lambda: False),
            QgsVectorLayerFeatureSource(layer), [fid], [])
        preview = self.plugin.NearbyPreviewPanel(parent, layer, snapshot, 0)
        self.addCleanup(preview.deleteLater)
        self.assertFalse(preview.canvas.extent().isEmpty())
        self.assertTrue(preview.canvas.extent().contains(feature.geometry().asPoint()))

    def test_multi_column_replace_validates_final_combined_values(self):
        from qgis.core import QgsFieldConstraints
        layer = QgsVectorLayer('None?field=first:string&field=second:string', 'constraints', 'memory')
        feature = QgsFeature(layer.fields())
        feature.setAttributes(['cat', 'cat'])
        layer.dataProvider().addFeatures([feature])
        layer.setConstraintExpression(0, '"first" = "second"', 'Fields must match')
        layer.setFieldConstraint(0, QgsFieldConstraints.Constraint.ConstraintExpression,
                                 QgsFieldConstraints.ConstraintStrength.ConstraintStrengthHard)
        self.assertTrue(layer.startEditing())
        dialog = self.create_dialog(layer)
        fid = next(layer.getFeatures()).id()
        originals = {fid: {0: 'cat', 1: 'cat'}}
        changes = {fid: {0: 'dog', 1: 'dog'}}
        self.assertTrue(dialog.apply_multi_replacements(layer, ['first', 'second'], originals, changes))
        self.assertEqual(layer.getFeature(fid).attributes(), ['dog', 'dog'])
        layer.undoStack().undo()
        self.assertEqual(layer.getFeature(fid).attributes(), ['cat', 'cat'])

    def test_find_suggestions_match_replacement_unicode_semantics(self):
        layer = QgsVectorLayer('None?field=first:string', 'suggestions', 'memory')
        for value in ['Straße', 'STRASSE']:
            feature = QgsFeature(layer.fields())
            feature.setAttributes([value])
            layer.dataProvider().addFeatures([feature])
        source = QgsVectorLayerFeatureSource(layer)
        task = SimpleNamespace(isCanceled=lambda: False)
        suggestions = self.plugin.replace_suggestions(task, source, None, [0], 'ss')
        self.assertEqual(suggestions, ['STRASSE'])
        sensitive = self.plugin.replace_suggestions(task, source, None, [0], 'SS', True)
        self.assertEqual(sensitive, ['STRASSE'])
        self.assertEqual(self.plugin.replace_suggestions(task, source, None, [0], 'ss', True), [])

    def test_multi_column_replace_rolls_back_final_constraint_failure(self):
        from qgis.core import QgsFieldConstraints
        layer = self.make_layer(3)
        layer.setFieldConstraint(0, QgsFieldConstraints.Constraint.ConstraintUnique,
                                 QgsFieldConstraints.ConstraintStrength.ConstraintStrengthHard)
        self.assertTrue(layer.startEditing())
        dialog = self.create_dialog(layer)
        originals = {f.id(): {0: f['name']} for f in layer.getFeatures()}
        changes = {fid: {0: 'duplicate'} for fid in originals}
        self.assertFalse(dialog.apply_multi_replacements(layer, ['name'], originals, changes))
        self.assertEqual({f.id(): {0: f['name']} for f in layer.getFeatures()}, originals)
        self.assertFalse(layer.undoStack().canUndo())

    def test_null_cells_have_lower_opacity_in_both_themes(self):
        from qgis.core import NULL
        from qgis.PyQt.QtGui import QPalette
        from qgis.PyQt.QtWidgets import QStyleOptionViewItem
        layer = self.make_layer(2)
        features = list(layer.getFeatures())
        layer.dataProvider().changeAttributeValues({features[0].id(): {0: NULL}})
        dialog = self.create_dialog(layer)
        for theme in ('light', 'dark'):
            dialog.theme = theme
            dialog.apply_theme()
            delegate = dialog.table.itemDelegateForColumn(0)
            options = []
            for row in (0, 1):
                option = QStyleOptionViewItem()
                option.palette = dialog.table.palette()
                delegate.initStyleOption(option, dialog.table.model().index(row, 0))
                options.append(option)
            self.assertEqual(options[0].text, 'NULL')
            for role in (QPalette.ColorRole.Text, QPalette.ColorRole.HighlightedText):
                self.assertLess(options[0].palette.color(role).alpha(), options[1].palette.color(role).alpha())

    def test_find_replace_button_follows_layer_edit_mode(self):
        layer = self.make_layer(2)
        dialog = self.create_dialog(layer)
        self.assertFalse(dialog.btn_replace.isEnabled())
        dialog.edit_cb.setChecked(True)
        self.assertTrue(layer.isEditable())
        self.assertTrue(dialog.btn_replace.isEnabled())
        self.assertTrue(layer.rollBack())
        dialog.update_delete_button()
        self.assertFalse(dialog.btn_replace.isEnabled())

    def test_find_replace_automatically_previews_and_suggests_matching_values(self):
        layer = self.make_layer(3)
        self.assertTrue(layer.startEditing())
        parent = self.create_dialog(layer)
        editor = self.plugin.FindReplaceDialog(parent, layer, ['name'])
        self.addCleanup(editor.reject)
        editor.find.setText('1')
        editor.replacement.setText('changed')
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            QgsApplication.processEvents()
            if editor.apply_button.isEnabled() and editor.find.completer().model().rowCount():
                break
            time.sleep(0.01)
        self.assertTrue(editor.apply_button.isEnabled(), editor.notice.text())
        model = editor.find.completer().model()
        self.assertIn('1', [model.index(i, 0).data() for i in range(model.rowCount())])
        self.assertIn('changed', editor.preview.summary())

    def test_find_suggestions_respect_scope_columns_and_cancellation(self):
        layer = QgsVectorLayer('None?field=first:string&field=second:string', 'suggestions', 'memory')
        for values in [('alpha', 'not shown'), ('alpine', 'also alpha')]:
            feature = QgsFeature(layer.fields())
            feature.setAttributes(list(values))
            layer.dataProvider().addFeatures([feature])
        features = list(layer.getFeatures())
        source = QgsVectorLayerFeatureSource(layer)
        task = SimpleNamespace(isCanceled=lambda: False)
        suggestions = self.plugin.replace_suggestions(task, source, [features[0].id()], [0], 'alp')
        self.assertEqual(suggestions, ['alpha'])
        self.assertIsNone(self.plugin.replace_suggestions(SimpleNamespace(isCanceled=lambda: True),
                                                           source, None, [0], 'alp'))

    def test_replace_snapshot_searches_all_columns_and_entire_layer(self):
        layer = QgsVectorLayer('None?field=first:string&field=second:string', 'replace', 'memory')
        for values in [('cat', 'CAT'), ('no', 'cat')]:
            feature = QgsFeature(layer.fields())
            feature.setAttributes(list(values))
            layer.dataProvider().addFeatures([feature])
        result = self.plugin.replace_columns_snapshot(SimpleNamespace(isCanceled=lambda: False),
                    QgsVectorLayerFeatureSource(layer), None, [0, 1], 'cat', 'dog', False)
        self.assertEqual(len(result[0]), 2)
        self.assertEqual(sorted(len(v) for v in result[1].values()), [1, 2])
        self.assertEqual(sorted(v for values in result[1].values() for v in values.values()),
                         ['dog', 'dog', 'dog'])

    def test_find_replace_dialog_has_all_columns_and_entire_layer(self):
        layer = self.make_layer(2)
        self.assertTrue(layer.startEditing())
        parent = self.create_dialog(layer)
        editor = self.plugin.FindReplaceDialog(parent, layer, ['name'])
        self.addCleanup(editor.deleteLater)
        self.assertIn('All writable text columns', [editor.field.itemText(i) for i in range(editor.field.count())])
        self.assertIn('Entire layer', [editor.scope.itemText(i) for i in range(editor.scope.count())])
        self.assertFalse(editor.apply_button.isEnabled())

    def test_replace_all_columns_entire_layer_undoes_as_one_command(self):
        layer = QgsVectorLayer('None?field=first:string&field=second:string', 'replace', 'memory')
        for values in [('cat', 'CAT'), ('no', 'cat')]:
            feature = QgsFeature(layer.fields())
            feature.setAttributes(list(values))
            layer.dataProvider().addFeatures([feature])
        self.assertTrue(layer.startEditing())
        parent = self.create_dialog(layer)
        editor = self.plugin.FindReplaceDialog(parent, layer, ['first', 'second'])
        self.addCleanup(editor.deleteLater)
        editor.scope.setCurrentIndex(editor.scope.findData('layer'))
        editor.find.setText('cat')
        editor.replacement.setText('dog')
        editor.start_preview()
        deadline = time.monotonic() + 10
        while editor.task is not None and time.monotonic() < deadline:
            QgsApplication.processEvents()
            time.sleep(0.01)
        self.assertTrue(editor.apply_button.isEnabled(), editor.notice.text())
        editor.apply_preview()
        self.assertEqual([(f['first'], f['second']) for f in layer.getFeatures()],
                         [('dog', 'dog'), ('no', 'dog')])
        layer.undoStack().undo()
        self.assertEqual([(f['first'], f['second']) for f in layer.getFeatures()],
                         [('cat', 'CAT'), ('no', 'cat')])

    def test_find_replace_complete_flow_on_filtered_results_and_undo(self):
        layer = self.make_layer(3)
        self.assertTrue(layer.startEditing())
        dialog = self.create_dialog(layer)
        def interact(editor):
            editor.find.setText('1')
            editor.replacement.setText('changed')
            editor.start_preview()
            deadline = time.monotonic() + 10
            while editor.task is not None and time.monotonic() < deadline:
                QgsApplication.processEvents()
                time.sleep(0.01)
            self.assertTrue(editor.apply_button.isEnabled(), editor.notice.text())
            editor.apply_preview()
            return QDialog.DialogCode.Accepted
        with patch.object(self.plugin.FindReplaceDialog, 'exec', interact):
            dialog.find_replace()
        self.assertEqual([f['name'] for f in layer.getFeatures()], ['0', 'changed', '2'])
        layer.undoStack().undo()
        self.assertEqual([f['name'] for f in layer.getFeatures()], ['0', '1', '2'])

    def test_find_replace_applies_one_undo_command_and_rejects_stale_values(self):
        layer = self.make_layer(3)
        self.assertTrue(layer.startEditing())
        dialog = self.create_dialog(layer)
        features = list(layer.getFeatures())
        originals = {f.id(): f["name"] for f in features}
        changes = {features[0].id(): "changed"}
        self.assertTrue(dialog.apply_replacements(layer, "name", originals, changes))
        self.assertEqual(layer.getFeature(features[0].id())["name"], "changed")
        layer.undoStack().undo()
        self.assertEqual(layer.getFeature(features[0].id())["name"], originals[features[0].id()])
        layer.changeAttributeValue(features[1].id(), 0, "other")
        self.assertFalse(dialog.apply_replacements(layer, "name", originals, changes))
        self.assertEqual(layer.getFeature(features[0].id())["name"], originals[features[0].id()])

    def test_find_replace_constraint_failure_rolls_back_all_changes(self):
        from qgis.core import QgsFieldConstraints
        layer = self.make_layer(3)
        layer.setFieldConstraint(0, QgsFieldConstraints.Constraint.ConstraintUnique,
                                 QgsFieldConstraints.ConstraintStrength.ConstraintStrengthHard)
        self.assertTrue(layer.startEditing())
        dialog = self.create_dialog(layer)
        originals = {f.id(): f["name"] for f in layer.getFeatures()}
        changes = {fid: "duplicate" for fid in originals}
        self.assertFalse(dialog.apply_replacements(layer, "name", originals, changes))
        self.assertEqual({f.id(): f["name"] for f in layer.getFeatures()}, originals)
        self.assertFalse(layer.undoStack().canUndo())

    def test_replace_snapshot_preserves_null_and_detects_all_changes(self):
        from qgis.core import NULL
        layer = self.make_layer(3)
        features = list(layer.getFeatures())
        layer.dataProvider().changeAttributeValues({features[0].id(): {0: "Cat cat"},
                                                    features[1].id(): {0: NULL}})
        result = self.plugin.replace_feature_snapshot(SimpleNamespace(isCanceled=lambda: False),
                    QgsVectorLayerFeatureSource(layer), [f.id() for f in features], 0, "cat", "dog", False)
        self.assertEqual(result[1], {features[0].id(): "dog dog"})
        self.assertEqual(len(result[0]), 3)

    def test_saved_view_restores_sort_and_hidden_columns(self):
        layer = self.make_layer(3)
        layer.dataProvider().addAttributes([QgsField("other", QMetaType.Type.QString)])
        layer.updateFields()
        dialog = self.create_dialog(layer)
        saved = {"View": {"search": "", "filters": [],
                          "hidden_columns": ["name"], "sort_field": "name", "sort_descending": True}}
        QSettings().setValue(dialog.saved_filters_key(), __import__("json").dumps(saved))
        dialog.load_saved_filter("View")
        self.wait_for_results(dialog)
        self.assertEqual(dialog.sort_field, "name")
        self.assertEqual(dialog.sort_order, Qt.SortOrder.DescendingOrder)
        self.assertTrue(dialog.table.isColumnHidden(dialog.fields.index("name")))

    def test_saved_view_warns_if_removed_advanced_filter_was_present(self):
        dialog = self.create_dialog(self.make_layer(3))
        saved = {"View": {"search": "", "filters": [], "advanced": {
            "operator": "OR", "children": [{"field": "name", "operator": "Equals", "value": "0"}]}}}
        QSettings().setValue(dialog.saved_filters_key(), __import__("json").dumps(saved))
        with patch.object(self.plugin.QMessageBox, "information") as warning:
            dialog.load_saved_filter("View")
        self.assertIn("advanced", warning.call_args.args[2].lower())

    @classmethod
    def setUpClass(cls):
        cls.owns_app = QgsApplication.instance() is None
        if cls.owns_app:
            cls.app = QgsApplication([], False)
            cls.app.initQgis()
        root = pathlib.Path(__file__).resolve().parents[1]
        sys.path.insert(0, str(root.parent))
        cls.plugin = importlib.import_module(root.name + ".quicktable.layer_filter")

    @classmethod
    def tearDownClass(cls):
        if cls.owns_app:
            cls.app.exitQgis()

    def test_field_types_keep_filter_and_edit_semantics(self):
        types = QMetaType.Type
        cases = ((types.Int, "integer"), (types.UInt, "integer"),
                 (types.LongLong, "integer"), (types.ULongLong, "integer"),
                 (types.Double, "number"), (types.Bool, "boolean"),
                 (types.QDate, "date"), (types.QDateTime, "datetime"),
                 (types.QTime, "time"), (types.QString, "text"))
        for field_type, expected in cases:
            with self.subTest(field_type=field_type):
                self.assertEqual(self.plugin.field_kind(QgsField("value", field_type)), expected)
        convert = self.plugin.FinderDialog.convert
        self.assertEqual(convert(QgsField("value", types.QString), " 001 "), " 001 ")
        self.assertEqual(convert(QgsField("value", types.LongLong), "9007199254740993"), 9007199254740993)
        self.assertEqual(convert(QgsField("value", types.Double), "1.25"), 1.25)
        self.assertIs(convert(QgsField("value", types.Bool), "false"), False)
        self.assertEqual(convert(QgsField("value", types.QDate), "2026-11-08"), QDate(2026, 11, 8))

    def test_settings_exec_accept_and_reject_preserve_save_behavior(self):
        settings = QSettings()
        for key in ("fontFamily", "fontSize", "theme", "pinned"):
            full_key = "LayerFilter/" + key
            if settings.contains(full_key):
                self.addCleanup(settings.setValue, full_key, settings.value(full_key))
            else:
                self.addCleanup(settings.remove, full_key)
        finder = self.create_dialog(self.make_layer(1))
        original_size = finder.font_size
        chosen_size = 10 if original_size != 10 else 11
        original_dialog = self.plugin.SettingsDialog
        for accept in (False, True):
            def create_settings(*args, accept=accept, **kwargs):
                dialog = original_dialog(*args, **kwargs)
                dialog.font_size_spin.setValue(chosen_size)
                QTimer.singleShot(0, dialog.accept if accept else dialog.reject)
                return dialog

            with patch.object(self.plugin, "SettingsDialog", side_effect=create_settings):
                finder.show_settings()
            self.assertEqual(finder.font_size, chosen_size if accept else original_size)

    def test_plugin_connects_shutdown_handler_only_when_creating_dialog(self):
        dialog = Mock()
        dialog.current_layer.return_value = object()
        dialog.isVisible.return_value = True
        dialog.isMinimized.return_value = False
        app = Mock()
        plugin = self.plugin.QuickFilter(Mock())
        with patch.object(self.plugin, "FinderDialog", return_value=dialog), \
             patch.object(self.plugin.QgsApplication, "instance", return_value=app):
            plugin.show()
            plugin.show()
        app.aboutToQuit.connect.assert_called_once_with(dialog.close)

    def test_plugin_does_not_silently_hide_shutdown_connection_failure(self):
        app = Mock()
        app.aboutToQuit.connect.side_effect = RuntimeError("shutdown signal unavailable")
        plugin = self.plugin.QuickFilter(Mock())
        with patch.object(self.plugin, "FinderDialog", return_value=Mock()), \
             patch.object(self.plugin.QgsApplication, "instance", return_value=app):
            with self.assertRaisesRegex(RuntimeError, "shutdown signal unavailable"):
                plugin.show()

    def test_plugin_icons_and_theme_asset_paths(self):
        import configparser
        from qgis.PyQt.QtSvg import QSvgRenderer

        root = pathlib.Path(__file__).resolve().parents[1]
        metadata = configparser.ConfigParser()
        metadata.read(root / "metadata.txt", encoding="utf-8")
        self.assertEqual(metadata["general"]["icon"], "icons/icon.png")
        self.assertTrue((root / metadata["general"]["icon"]).is_file())
        self.assertFalse(self.plugin.plugin_icon().isNull())
        for theme in ("light", "dark"):
            urls = self.plugin._fill("@down_url|@up_url|@check_url", theme).split("|")
            for kind, url in zip(("down", "up", "check"), urls):
                self.assertEqual(pathlib.Path(url), root / "icons" / (kind + "_" + theme + ".svg"))
                self.assertTrue(QSvgRenderer(url).isValid(), url)

    def combo(self, text):
        combo = QComboBox()
        combo.setEditable(True)
        combo.addItem(self.plugin.ALL_VALUES)
        combo.setEditText(text)
        return combo

    def test_refresh_retains_partial_and_removed_values(self):
        for text in ("Al", "Deleted value", ""):
            with self.subTest(text=text):
                combo = self.combo(self.plugin.ALL_VALUES)
                self.plugin.FinderDialog.restore_value(combo, text)
                self.assertEqual(combo.currentText(), text)
                self.assertFalse(combo.signalsBlocked())

    def test_search_escapes_literal_backslashes_quotes_and_newlines(self):
        for text in (r"C:\new\tax", "O'Brien", "line\nbreak"):
            with self.subTest(text=text):
                field = QComboBox()
                field.addItem("name")
                value = self.combo(text)
                operator = QComboBox()
                operator.addItem("Contains")
                finder = SimpleNamespace(fields=["name"], filter_rows=[SimpleNamespace(field=field, operator=operator, upper=QLineEdit())],
                                         current_layer=lambda: None)
                expression = self.plugin.FinderDialog.part_expr(finder, field, value)
                query = QgsExpression(expression)
                self.assertFalse(query.hasParserError(), query.parserErrorString())
                self.assertIn(QgsExpression.quotedString(text), expression)

    def test_global_search_quotes_the_pattern(self):
        edit = QLineEdit()
        edit.setText(r"C:\new\O'Brien")
        finder = SimpleNamespace(fields=["name"], edit=edit, selected_scope_ids=None, filter_rows=[SimpleNamespace(field=None, value=None)],
                                 part_expr=lambda *args: None)
        expression = self.plugin.FinderDialog.build_expr(finder)
        self.assertFalse(QgsExpression(expression).hasParserError())
        self.assertIn(QgsExpression.quotedString(edit.text()), expression)

    def test_integer_fields_keep_large_exact_values(self):
        field = QgsField("id", QMetaType.Type.LongLong, "numeric")
        self.assertEqual(self.plugin.FinderDialog.convert(field, "9007199254740993"), 9007199254740993)

    def test_double_field_rejects_precision_loss(self):
        field = QgsField("value", QMetaType.Type.Double, "numeric")
        with self.assertRaisesRegex(ValueError, "precision"):
            self.plugin.FinderDialog.convert(field, "9007199254740993")

    def make_layer(self, count):
        layer = QgsVectorLayer("None?field=name:string", "test", "memory")
        features = []
        for i in range(count):
            feature = QgsFeature(layer.fields())
            feature.setAttributes([str(i)])
            features.append(feature)
        self.assertTrue(layer.dataProvider().addFeatures(features)[0])
        return layer

    def test_suggestions_are_bounded(self):
        layer = self.make_layer(self.plugin.MAX_VALUE_FEATURES + 10)
        values, truncated = self.plugin.collect_values(
            SimpleNamespace(isCanceled=lambda: False), QgsVectorLayerFeatureSource(layer), 0, None)
        self.assertEqual(len(values), self.plugin.MAX_VALUE_FEATURES)
        self.assertTrue(truncated)

    def test_canceled_suggestions_are_not_returned(self):
        layer = self.make_layer(2)
        result = self.plugin.collect_values(
            SimpleNamespace(isCanceled=lambda: True), QgsVectorLayerFeatureSource(layer), 0, None)
        self.assertIsNone(result)

    def test_dependent_suggestions_respect_first_filter(self):
        layer = self.make_layer(10)
        values, truncated = self.plugin.collect_values(
            SimpleNamespace(isCanceled=lambda: False), QgsVectorLayerFeatureSource(layer), 0, '"name" = \'3\'')
        self.assertEqual(values, {"3": "3"})
        self.assertFalse(truncated)

    def test_late_suggestions_cannot_overwrite_newer_query_or_typed_text(self):
        layer = self.make_layer(2)
        field = QComboBox()
        field.addItem("name")
        value = self.combo("Al")
        tasks = []

        def make_task(description, function, **kwargs):
            task = SimpleNamespace(canceled=False, callback=kwargs["on_finished"])
            task.cancel = lambda: setattr(task, "canceled", True)
            task.setDependentLayers = lambda layers: None
            tasks.append(task)
            return task

        dialog = SimpleNamespace(
            value_tasks={}, value_versions={}, closing=False, current_layer=lambda: layer,
            restore_value=self.plugin.FinderDialog.restore_value,
            natural_key=self.plugin.FinderDialog.natural_key,
            value1=None, update_second_filter=lambda: None, schedule_search=lambda: None)
        with patch.object(self.plugin, "QgsTask", SimpleNamespace(fromFunction=make_task)), \
             patch.object(self.plugin, "QgsApplication", SimpleNamespace(
                 taskManager=lambda: SimpleNamespace(addTask=lambda task: None))):
            self.plugin.FinderDialog.fill_values(dialog, field, value, None)
            self.plugin.FinderDialog.fill_values(dialog, field, value, None)
        value.setEditText("Al")
        self.assertTrue(tasks[0].canceled)
        tasks[0].callback(None, ({"stale": "stale"}, False))
        self.assertEqual(value.findText("stale"), -1)
        self.assertIs(dialog.value_tasks[value], tasks[1])
        tasks[1].callback(None, ({"Alpha": "Alpha"}, False))
        self.assertEqual(value.currentText(), "Al")
        self.assertGreater(value.findText("Alpha"), 0)
        self.assertFalse(value.signalsBlocked())

    def test_suggestions_are_ignored_after_shutdown(self):
        layer = self.make_layer(1)
        field = QComboBox()
        field.addItem("name")
        value = self.combo("Al")
        callbacks = []

        def make_task(description, function, **kwargs):
            callbacks.append(kwargs["on_finished"])
            return SimpleNamespace(setDependentLayers=lambda layers: None)

        dialog = SimpleNamespace(value_tasks={}, value_versions={}, closing=False,
                                 current_layer=lambda: layer)
        with patch.object(self.plugin, "QgsTask", SimpleNamespace(fromFunction=make_task)), \
             patch.object(self.plugin, "QgsApplication", SimpleNamespace(
                 taskManager=lambda: SimpleNamespace(addTask=lambda task: None))):
            self.plugin.FinderDialog.fill_values(dialog, field, value, None)
        dialog.closing = True
        callbacks[0](None, ({"late": "late"}, False))
        self.assertEqual(value.findText("late"), -1)

    def create_dialog(self, layer):
        QgsProject.instance().addMapLayer(layer)
        self.addCleanup(QgsProject.instance().removeMapLayer, layer.id())
        signal = SimpleNamespace(connect=lambda slot: None, disconnect=lambda slot: None)
        canvas = SimpleNamespace(zoomToSelected=lambda layer: None,
                                 flashFeatureIds=lambda layer, ids: None)
        iface = SimpleNamespace(currentLayerChanged=signal, activeLayer=lambda: layer,
                                mapCanvas=lambda: canvas)
        dialog = self.plugin.FinderDialog(iface)
        self.addCleanup(dialog.shutdown)
        dialog.refresh()
        self.wait_for_results(dialog)
        return dialog

    def wait_for_results(self, dialog):
        deadline = time.monotonic() + 10
        while dialog.query_task is not None and time.monotonic() < deadline:
            QgsApplication.processEvents()
            time.sleep(0.01)
        self.assertIsNotNone(dialog.result_ids, dialog.status.text())

    def test_sort_orders_all_results_before_paging(self):
        layer = QgsVectorLayer("None?field=number:integer", "sorting", "memory")
        for number in reversed(range(130)):
            feature = QgsFeature(layer.fields())
            feature.setAttributes([number])
            layer.dataProvider().addFeatures([feature])
        dialog = self.create_dialog(layer)
        dialog.page_size.setCurrentIndex(dialog.page_size.findData(100))
        dialog.open_field_filter("number")
        dialog.sort_filter_column(dialog.filter_rows[0], Qt.SortOrder.AscendingOrder)
        self.wait_for_results(dialog)
        self.assertEqual([int(dialog.table.item(i, 0).text()) for i in range(100)], list(range(100)))
        dialog.change_page(1)
        self.assertEqual([int(dialog.table.item(i, 0).text()) for i in range(30)], list(range(100, 130)))
        self.assertTrue(dialog.table.verticalHeader().isVisibleTo(dialog.table))
        self.assertEqual(dialog.table.verticalHeaderItem(0).text(), "101")
        self.assertEqual(dialog.table.verticalHeaderItem(29).text(), "130")

    def test_header_sort_and_filter_have_separate_click_targets(self):
        from qgis.PyQt.QtCore import QPoint
        from qgis.PyQt.QtTest import QTest
        dialog = self.create_dialog(self.make_layer(3))
        dialog.show()
        QgsApplication.processEvents()
        header = dialog.table.horizontalHeader()
        x = header.sectionViewportPosition(0) + min(40, header.sectionSize(0) // 2)
        QTest.mouseClick(header.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(x, header.height() // 4))
        self.wait_for_results(dialog)
        self.assertEqual(dialog.sort_field, "name")
        self.assertEqual(dialog.sort_order, Qt.SortOrder.AscendingOrder)
        QTest.mouseClick(header.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(x, header.height() // 4))
        self.wait_for_results(dialog)
        self.assertEqual(dialog.sort_order, Qt.SortOrder.DescendingOrder)
        QTest.mouseClick(header.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(x, 3 * header.height() // 4))
        self.assertEqual(len(dialog.filter_rows), 1)
        row = dialog.filter_rows[0]
        self.assertTrue(row.widget.isVisible())
        row.value.set_selected_values(["1"])
        dialog.update_filter_rows_layout()
        self.assertIn("1", header.filter_labels[0])
        row.widget.hide()

    def test_toolbar_can_be_collapsed_and_preference_is_remembered(self):
        settings = QSettings()
        key = "LayerFilter/toolbarVisible"
        old = settings.value(key, "true")
        self.addCleanup(settings.setValue, key, old)
        settings.setValue(key, True)
        dialog = self.create_dialog(self.make_layer(2))
        dialog.show()
        QgsApplication.processEvents()
        self.assertEqual(dialog.windowTitle(), "QuickTable")
        self.assertTrue(dialog.selection_tools.isVisible())
        dialog.btn_toolbar.click()
        self.assertFalse(dialog.selection_tools.isVisible())
        self.assertFalse(dialog.edit_tools.isVisible())
        self.assertTrue(dialog.layer.isVisible())
        self.assertTrue(dialog.edit.isVisible())
        self.assertTrue(dialog.btn_settings.isVisible())
        reopened = self.plugin.FinderDialog(dialog.iface)
        self.addCleanup(reopened.shutdown)
        self.assertFalse(reopened.btn_toolbar.isChecked())
        reopened.btn_toolbar.click()
        self.assertTrue(reopened.btn_toolbar.isChecked())

    def test_filter_row_is_visibly_painted_in_both_themes(self):
        dialog = self.create_dialog(self.make_layer(3))
        dialog.show()
        header = dialog.table.horizontalHeader()
        for theme in ("light", "dark"):
            dialog.theme = theme
            dialog.apply_theme()
            QgsApplication.processEvents()
            image = header.viewport().grab().toImage()
            width = min(header.sectionSize(0), image.width())
            pixels = [image.pixelColor(x, y) for x in range(8, max(9, width - 20))
                      for y in range(header.height() // 2 + 5, header.height() - 5)]
            if theme == "light":
                visible_text = sum(1 for c in pixels if max(c.red(), c.green(), c.blue()) < 180)
            else:
                visible_text = sum(1 for c in pixels if min(c.red(), c.green(), c.blue()) > 110)
            self.assertGreater(visible_text, 5, "Filter control text is not painted in " + theme)

    def test_selection_scope_tracks_live_qgis_selection(self):
        layer = self.make_layer(4)
        dialog = self.create_dialog(layer)
        ids = [feature.id() for feature in layer.getFeatures()]
        layer.selectByIds(ids[:2])
        dialog.scope_combo.setCurrentIndex(dialog.scope_combo.findData("selected"))
        self.wait_for_results(dialog)
        self.assertEqual(set(dialog.result_ids), set(ids[:2]))
        layer.selectByIds(ids[2:])
        deadline = time.monotonic() + 10
        while (dialog.selection_filter_timer.isActive() or dialog.query_task is not None) and time.monotonic() < deadline:
            QgsApplication.processEvents()
            time.sleep(0.01)
        self.wait_for_results(dialog)
        self.assertEqual(set(dialog.result_ids), set(ids[2:]))
        layer.removeSelection()
        dialog.selection_filter_timer.stop()
        dialog.run_search()
        self.wait_for_results(dialog)
        self.assertEqual(dialog.result_ids, ())
        dialog.scope_combo.setCurrentIndex(dialog.scope_combo.findData("all"))
        self.wait_for_results(dialog)
        self.assertEqual(len(dialog.result_ids), 4)

    def test_clear_filters_resets_scopes_but_keeps_map_selection(self):
        layer = self.make_layer(4)
        dialog = self.create_dialog(layer)
        ids = dialog.all_fids()
        layer.selectByIds([ids[1]])
        dialog.open_field_filter("name")
        row = dialog.filter_rows[0]
        row.widget.hide()
        row.value.set_selected_values(["1"])
        dialog.edit.setText("1")
        dialog.scope_combo.setCurrentIndex(dialog.scope_combo.findData("selected"))
        self.wait_for_results(dialog)
        dialog.btn_clear_filters.click()
        self.wait_for_results(dialog)
        self.assertEqual(dialog.edit.text(), "")
        self.assertEqual(dialog.filter_rows, [])
        self.assertEqual(dialog.current_scope(), "all")
        self.assertIsNone(dialog.selected_scope_ids)
        self.assertEqual(len(dialog.result_ids), 4)
        self.assertEqual(set(layer.selectedFeatureIds()), {ids[1]})

    def test_nearby_touching_and_distance_search(self):
        layer = QgsVectorLayer("Polygon?crs=EPSG:3857&field=name:string", "parcels", "memory")
        for name, x in (("origin", 0), ("touching", 1), ("near", 2.5), ("far", 10)):
            feature = QgsFeature(layer.fields())
            feature.setAttributes([name])
            feature.setGeometry(QgsGeometry.fromWkt(
                "POLYGON (({0} 0, {1} 0, {1} 1, {0} 1, {0} 0))".format(x, x + 1)))
            layer.dataProvider().addFeatures([feature])
        features = {feature["name"]: feature.id() for feature in layer.getFeatures()}
        source = QgsVectorLayerFeatureSource(layer)
        task = SimpleNamespace(isCanceled=lambda: False)
        touching = self.plugin.collect_nearby(task, source, [features["origin"]], None)
        self.assertEqual(set(touching), {features["touching"]})
        nearby = self.plugin.collect_nearby(task, source, [features["origin"]], 1.5)
        self.assertEqual(set(nearby), {features["touching"], features["near"]})
        self.assertIsNone(self.plugin.collect_nearby(SimpleNamespace(isCanceled=lambda: True), source, [features["origin"]], 1))

    def make_preview_lots(self):
        layer = QgsVectorLayer('Polygon?crs=EPSG:3857&field=name:string', 'lots', 'memory')
        for name, x in (('first', 0), ('second', 1), ('far', 20)):
            feature = QgsFeature(layer.fields())
            feature.setAttributes([name])
            feature.setGeometry(QgsGeometry.fromWkt(
                'POLYGON (({0} 0,{1} 0,{1} 1,{0} 1,{0} 0))'.format(x, x + 1)))
            layer.dataProvider().addFeatures([feature])
        return layer, {f['name']: f.id() for f in layer.getFeatures()}

    def wait_for_lot_preview(self, dialog, selected, touching):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            QgsApplication.processEvents()
            if (isinstance(dialog.nearby_preview_dialog, self.plugin.NearbyPreviewPanel)
                    and not dialog.nearby_update_timer.isActive()
                    and dialog.nearby_task is None
                    and set(dialog.nearby_origin_ids or ()) == set(selected)
                    and set(dialog.nearby_match_ids or ()) == set(touching)):
                return dialog.nearby_preview_dialog
            time.sleep(0.01)
        def task_state(task):
            if task is None:
                return None
            try:
                return {'status': str(task.status()), 'canceled': task.isCanceled()}
            except RuntimeError:
                return 'deleted'

        layer = dialog.current_layer()
        manager = QgsApplication.taskManager()
        pool = manager.threadPool()
        tasks = []
        for task in manager.tasks():
            try:
                state = task_state(task)
                tasks.append({'description': task.description(),
                              'state': state})
            except RuntimeError:
                tasks.append({'description': 'deleted'})
        details = {
            'panel': type(dialog.nearby_preview_dialog).__name__,
            'enabled': dialog.nearby_enabled,
            'timer_active': dialog.nearby_update_timer.isActive(),
            'version': dialog.nearby_version,
            'nearby_task': task_state(dialog.nearby_task),
            'origins': dialog.nearby_origin_ids,
            'matches': dialog.nearby_match_ids,
            'map_selection': layer.selectedFeatureIds() if layer else None,
            'expected_origins': selected,
            'expected_matches': touching,
            'worker_count': pool.activeThreadCount(),
            'worker_limit': pool.maxThreadCount(),
            'manager_tasks': tasks,
        }
        self.fail('Automatic lot preview did not update: {} | {}'.format(dialog.status.text(), details))

    def test_lot_preview_follows_selection_and_preserves_table(self):
        layer, ids = self.make_preview_lots()
        dialog = self.create_dialog(layer)
        dialog.show()
        dialog.btn_nearby.setChecked(True)
        layer.selectByIds([ids['first']])
        self.wait_for_lot_preview(dialog, [ids['first']], [ids['second']])
        layer.selectByIds([ids['second']])
        self.wait_for_lot_preview(dialog, [ids['second']], [ids['first']])
        self.assertEqual(set(dialog.result_ids), set(ids.values()))

    def test_preview_prompts_without_selection_and_updates_after_selection(self):
        layer, ids = self.make_preview_lots()
        dialog = self.create_dialog(layer)
        dialog.show()
        dialog.btn_nearby.setChecked(True)
        deadline = time.monotonic() + 10
        while dialog.nearby_preview_dialog is None and time.monotonic() < deadline:
            QgsApplication.processEvents()
            time.sleep(0.01)
        panel = dialog.nearby_preview_dialog
        self.assertIsNotNone(panel)
        self.assertIn('Select a feature', panel.message.text())
        self.assertFalse(hasattr(panel, 'canvas'))
        self.assertEqual(set(dialog.result_ids), set(ids.values()))
        layer.selectByIds([ids['first']])
        panel = self.wait_for_lot_preview(dialog, [ids['first']], [ids['second']])
        self.assertEqual(panel.canvas.layers(), [])
        self.assertEqual(set(panel.snapshot['nearby']), {ids['second']})
        layer.removeSelection()
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            QgsApplication.processEvents()
            panel = dialog.nearby_preview_dialog
            if panel is not None and hasattr(panel, 'message') and 'Select a feature' in panel.message.text():
                break
            time.sleep(0.01)
        self.assertIsNotNone(panel)
        self.assertIn('Select a feature', panel.message.text())
        dialog.btn_nearby.setChecked(False)
        self.assertIsNone(dialog.nearby_preview_dialog)
        dialog.btn_nearby.setChecked(True)
        deadline = time.monotonic() + 10
        while dialog.nearby_preview_dialog is None and time.monotonic() < deadline:
            QgsApplication.processEvents()
            time.sleep(0.01)
        self.assertIn('Select a feature', dialog.nearby_preview_dialog.message.text())

    def test_lot_preview_click_selects_touching_feature(self):
        layer, ids = self.make_preview_lots()
        dialog = self.create_dialog(layer)
        dialog.show()
        dialog.btn_nearby.setChecked(True)
        layer.selectByIds([ids['first']])
        panel = self.wait_for_lot_preview(dialog, [ids['first']], [ids['second']])
        point = panel.canvas.getCoordinateTransform().transform(1.5, 0.5)
        QTest.mouseClick(panel.canvas.viewport(), Qt.MouseButton.LeftButton,
                         pos=QPoint(round(point.x()), round(point.y())))
        self.assertEqual(set(layer.selectedFeatureIds()), {ids['second']})
        self.wait_for_lot_preview(dialog, [ids['second']], [ids['first']])
        self.assertEqual(set(dialog.result_ids), set(ids.values()))

    def test_preview_click_moves_table_to_selected_feature_page(self):
        layer = QgsVectorLayer('Polygon?crs=EPSG:3857&field=name:string', 'lots', 'memory')
        for x in range(101):
            feature = QgsFeature(layer.fields())
            feature.setAttributes([str(x)])
            feature.setGeometry(QgsGeometry.fromWkt(
                'POLYGON (({0} 0,{1} 0,{1} 1,{0} 1,{0} 0))'.format(x, x + 1)))
            layer.dataProvider().addFeatures([feature])
        ids = [f.id() for f in layer.getFeatures()]
        dialog = self.create_dialog(layer)
        dialog.show()
        dialog.btn_nearby.setChecked(True)
        dialog.page_size.setCurrentIndex(dialog.page_size.findData(100))
        self.wait_for_results(dialog)
        layer.selectByIds([ids[99]])
        panel = self.wait_for_lot_preview(dialog, [ids[99]], [ids[98], ids[100]])
        point = panel.canvas.getCoordinateTransform().transform(100.5, 0.5)
        QTest.mouseClick(panel.canvas.viewport(), Qt.MouseButton.LeftButton,
                         pos=QPoint(round(point.x()), round(point.y())))
        self.assertEqual(set(layer.selectedFeatureIds()), {ids[100]})
        self.assertEqual(dialog.page, 1)
        self.assertEqual(dialog.row_fid(dialog.table.currentRow()), ids[100])
        self.assertEqual(set(dialog.selected_fids()), {ids[100]})

    def test_preview_click_respects_active_table_filter(self):
        layer, ids = self.make_preview_lots()
        dialog = self.create_dialog(layer)
        dialog.show()
        dialog.btn_nearby.setChecked(True)
        dialog.edit.setText('first')
        dialog.run_search()
        self.wait_for_results(dialog)
        layer.selectByIds([ids['first']])
        panel = self.wait_for_lot_preview(dialog, [ids['first']], [ids['second']])
        point = panel.canvas.getCoordinateTransform().transform(1.5, 0.5)
        QTest.mouseClick(panel.canvas.viewport(), Qt.MouseButton.LeftButton,
                         pos=QPoint(round(point.x()), round(point.y())))
        self.assertEqual(set(layer.selectedFeatureIds()), {ids['second']})
        self.assertEqual(set(dialog.result_ids), {ids['first']})
        self.assertIn('outside the current table filters', dialog.status.text())

    def test_preview_click_updates_selected_only_table(self):
        layer, ids = self.make_preview_lots()
        dialog = self.create_dialog(layer)
        dialog.show()
        dialog.btn_nearby.setChecked(True)
        layer.selectByIds([ids['first']])
        dialog.scope_combo.setCurrentIndex(dialog.scope_combo.findData("selected"))
        self.wait_for_results(dialog)
        panel = self.wait_for_lot_preview(dialog, [ids['first']], [ids['second']])
        point = panel.canvas.getCoordinateTransform().transform(1.5, 0.5)
        QTest.mouseClick(panel.canvas.viewport(), Qt.MouseButton.LeftButton,
                         pos=QPoint(round(point.x()), round(point.y())))
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            QgsApplication.processEvents()
            if dialog.result_ids is not None and set(dialog.result_ids) == {ids['second']}:
                break
            time.sleep(0.01)
        self.assertEqual(set(dialog.result_ids), {ids['second']})
        self.assertEqual(dialog.row_fid(dialog.table.currentRow()), ids['second'])

    def test_lot_preview_centers_new_selection_and_keeps_zoom_and_width(self):
        layer, ids = self.make_preview_lots()
        dialog = self.create_dialog(layer)
        dialog.show()
        dialog.btn_nearby.setChecked(True)
        layer.selectByIds([ids['first']])
        panel = self.wait_for_lot_preview(dialog, [ids['first']], [ids['second']])
        dialog.nearby_splitter.setSizes([500, 450])
        QgsApplication.processEvents()
        extent = panel.canvas.extent()
        extent.scale(0.7)
        panel.canvas.setExtent(extent)
        QgsApplication.processEvents()
        before = panel.canvas.extent()
        width = panel.width()
        layer.selectByIds([ids['second']])
        new_panel = self.wait_for_lot_preview(dialog, [ids['second']], [ids['first']])
        QgsApplication.processEvents()
        after = new_panel.canvas.extent()
        self.assertAlmostEqual(after.center().x(), 1.5, places=5)
        self.assertAlmostEqual(after.center().y(), 0.5, places=5)
        self.assertAlmostEqual(after.width(), before.width(), places=5)
        self.assertAlmostEqual(new_panel.width(), width, delta=2)
        self.assertEqual(dialog.btn_nearby.text(), 'Features Preview')

    def test_lot_preview_centers_multiple_selected_features(self):
        layer, ids = self.make_preview_lots()
        dialog = self.create_dialog(layer)
        dialog.show()
        dialog.btn_nearby.setChecked(True)
        layer.selectByIds([ids['first'], ids['far']])
        panel = self.wait_for_lot_preview(dialog, [ids['first'], ids['far']], [ids['second']])
        self.assertAlmostEqual(panel.canvas.extent().center().x(), 10.5, places=5)
        self.assertAlmostEqual(panel.canvas.extent().center().y(), 0.5, places=5)

    def test_lot_preview_labels_selected_feature_with_chosen_field(self):
        layer, ids = self.make_preview_lots()
        dialog = self.create_dialog(layer)
        dialog.show()
        dialog.btn_nearby.setChecked(True)
        layer.selectByIds([ids['first']])
        panel = self.wait_for_lot_preview(dialog, [ids['first']], [ids['second']])
        panel.label_field.setCurrentIndex(panel.label_field.findData('name'))
        self.assertEqual({fid: item.text for fid, item in panel.label_items.items()},
                         {ids['first']: 'first', ids['second']: 'second'})
        self.assertTrue(panel.label_items[ids['first']].selected)
        self.assertFalse(panel.label_items[ids['second']].selected)
        item = panel.label_items[ids['first']]
        previous_position = item.pos()
        extent = panel.canvas.extent()
        extent.scale(0.7)
        extent.setXMinimum(extent.xMinimum() + 0.3)
        extent.setXMaximum(extent.xMaximum() + 0.3)
        panel.canvas.setExtent(extent)
        QgsApplication.processEvents()
        self.assertNotEqual(item.pos(), previous_position)
        layer.selectByIds([ids['second']])
        panel = self.wait_for_lot_preview(dialog, [ids['second']], [ids['first']])
        self.assertEqual(panel.label_field.currentData(), 'name')
        self.assertEqual({fid: item.text for fid, item in panel.label_items.items()},
                         {ids['first']: 'first', ids['second']: 'second'})
        self.assertFalse(panel.label_items[ids['first']].selected)
        self.assertTrue(panel.label_items[ids['second']].selected)
        panel.label_field.setCurrentIndex(0)
        self.assertEqual(panel.label_items, {})

    def test_preview_label_follows_feature_angle_and_uses_text_halo(self):
        layer = QgsVectorLayer('Polygon?crs=EPSG:3857&field=name:string', 'lots', 'memory')
        feature = QgsFeature(layer.fields())
        feature.setAttributes(['diagonal lot'])
        feature.setGeometry(QgsGeometry.fromWkt('POLYGON ((0 0, 4 4, 3 5, -1 1, 0 0))'))
        layer.dataProvider().addFeatures([feature])
        fid = next(layer.getFeatures()).id()
        dialog = self.create_dialog(layer)
        dialog.show()
        dialog.btn_nearby.setChecked(True)
        layer.selectByIds([fid])
        panel = self.wait_for_lot_preview(dialog, [fid], [])
        panel.label_field.setCurrentIndex(panel.label_field.findData('name'))
        item = panel.label_items[fid]
        self.assertAlmostEqual(item.rotation(), -45, delta=1)
        self.assertFalse(item.text_path.isEmpty())
        from qgis.PyQt.QtGui import QColor, QImage, QPainter
        image = QImage(int(item.box.width()) + 2, int(item.box.height()) + 2, QImage.Format_ARGB32)
        image.fill(QColor('#dddddd'))
        painter = QPainter(image)
        item.paint(painter, None)
        painter.end()
        dark_pixels = sum(1 for x in range(image.width()) for y in range(image.height())
                          if max(image.pixelColor(x, y).red(), image.pixelColor(x, y).green(),
                                 image.pixelColor(x, y).blue()) < 150)
        reference = QImage(image.size(), QImage.Format_ARGB32)
        reference.fill(QColor('#dddddd'))
        painter = QPainter(reference)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillPath(item.text_path, QColor('#174d37'))
        painter.end()
        reference_dark = sum(1 for x in range(reference.width()) for y in range(reference.height())
                             if max(reference.pixelColor(x, y).red(), reference.pixelColor(x, y).green(),
                                    reference.pixelColor(x, y).blue()) < 150)
        self.assertGreater(dark_pixels, reference_dark * .8,
                           'Label text must remain visible inside its white buffer')

    def test_lot_preview_drag_pans_without_selecting(self):
        layer, ids = self.make_preview_lots()
        dialog = self.create_dialog(layer)
        dialog.show()
        dialog.btn_nearby.setChecked(True)
        layer.selectByIds([ids['first']])
        panel = self.wait_for_lot_preview(dialog, [ids['first']], [ids['second']])
        before = panel.canvas.extent().center()
        viewport = panel.canvas.viewport()
        start = viewport.rect().center()
        QTest.mousePress(viewport, Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseMove(viewport, start + QPoint(40, 20), delay=20)
        QTest.mouseRelease(viewport, Qt.MouseButton.LeftButton, pos=start + QPoint(40, 20))
        QgsApplication.processEvents()
        self.assertNotEqual(panel.canvas.extent().center(), before)
        self.assertEqual(set(layer.selectedFeatureIds()), {ids['first']})
        layer.removeSelection()
        self.assertIsNone(dialog.nearby_preview_dialog)
        self.assertEqual(set(dialog.result_ids), set(ids.values()))

    def test_lot_preview_wheel_zooms(self):
        layer, ids = self.make_preview_lots()
        dialog = self.create_dialog(layer)
        dialog.show()
        dialog.btn_nearby.setChecked(True)
        layer.selectByIds([ids['first']])
        panel = self.wait_for_lot_preview(dialog, [ids['first']], [ids['second']])
        viewport = panel.canvas.viewport()
        position = viewport.rect().center()
        before = panel.canvas.extent().width()
        event = QWheelEvent(QPointF(position), QPointF(viewport.mapToGlobal(position)),
                            QPoint(), QPoint(0, 120), Qt.MouseButton.NoButton,
                            Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
        QgsApplication.sendEvent(viewport, event)
        QgsApplication.processEvents()
        self.assertLess(panel.canvas.extent().width(), before)
        self.assertEqual(set(layer.selectedFeatureIds()), {ids['first']})

    def test_lot_preview_can_be_closed_and_reopened(self):
        layer, ids = self.make_preview_lots()
        dialog = self.create_dialog(layer)
        dialog.show()
        dialog.btn_nearby.setChecked(True)
        layer.selectByIds([ids['first']])
        panel = self.wait_for_lot_preview(dialog, [ids['first']], [ids['second']])
        panel.close_button.click()
        self.assertFalse(dialog.btn_nearby.isChecked())
        self.assertIsNone(dialog.nearby_preview_dialog)
        layer.selectByIds([ids['far']])
        deadline = time.monotonic() + 0.4
        while time.monotonic() < deadline:
            QgsApplication.processEvents()
            time.sleep(0.01)
        self.assertIsNone(dialog.nearby_preview_dialog)
        dialog.btn_nearby.setChecked(True)
        self.wait_for_lot_preview(dialog, [ids['far']], [])
        self.assertEqual(set(dialog.result_ids), set(ids.values()))

    def test_lot_preview_updates_after_geometry_changes(self):
        layer, ids = self.make_preview_lots()
        self.assertTrue(layer.startEditing())
        dialog = self.create_dialog(layer)
        dialog.show()
        dialog.btn_nearby.setChecked(True)
        layer.selectByIds([ids['first']])
        self.wait_for_lot_preview(dialog, [ids['first']], [ids['second']])
        self.assertTrue(layer.changeGeometry(ids['second'], QgsGeometry.fromWkt(
            'POLYGON ((5 0,6 0,6 1,5 1,5 0))')))
        self.wait_for_lot_preview(dialog, [ids['first']], [])

    def test_lot_preview_works_with_selected_only_filter(self):
        layer, ids = self.make_preview_lots()
        dialog = self.create_dialog(layer)
        dialog.show()
        dialog.btn_nearby.setChecked(True)
        layer.selectByIds([ids['first']])
        self.wait_for_lot_preview(dialog, [ids['first']], [ids['second']])
        dialog.scope_combo.setCurrentIndex(dialog.scope_combo.findData("selected"))
        self.wait_for_results(dialog)
        self.assertEqual(set(dialog.result_ids), {ids['first']})
        self.wait_for_lot_preview(dialog, [ids['first']], [ids['second']])
        dialog.clear_filters()
        self.wait_for_results(dialog)
        self.assertEqual(set(dialog.result_ids), set(ids.values()))
        self.assertEqual(set(layer.selectedFeatureIds()), {ids['first']})
        self.wait_for_lot_preview(dialog, [ids['first']], [ids['second']])

    def test_closing_pending_nearby_sidebar_ignores_late_preview(self):
        layer = QgsVectorLayer('Point?crs=EPSG:3857', 'nearby', 'memory')
        feature = QgsFeature(layer.fields())
        feature.setGeometry(QgsGeometry.fromWkt('POINT (0 0)'))
        layer.dataProvider().addFeatures([feature])
        fid = next(layer.getFeatures()).id()
        dialog = self.create_dialog(layer)
        layer.selectByIds([fid])
        snapshot = self.plugin.collect_nearby_preview(SimpleNamespace(isCanceled=lambda: False),
            QgsVectorLayerFeatureSource(layer), [fid], [])
        callbacks, canceled = [], []
        task = SimpleNamespace(setDependentLayers=lambda layers: None, cancel=lambda: canceled.append(True))
        def make_task(*args, **kwargs):
            callbacks.append(kwargs['on_finished'])
            return task
        with patch.object(self.plugin, 'QgsTask', SimpleNamespace(fromFunction=make_task)), \
             patch.object(self.plugin, 'QgsApplication', SimpleNamespace(
                 taskManager=lambda: SimpleNamespace(addTask=lambda value: None))):
            dialog.btn_nearby.setChecked(True)
            dialog.nearby_update_timer.stop()
            dialog.start_nearby_preview()
            dialog.hide_nearby_preview()
            callbacks[0](None, ((), False, snapshot))
        self.assertEqual(canceled, [True])
        self.assertIsNone(dialog.nearby_task)
        self.assertIsNone(dialog.nearby_preview_dialog)

    def test_cell_edit_cancels_in_flight_nearby_before_deferred_refresh(self):
        layer = self.make_layer(2)
        dialog = self.create_dialog(layer)
        dialog.edit_cb.setChecked(True)
        canceled = []
        dialog.nearby_task = SimpleNamespace(cancel=lambda: canceled.append(True))
        dialog.table.item(0, 0).setText('updated')
        self.assertEqual(canceled, [True])
        self.assertIsNone(dialog.nearby_task)

    def test_empty_multi_filter_keeps_headers_and_can_be_adjusted(self):
        layer = QgsVectorLayer("None?field=area:string&field=category:string", "filters", "memory")
        for values in (("A", "Residential"), ("B", "Commercial")):
            feature = QgsFeature(layer.fields())
            feature.setAttributes(list(values))
            layer.dataProvider().addFeatures([feature])
        dialog = self.create_dialog(layer)
        for first, second in (("area", "category"), ("category", "area")):
            with self.subTest(first=first):
                dialog.clear_filters()
                self.wait_for_results(dialog)
                for field, value in ((first, "A" if first == "area" else "Commercial"),
                                     (second, "A" if second == "area" else "Commercial")):
                    dialog.open_field_filter(field)
                    row = next(r for r in dialog.filter_rows if r.field.currentText() == field)
                    row.widget.hide()
                    row.value.set_selected_values([value])
                dialog.refresh_dependent_values()
                self.wait_for_results(dialog)
                self.assertEqual(dialog.result_ids, ())
                self.assertEqual(dialog.table.columnCount(), 2)
                self.assertIn("No matching records", dialog.status.text())
                self.assertNotIn("canceled", dialog.status.text().lower())
                dialog.remove_filter_row(next(r for r in dialog.filter_rows if r.field.currentText() == "category"))
                self.wait_for_results(dialog)
                self.assertEqual(len(dialog.result_ids), 1)

    def test_filter_suggestions_follow_all_other_fields_and_remove_stale_choices(self):
        layer = QgsVectorLayer("None?field=barangay:string&field=section:integer", "suggestions", "memory")
        for values in (("A", 1), ("A", 2), ("B", 4)):
            feature = QgsFeature(layer.fields())
            feature.setAttributes(list(values))
            layer.dataProvider().addFeatures([feature])
        dialog = self.create_dialog(layer)
        dialog.open_field_filter("section")
        section = dialog.filter_rows[0]
        section.widget.hide()
        dialog.open_field_filter("barangay")
        barangay = dialog.filter_rows[1]
        barangay.widget.hide()
        barangay.value.set_selected_values(["A"])
        dialog.refresh_dependent_values()
        # Closed filter popups defer value reloads until they are opened.
        self.assertIn(id(section), dialog._stale_value_rows)
        self.assertFalse(dialog.value_tasks)
        dialog.show_filter_popup(section)
        section.widget.hide()
        deadline = time.monotonic() + 10
        while dialog.value_tasks and time.monotonic() < deadline:
            QgsApplication.processEvents()
            time.sleep(0.01)
        self.assertFalse(dialog.value_tasks)
        section.choices.refresh_choices()
        self.assertIn("1", section.choices.items)
        self.assertIn("2", section.choices.items)
        self.assertNotIn("4", section.choices.items)
        barangay.value.set_selected_values(["B"])
        dialog.refresh_dependent_values()
        self.assertIn(id(section), dialog._stale_value_rows)
        self.assertFalse(dialog.value_tasks)
        dialog.show_filter_popup(section)
        section.widget.hide()
        deadline = time.monotonic() + 10
        while dialog.value_tasks and time.monotonic() < deadline:
            QgsApplication.processEvents()
            time.sleep(0.01)
        self.assertFalse(dialog.value_tasks)
        section.choices.refresh_choices()
        self.assertIn("4", section.choices.items)
        self.assertNotIn("1", section.choices.items)
        self.assertNotIn("2", section.choices.items)

    def test_edit_undo_redo_and_highlighting(self):
        layer = self.make_layer(1)
        dialog = self.create_dialog(layer)
        dialog.edit_cb.setChecked(True)
        fid = dialog.row_fid(0)
        dialog.table.item(0, 0).setText("changed")
        self.assertEqual(layer.getFeature(fid)[0], "changed")
        self.assertEqual(dialog.table.item(0, 0).toolTip(), "Unsaved attribute change")
        self.assertTrue(dialog.btn_undo.isEnabled())
        dialog.change_undo_stack(False)
        self.assertEqual(layer.getFeature(fid)[0], "0")
        dialog.change_undo_stack(True)
        self.assertEqual(layer.getFeature(fid)[0], "changed")

    def wait_for_edit_refresh(self, dialog):
        deadline = time.monotonic() + 10
        while (dialog.timer.isActive() or dialog.query_task is not None) and time.monotonic() < deadline:
            QgsApplication.processEvents()
            time.sleep(0.01)
        self.assertFalse(dialog.timer.isActive(), "Edit refresh did not finish")
        self.wait_for_results(dialog)

    def test_cell_edit_removes_nonmatching_result_with_statistics_off(self):
        layer = self.make_layer(3)
        dialog = self.create_dialog(layer)
        dialog.btn_statistics.setChecked(False)
        dialog.edit_cb.setChecked(True)
        dialog.edit.setText("0")
        dialog.run_search()
        self.wait_for_results(dialog)
        self.assertEqual(dialog.table.rowCount(), 1)
        fid = dialog.row_fid(0)

        dialog.table.item(0, 0).setText("no longer matches")
        self.wait_for_edit_refresh(dialog)
        self.assertEqual(layer.getFeature(fid)[0], "no longer matches")
        self.assertEqual(dialog.result_ids, ())
        self.assertEqual(dialog.table.rowCount(), 0)

        dialog.change_undo_stack(False)
        dialog.soft_refresh()
        self.wait_for_results(dialog)
        self.assertEqual(dialog.result_ids, (fid,))
        self.assertEqual(dialog.table.item(0, 0).text(), "0")

    def test_cell_edit_reorders_results_with_statistics_off(self):
        layer = QgsVectorLayer("None?field=number:integer", "edit sorting", "memory")
        for value in (1, 2, 3):
            feature = QgsFeature(layer.fields())
            feature.setAttributes([value])
            layer.dataProvider().addFeatures([feature])
        dialog = self.create_dialog(layer)
        dialog.btn_statistics.setChecked(False)
        dialog.edit_cb.setChecked(True)
        dialog.sort_header_column(0)
        self.wait_for_results(dialog)
        fid = dialog.row_fid(0)
        layer.selectByIds([fid])

        dialog.table.item(0, 0).setText("10")
        self.wait_for_edit_refresh(dialog)
        self.assertEqual([dialog.table.item(row, 0).text() for row in range(3)], ["2", "3", "10"])
        self.assertEqual(dialog.row_fid(2), fid)
        self.assertEqual(dialog.selected_fids(), [fid])

        dialog.change_undo_stack(False)
        dialog.soft_refresh()
        self.wait_for_results(dialog)
        self.assertEqual([dialog.table.item(row, 0).text() for row in range(3)], ["1", "2", "3"])

    def test_value_map_editor_roundtrip_preserves_case_and_unmapped_values(self):
        from qgis.core import QgsEditorWidgetSetup
        from qgis.PyQt.QtWidgets import QStyleOptionViewItem

        layer = self.make_layer(4)
        stored = ("A", "a", "aA", "unmapped")
        for feature, value in zip(layer.getFeatures(), stored):
            layer.dataProvider().changeAttributeValues({feature.id(): {0: value}})
        layer.setEditorWidgetSetup(0, QgsEditorWidgetSetup("ValueMap", {
            "map": [{"Upper": "A"}, {"Lower": "a"}, {"Mixed": "aA"}]}))
        dialog = self.create_dialog(layer)
        dialog.edit_cb.setChecked(True)
        delegate = dialog.column_delegates["name"]
        for row, value in enumerate(stored):
            with self.subTest(value=value):
                index = dialog.table.model().index(row, 0)
                fid = dialog.row_fid(row)
                editor = delegate.createEditor(dialog.table, QStyleOptionViewItem(), index)
                try:
                    delegate.setEditorData(editor, index)
                    self.assertEqual(editor.currentData(), value)
                    delegate.setModelData(editor, dialog.table.model(), index)
                    self.assertEqual(layer.getFeature(fid)[0], value)
                finally:
                    editor.deleteLater()

        index = dialog.table.model().index(0, 0)
        fid = dialog.row_fid(0)
        editor = delegate.createEditor(dialog.table, QStyleOptionViewItem(), index)
        try:
            delegate.setEditorData(editor, index)
            editor.setCurrentIndex(editor.findData("a"))
            delegate.setModelData(editor, dialog.table.model(), index)
        finally:
            editor.deleteLater()
        self.assertEqual(layer.getFeature(fid)[0], "a")
        dialog.change_undo_stack(False)
        self.assertEqual(layer.getFeature(fid)[0], "A")

    def test_boolean_editor_normalizes_boolean_values_only(self):
        from qgis.PyQt.QtGui import QStandardItemModel
        from qgis.PyQt.QtWidgets import QStyleOptionViewItem, QWidget

        parent = QWidget()
        self.addCleanup(parent.deleteLater)
        delegate = self.plugin.ColumnTextDelegate(parent)
        delegate.field_kind = "boolean"
        model = QStandardItemModel(1, 1, parent)
        index = model.index(0, 0)
        for value, expected in (("TRUE", "true"), ("False", "false"), (1, "true"),
                                (0, "false"), (False, "false"), (None, None)):
            with self.subTest(value=value):
                model.setData(index, value, Qt.ItemDataRole.EditRole)
                editor = delegate.createEditor(parent, QStyleOptionViewItem(), index)
                try:
                    delegate.setEditorData(editor, index)
                    self.assertEqual(editor.currentData(), expected)
                finally:
                    editor.deleteLater()

    def test_statistics_cover_supplied_features(self):
        layer = QgsVectorLayer("None?field=number:integer", "statistics", "memory")
        for number in (1, 3, None):
            feature = QgsFeature(layer.fields())
            feature.setAttributes([number])
            layer.dataProvider().addFeatures([feature])
        ids = [feature.id() for feature in layer.getFeatures()]
        result = self.plugin.collect_column_statistics(SimpleNamespace(isCanceled=lambda: False),
                                                       QgsVectorLayerFeatureSource(layer), [(0, True)], ids)
        self.assertEqual(result["summaries"][0][:6], [2, 1, 4.0, 1.0, 3.0, True])
        self.assertEqual(result["summaries"][0][6]["distinct"], 2)
        self.assertEqual(sum(result["summaries"][0][6]["histogram"]), 2)

    def test_statistics_distinct_and_category_distribution(self):
        layer = QgsVectorLayer("None?field=area:string&field=amount:double", "stats", "memory")
        for area, amount in (("A", 1.0), ("A", 2.0), ("B", 3.0), ("C", None), (None, 4.0)):
            feature = QgsFeature(layer.fields())
            feature.setAttributes([area, amount])
            layer.dataProvider().addFeatures([feature])
        ids = [feature.id() for feature in layer.getFeatures()]
        result = self.plugin.collect_column_statistics(SimpleNamespace(isCanceled=lambda: False),
                                                       QgsVectorLayerFeatureSource(layer), [(0, False), (1, True)], ids)
        text = result["summaries"][0]
        self.assertEqual(text[:2], [4, 1])
        self.assertEqual(text[6]["distinct"], 3)
        self.assertEqual(text[6]["top"], [("A", 2), ("B", 1), ("C", 1)])
        numeric = result["summaries"][1]
        self.assertEqual(numeric[6]["distinct"], 4)
        self.assertEqual(sum(numeric[6]["histogram"]), 4)
        self.assertEqual(numeric[6]["histogram"][0], 1)
        self.assertEqual(numeric[6]["histogram"][-1], 1)

    def test_statistics_large_distinct_count_is_bounded_and_marked(self):
        layer = self.make_layer(4)
        ids = [feature.id() for feature in layer.getFeatures()]
        with patch.object(self.plugin, "MAX_STAT_DISTINCT", 2):
            result = self.plugin.collect_column_statistics(SimpleNamespace(isCanceled=lambda: False),
                                                           QgsVectorLayerFeatureSource(layer), [(0, False)], ids)
        info = result["summaries"][0][6]
        self.assertTrue(info["capped"])
        self.assertEqual(info["distinct"], 3)
        self.assertEqual(info["top"], [])

    def wait_for_statistics(self, dialog):
        deadline = time.monotonic() + 15
        while (dialog.statistics_task is not None or dialog.statistics_refresh_timer.isActive()) and time.monotonic() < deadline:
            QgsApplication.processEvents()
            time.sleep(0.01)
        self.assertIsNone(dialog.statistics_task, "Statistics task did not finish")
        self.assertEqual(dialog.statistics_strip.state, "ready", dialog.statistics_strip.message)

    def test_statistics_strip_uses_all_filtered_results_and_not_just_page(self):
        self.remember_page_size_preference()
        settings = QSettings()
        old = settings.value("LayerFilter/statisticsVisible", "false")
        self.addCleanup(settings.setValue, "LayerFilter/statisticsVisible", old)
        settings.setValue("LayerFilter/statisticsVisible", False)
        layer = QgsVectorLayer("None?field=number:integer&field=name:string", "stats", "memory")
        for i in range(105):
            feature = QgsFeature(layer.fields())
            feature.setAttributes([i if i != 2 else None, "group" if i < 102 else None])
            layer.dataProvider().addFeatures([feature])
        dialog = self.create_dialog(layer)
        dialog.page_size.setCurrentIndex(dialog.page_size.findData(100))
        self.assertFalse(dialog.btn_statistics.isChecked())
        dialog.btn_statistics.setChecked(True)
        self.wait_for_statistics(dialog)
        number = dialog.statistics_strip.summaries[0]
        self.assertEqual(number[:2], [104, 1])
        self.assertEqual(number[2], sum(range(105)) - 2)
        self.assertEqual(dialog.statistics_strip.summaries[1][:2], [102, 3])
        key, version = dialog.statistics_key, dialog.statistics_version
        dialog.change_page(1)
        QgsApplication.processEvents()
        self.assertEqual(dialog.statistics_key, key)
        self.assertEqual(dialog.statistics_version, version)
        dialog.edit.setText("group")
        dialog.run_search()
        self.wait_for_results(dialog)
        self.wait_for_statistics(dialog)
        self.assertEqual(dialog.statistics_strip.summaries[0][:2], [101, 1])
        self.assertEqual(dialog.statistics_strip.summaries[1][:2], [102, 0])
        dialog.edit.setText("not-a-match")
        dialog.run_search()
        self.wait_for_results(dialog)
        self.wait_for_statistics(dialog)
        self.assertEqual(dialog.statistics_strip.summaries[0][:2], [0, 0])
        self.assertIn("Sum: —", dialog.statistics_strip.lines_for(0))

    def test_statistics_strip_alignment_visibility_and_preferences(self):
        settings = QSettings()
        old = settings.value("LayerFilter/statisticsVisible", "false")
        self.addCleanup(settings.setValue, "LayerFilter/statisticsVisible", old)
        settings.setValue("LayerFilter/statisticsVisible", False)
        layer = QgsVectorLayer("None?field=a:string&field=b:integer&field=c:string", "layout", "memory")
        feature = QgsFeature(layer.fields())
        feature.setAttributes(["a", 5, "c"])
        layer.dataProvider().addFeatures([feature])
        dialog = self.create_dialog(layer)
        dialog.show()
        dialog.btn_statistics.setChecked(True)
        self.wait_for_statistics(dialog)
        self.assertTrue(dialog.statistics_strip.isVisible())
        header = dialog.table.horizontalHeader()
        self.assertEqual(dialog.statistics_strip.viewport_offset(),
                         dialog.statistics_strip.mapFromGlobal(dialog.table.viewport().mapToGlobal(QPoint(0, 0))).x())
        header.setStretchLastSection(False)
        for column in range(3):
            dialog.table.setColumnWidth(column, 500)
        dialog.table.horizontalScrollBar().setValue(100)
        QgsApplication.processEvents()
        self.assertEqual(header.sectionViewportPosition(0), -dialog.table.horizontalScrollBar().value())
        dialog.table.setColumnHidden(1, True)
        dialog.refresh_statistics()
        self.wait_for_statistics(dialog)
        self.assertNotIn(1, dialog.statistics_strip.summaries)
        self.assertIn(2, dialog.statistics_strip.summaries)
        dialog.btn_toolbar.setChecked(False)
        self.assertTrue(dialog.btn_statistics.isVisible())
        for theme in ("light", "dark"):
            dialog.theme = theme
            dialog.apply_theme()
            QgsApplication.processEvents()
            self.assertFalse(dialog.statistics_strip.grab().isNull())
        reopened = self.plugin.FinderDialog(dialog.iface)
        self.addCleanup(reopened.shutdown)
        self.assertTrue(reopened.btn_statistics.isChecked())
        dialog.btn_statistics.setChecked(False)
        self.assertFalse(dialog.statistics_strip.isVisible())

    def test_statistics_ignore_obsolete_background_completion(self):
        settings = QSettings()
        old = settings.value("LayerFilter/statisticsVisible", "false")
        self.addCleanup(settings.setValue, "LayerFilter/statisticsVisible", old)
        settings.setValue("LayerFilter/statisticsVisible", False)
        dialog = self.create_dialog(self.make_layer(2))
        tasks = []
        def make_task(description, function, **kwargs):
            task = SimpleNamespace(callback=kwargs["on_finished"], canceled=False)
            task.cancel = lambda: setattr(task, "canceled", True)
            task.setDependentLayers = lambda layers: None
            tasks.append(task)
            return task
        with patch.object(self.plugin, "QgsTask", SimpleNamespace(fromFunction=make_task)), \
             patch.object(self.plugin, "QgsApplication", SimpleNamespace(taskManager=lambda: SimpleNamespace(addTask=lambda task: None))):
            dialog.btn_statistics.setChecked(True)
            dialog.cancel_statistics()
            dialog.refresh_statistics()
            self.assertTrue(tasks[0].canceled)
            tasks[0].callback(None, {"summaries": {0: [99, 0, 0, None, None, False]}})
            self.assertEqual(dialog.statistics_strip.state, "loading")
            tasks[1].callback(None, {"summaries": {0: [2, 0, 0, None, None, False]}})
        self.assertEqual(dialog.statistics_strip.summaries[0][0], 2)

    def test_statistics_update_after_edit_and_selected_only(self):
        settings = QSettings()
        old = settings.value("LayerFilter/statisticsVisible", "false")
        self.addCleanup(settings.setValue, "LayerFilter/statisticsVisible", old)
        settings.setValue("LayerFilter/statisticsVisible", False)
        layer = QgsVectorLayer("None?field=number:integer", "editing stats", "memory")
        for value in (1, 2, 3):
            feature = QgsFeature(layer.fields())
            feature.setAttributes([value])
            layer.dataProvider().addFeatures([feature])
        dialog = self.create_dialog(layer)
        dialog.btn_statistics.setChecked(True)
        self.wait_for_statistics(dialog)
        self.assertEqual(dialog.statistics_strip.summaries[0][2], 6.0)
        dialog.edit_cb.setChecked(True)
        dialog.table.item(0, 0).setText("10")
        deadline = time.monotonic() + 15
        while (dialog.timer.isActive() or dialog.query_task is not None or dialog.statistics_task is not None
               or dialog.statistics_refresh_timer.isActive()) and time.monotonic() < deadline:
            QgsApplication.processEvents()
            time.sleep(0.01)
        self.wait_for_results(dialog)
        self.wait_for_statistics(dialog)
        self.assertEqual(dialog.statistics_strip.summaries[0][2], 15.0)
        ids = dialog.all_fids()
        layer.selectByIds(ids[:2])
        dialog.scope_combo.setCurrentIndex(dialog.scope_combo.findData("selected"))
        self.wait_for_results(dialog)
        self.wait_for_statistics(dialog)
        self.assertEqual(dialog.statistics_strip.summaries[0][0], 2)
        self.assertEqual(dialog.statistics_strip.summaries[0][2], 12.0)

    def test_saved_filter_restores_checked_values(self):
        dialog = self.create_dialog(self.make_layer(4))
        dialog.open_field_filter("name")
        row = dialog.filter_rows[0]
        row.widget.hide()
        row.value.set_selected_values(["1", "2"])
        dialog.refresh_dependent_values()
        self.wait_for_results(dialog)
        with patch.object(self.plugin.QInputDialog, "getText", return_value=("Example", True)):
            dialog.save_current_filter()
        dialog.clear_filters()
        self.wait_for_results(dialog)
        dialog.load_saved_filter("Example")
        self.wait_for_results(dialog)
        self.assertEqual(dialog.filter_rows[0].value.selected_values, ["1", "2"])
        self.assertEqual(len(dialog.result_ids), 2)

    def test_bulk_edit_changes_selected_features_as_one_undo(self):
        layer = self.make_layer(3)
        dialog = self.create_dialog(layer)
        dialog.edit_cb.setChecked(True)
        dialog.table.selectRow(0)
        selected = dialog.selected_fids()
        def apply_dialog(editor):
            editor.field.setCurrentText("name")
            editor.input.setText("updated")
            self.assertIn("0 → updated", editor.preview.summary())
            self.assertTrue(editor.apply_button.isEnabled())
            return self.plugin.QDialog.Accepted
        with patch.object(self.plugin.BulkEditDialog, "exec", apply_dialog):
            dialog.bulk_edit()
        self.assertEqual(layer.getFeature(selected[0])["name"], "updated")
        self.assertEqual(layer.undoStack().count(), 1)
        layer.undoStack().undo()
        self.assertEqual(layer.getFeature(selected[0])["name"], "0")

    def test_bulk_edit_dialog_validates_and_cancel_changes_nothing(self):
        layer = self.make_layer(3)
        self.assertTrue(layer.dataProvider().addAttributes([QgsField("value", QMetaType.Type.Int)]))
        layer.updateFields()
        dialog = self.create_dialog(layer)
        dialog.edit_cb.setChecked(True)
        dialog.table.selectRow(0)
        fid = dialog.selected_fids()[0]
        editor = self.plugin.BulkEditDialog(dialog, layer, ["value", "name"], [fid])
        editor.input.setText("not a number")
        self.assertFalse(editor.apply_button.isEnabled())
        self.assertIn("Invalid value", editor.hint.text())
        editor.field.setCurrentText("name")
        self.assertTrue(editor.apply_button.isEnabled())
        editor.input.clear()
        self.assertEqual(editor.value, "")
        editor.set_null.setChecked(True)
        self.assertIn("NULL", editor.preview.summary())
        editor.reject()
        self.assertEqual(layer.getFeature(fid)["name"], "0")

    def test_autofill_patterns_validate_generated_values(self):
        field = QgsField("number", QMetaType.Type.Int)
        make = self.plugin.FinderDialog.autofill_values
        self.assertEqual(make(field, "sequence", "10", "-2", 4), [10, 8, 6, 4])
        self.assertEqual(make(field, "repeat", "1\n4", "1", 5), [1, 4, 1, 4, 1])
        self.assertEqual(make(field, "same", "7", "1", 3), [7, 7, 7])
        with self.assertRaises(ValueError):
            make(field, "sequence", "1", "0.5", 3)
        with self.assertRaises(ValueError):
            make(field, "sequence", str(2**31 - 1), "1", 2)

    def test_autofill_input_theme_and_pattern_placeholders(self):
        parent = self.create_dialog(self.make_layer(1))
        parent.show()
        for theme in ("light", "dark"):
            parent.theme = theme
            parent.apply_theme()
            dialog = self.plugin.AutofillDialog(parent, ["name"], 0, 1)
            dialog.show()
            QgsApplication.processEvents()
            self.assertIn("Residential", dialog.values.placeholderText())
            image = dialog.values.viewport().grab().toImage()
            background = image.pixelColor(image.width() - 8, image.height() - 8)
            if theme == "dark":
                self.assertLess(max(background.red(), background.green(), background.blue()), 100)
            else:
                self.assertGreater(min(background.red(), background.green(), background.blue()), 180)
            dialog.mode.setCurrentIndex(dialog.mode.findData("sequence"))
            self.assertIn("1", dialog.values.placeholderText())
            dialog.mode.setCurrentIndex(dialog.mode.findData("repeat"))
            self.assertIn("\n", dialog.values.placeholderText())
            dialog.close()
            dialog.deleteLater()

    def test_autofill_repeat_input_fits_two_lines_at_largest_font(self):
        parent = self.create_dialog(self.make_layer(1))
        parent.font_size = 24
        parent.apply_theme()
        dialog = self.plugin.AutofillDialog(parent, ["name"], 0, 1)
        self.addCleanup(dialog.deleteLater)
        dialog.mode.setCurrentIndex(dialog.mode.findData("repeat"))
        dialog.show()
        QgsApplication.processEvents()
        self.assertGreaterEqual(dialog.values.viewport().height(),
                                2 * dialog.values.fontMetrics().lineSpacing() + 8)

    def test_number_display_format_preserves_stored_values(self):
        layer = QgsVectorLayer("None?field=value:double", "numbers", "memory")
        feature = QgsFeature(layer.fields())
        feature.setAttributes([1.25])
        layer.dataProvider().addFeatures([feature])
        dialog = self.create_dialog(layer)
        fid = dialog.row_fid(0)
        original = dialog.table.item(0, 0).text()
        dialog.set_number_format("value", "whole")
        delegate = dialog.table.itemDelegateForColumn(0)
        self.assertEqual(delegate.displayText(original, QLocale()), "1")
        self.assertEqual(dialog.table.item(0, 0).text(), original)
        self.assertEqual(layer.getFeature(fid)[0], 1.25)
        self.assertEqual(dialog.table_rows(), [["value"], [original]])
        dialog.set_number_format("value", "trim")
        self.assertEqual(delegate.displayText("1.0", QLocale()), "1")
        self.assertEqual(delegate.displayText("1.25", QLocale()), "1.25")
        dialog.run_search()
        self.assertEqual(dialog.number_formats()["value"], "trim")

    def test_autofill_sequence_preview_and_single_undo(self):
        layer = QgsVectorLayer("None?field=number:integer", "autofill", "memory")
        for value in (10, 20, 30):
            feature = QgsFeature(layer.fields())
            feature.setAttributes([value])
            layer.dataProvider().addFeatures([feature])
        dialog = self.create_dialog(layer)
        dialog.edit_cb.setChecked(True)
        dialog.select_all()
        ids = dialog.selected_fids()
        previews = []
        def accept_options(options):
            options.mode.setCurrentIndex(options.mode.findData("sequence"))
            options.values.setPlainText("3")
            options.step.setText("2")
            return QDialog.DialogCode.Accepted
        def confirm(parent, title, message, *args):
            previews.append(message)
            return self.plugin.QMessageBox.Yes
        with patch.object(self.plugin.AutofillDialog, "exec", accept_options), \
             patch.object(self.plugin.QMessageBox, "question", confirm):
            dialog.autofill()
        self.assertEqual([layer.getFeature(fid)[0] for fid in ids], [3, 5, 7])
        self.assertIn("10 → 3", previews[0])
        self.assertEqual(layer.undoStack().count(), 1)
        layer.undoStack().undo()
        self.assertEqual([layer.getFeature(fid)[0] for fid in ids], [10, 20, 30])

    def test_autofill_column_scope_only_changes_current_page(self):
        self.remember_page_size_preference()
        layer = self.make_layer(105)
        dialog = self.create_dialog(layer)
        dialog.page_size.setCurrentIndex(dialog.page_size.findData(100))
        dialog.edit_cb.setChecked(True)
        self.assertTrue(dialog.btn_autofill.isEnabled())
        first_page = dialog.all_fids()
        all_ids = [feature.id() for feature in layer.getFeatures()]
        remaining = [fid for fid in all_ids if fid not in set(first_page)]
        previews = []
        def accept_options(options):
            self.assertEqual(options.scope.currentData(), "page")
            options.mode.setCurrentIndex(options.mode.findData("repeat"))
            options.values.setPlainText("A\nB")
            return QDialog.DialogCode.Accepted
        def confirm(parent, title, message, *args):
            previews.append(message)
            return self.plugin.QMessageBox.Yes
        with patch.object(self.plugin.AutofillDialog, "exec", accept_options), \
             patch.object(self.plugin.QMessageBox, "question", confirm):
            dialog.autofill()
        self.assertEqual([layer.getFeature(fid)[0] for fid in first_page[:4]], ["A", "B", "A", "B"])
        self.assertTrue(all(layer.getFeature(fid)[0] not in ("A", "B") for fid in remaining))
        self.assertIn("100 rows (all rows on this page)", previews[0])
        layer.undoStack().undo()
        self.assertEqual(layer.getFeature(first_page[0])[0], "0")

    def test_add_field_creates_typed_column_as_one_undo(self):
        for expected_type in (QMetaType.Type.LongLong, QMetaType.Type.Double):
            with self.subTest(field_type=expected_type):
                layer = self.make_layer(3)
                dialog = self.create_dialog(layer)
                dialog.edit_cb.setChecked(True)
                def accept_options(options):
                    options.field_type.setCurrentIndex(options.field_type.findData(expected_type))
                    options.name.setText("new_number")
                    return QDialog.DialogCode.Accepted
                with patch.object(self.plugin.AddFieldDialog, "exec", accept_options):
                    dialog.add_field()
                index = layer.fields().indexFromName("new_number")
                self.assertGreaterEqual(index, 0, dialog.status.text())
                self.assertEqual(layer.fields()[index].type(), expected_type)
                self.assertEqual(layer.undoStack().count(), 1)
                layer.undoStack().undo()
                self.assertEqual(layer.fields().indexFromName("new_number"), -1)

    def test_added_field_is_visible_and_scrolled_into_view(self):
        for count in (0, 3):
            with self.subTest(feature_count=count):
                layer = self.make_layer(count)
                dialog = self.create_dialog(layer)
                dialog.resize(420, 400)
                dialog.show()
                QgsApplication.processEvents()
                dialog.edit_cb.setChecked(True)
                settings = QSettings()
                key = dialog.column_settings_key()
                settings.setValue(key, ["new_value"])
                self.addCleanup(settings.remove, key)
                def accept_options(options):
                    options.name.setText("new_value")
                    return QDialog.DialogCode.Accepted
                with patch.object(self.plugin.AddFieldDialog, "exec", accept_options):
                    dialog.add_field()
                self.wait_for_results(dialog)
                QgsApplication.processEvents()
                index = dialog.fields.index("new_value")
                self.assertEqual(dialog.table.horizontalHeaderItem(index).text(), "new_value")
                self.assertFalse(dialog.table.isColumnHidden(index))
                position = dialog.table.horizontalHeader().sectionViewportPosition(index)
                self.assertGreaterEqual(position + dialog.table.columnWidth(index), 1)
                self.assertLess(position, dialog.table.viewport().width())
                self.assertNotIn("new_value", settings.value(key, []))

    def test_automatic_column_width_uses_name_and_keeps_manual_resize(self):
        layer = QgsVectorLayer("None?field=short:string&field=longer_column_name:string", "widths", "memory")
        feature = QgsFeature(layer.fields())
        feature.setAttributes(["x" * 500, "value"])
        layer.dataProvider().addFeatures([feature])
        dialog = self.create_dialog(layer)
        dialog.show()
        QgsApplication.processEvents()
        short_width = dialog.table.columnWidth(0)
        long_width = dialog.table.columnWidth(1)
        self.assertGreater(long_width, short_width)
        self.assertLess(short_width, 250)
        self.assertGreaterEqual(long_width, dialog.table.horizontalHeader().fontMetrics().horizontalAdvance("longer_column_name"))
        dialog.table.setColumnWidth(0, 300)
        dialog.render_page()
        self.assertEqual(dialog.table.columnWidth(0), 300)

    def test_adding_field_does_not_save_stretched_column_width(self):
        layer = self.make_layer(2)
        dialog = self.create_dialog(layer)
        dialog.resize(1500, 500)
        dialog.show()
        QgsApplication.processEvents()
        original_name = dialog.fields[-1]
        original_width = dialog.table.columnWidth(len(dialog.fields) - 1)
        self.assertLess(original_width, dialog.table.viewport().width() // 2)
        dialog.edit_cb.setChecked(True)
        def accept_options(options):
            options.name.setText("new_value")
            return QDialog.DialogCode.Accepted
        with patch.object(self.plugin.AddFieldDialog, "exec", accept_options):
            dialog.add_field()
        self.wait_for_results(dialog)
        QgsApplication.processEvents()
        index = dialog.fields.index(original_name)
        self.assertLess(dialog.table.columnWidth(index), dialog.table.viewport().width() // 2)
        self.assertLessEqual(abs(dialog.table.columnWidth(index) - original_width), 5)

    def test_fit_column_widths_to_names_replaces_saved_widths(self):
        layer = QgsVectorLayer("None?field=short:string&field=longer_field_name:string", "fit widths", "memory")
        dialog = self.create_dialog(layer)
        dialog.show()
        QgsApplication.processEvents()
        key = dialog.column_settings_key()
        self.addCleanup(QSettings().remove, key)
        dialog.table.horizontalHeader().setMinimumSectionSize(130)
        dialog.table.setColumnWidth(0, 500)
        dialog.set_column_wrap("longer_field_name", True)
        dialog.table.setColumnWidth(1, 550)
        dialog.fit_column_widths_to_names()
        header = dialog.table.horizontalHeader()
        expected = [max(90, header.minimumSectionSize(), header.width_for_name(name))
                    for name in dialog.fields]
        self.assertEqual([dialog.table.columnWidth(i) for i in range(2)], expected)
        self.assertEqual([dialog.saved_column_widths(key)[name] for name in dialog.fields], expected)
        self.assertIn("longer_field_name", dialog.wrapped_fields())
        dialog.save_column_widths()
        dialog.render_page()
        self.assertEqual([dialog.table.columnWidth(i) for i in range(2)], expected)

    def test_adding_field_refits_previous_saved_wide_columns(self):
        layer = QgsVectorLayer("None?field=name:string&field=folders:string", "compact", "memory")
        dialog = self.create_dialog(layer)
        dialog.resize(1200, 500)
        dialog.show()
        QgsApplication.processEvents()
        dialog.table.setColumnWidth(1, 900)
        self.assertEqual(dialog.table.columnWidth(1), 900)
        dialog.edit_cb.setChecked(True)
        def accept_options(options):
            options.name.setText("lot")
            return QDialog.DialogCode.Accepted
        with patch.object(self.plugin.AddFieldDialog, "exec", accept_options):
            dialog.add_field()
        self.wait_for_results(dialog)
        QgsApplication.processEvents()
        self.assertLess(dialog.table.columnWidth(1), 200)
        self.assertEqual(dialog.table.horizontalHeader().sectionPosition(2),
                         dialog.table.columnWidth(0) + dialog.table.columnWidth(1))
        self.assertLess(dialog.table.columnWidth(2), 200)

    def test_postgres_added_fields_have_sql_type_names(self):
        cases = ((QMetaType.Type.QString, 0, "text"),
                 (QMetaType.Type.QString, 80, "varchar"),
                 (QMetaType.Type.Int, 0, "int4"),
                 (QMetaType.Type.LongLong, 0, "int8"),
                 (QMetaType.Type.Double, 0, "float8"),
                 (QMetaType.Type.Double, 12, "numeric"),
                 (QMetaType.Type.QDate, 0, "date"),
                 (QMetaType.Type.Bool, 0, "bool"))
        for kind, length, sql_type in cases:
            with self.subTest(sql_type=sql_type):
                layer = self.make_layer(1)
                dialog = self.create_dialog(layer)
                dialog.edit_cb.setChecked(True)
                def accept_options(options):
                    options.name.setText("new_value")
                    options.field_type.setCurrentIndex(options.field_type.findData(kind))
                    options.length.setValue(length)
                    return QDialog.DialogCode.Accepted
                with patch.object(self.plugin.AddFieldDialog, "exec", accept_options), \
                     patch.object(layer, "providerType", return_value="postgres"), \
                     patch.object(layer, "addAttribute", wraps=layer.addAttribute) as add:
                    dialog.add_field()
                add.assert_called_once()
                field = add.call_args.args[0]
                self.assertEqual(field.typeName(), sql_type)
                self.assertEqual(field.type(), kind)
                self.assertEqual(field.length(), -1 if sql_type == "text" else length)

    def test_add_fields_dialog_rows_can_be_added_and_removed(self):
        finder = self.create_dialog(self.make_layer(1))
        for theme in ("light", "dark"):
            finder.theme = theme
            finder.apply_theme()
            dialog = self.plugin.AddFieldDialog(finder)
            dialog.show()
            QgsApplication.processEvents()
            dialog.name.setText("first")
            dialog.add_to_list()
            dialog.name.setText("second")
            dialog.add_to_list()
            self.assertEqual(dialog.fields_list.rowCount(), 2)
            dialog.fields_list.selectRow(1)
            dialog.move_selected(-1)
            self.assertEqual([spec[0] for spec in dialog.field_specs()], ["second", "first"])
            dialog.fields_list.selectRow(0)
            dialog.remove_selected()
            self.assertEqual([spec[0] for spec in dialog.field_specs()], ["first"])
            self.assertFalse(dialog.grab().isNull())
            dialog.close()
            dialog.deleteLater()

    def test_add_decimal_field_retains_length_and_precision(self):
        layer = self.make_layer(1)
        dialog = self.create_dialog(layer)
        dialog.edit_cb.setChecked(True)
        def accept_options(options):
            options.name.setText("amount")
            options.field_type.setCurrentIndex(options.field_type.findData(QMetaType.Type.Double))
            options.length.setValue(12)
            options.precision.setValue(3)
            return QDialog.DialogCode.Accepted
        with patch.object(self.plugin.AddFieldDialog, "exec", accept_options):
            dialog.add_field()
        index = layer.fields().indexFromName("amount")
        self.assertGreaterEqual(index, 0, dialog.status.text())
        self.assertEqual(layer.fields()[index].length(), 12)
        self.assertEqual(layer.fields()[index].precision(), 3)

    def test_fields_menu_matches_theme_and_actions_remain_available(self):
        dialog = self.create_dialog(self.make_layer(1))
        dialog.show()
        dialog.edit_cb.setChecked(True)
        self.assertTrue(dialog.btn_add_field.isEnabled())
        self.assertTrue(dialog.btn_delete_field.isEnabled())
        for theme in ("light", "dark"):
            dialog.theme = theme
            dialog.apply_theme()
            self.assertFalse(dialog.btn_fields.icon().isNull())
            self.assertFalse(dialog.btn_add_field.icon().isNull())
            self.assertFalse(dialog.btn_delete_field.icon().isNull())
            dialog.btn_fields.click()
            QgsApplication.processEvents()
            self.assertTrue(dialog.fields_menu.isVisible())
            image = dialog.fields_menu.grab().toImage()
            background = image.pixelColor(5, 5)
            if theme == "dark":
                self.assertLess(max(background.red(), background.green(), background.blue()), 100)
            else:
                self.assertGreater(min(background.red(), background.green(), background.blue()), 180)
            dialog.fields_menu.hide()

    def test_delete_field_confirmation_and_undo(self):
        layer = QgsVectorLayer("None?field=keep:string&field=remove:string", "fields", "memory")
        feature = QgsFeature(layer.fields())
        feature.setAttributes(["A", "original"])
        layer.dataProvider().addFeatures([feature])
        dialog = self.create_dialog(layer)
        dialog.edit_cb.setChecked(True)
        def select_remove(options):
            options.list.findItems("remove", Qt.MatchFlag.MatchExactly)[0].setCheckState(Qt.CheckState.Checked)
            return QDialog.DialogCode.Accepted
        with patch.object(self.plugin.DeleteFieldsDialog, "exec", select_remove), \
             patch.object(self.plugin.QMessageBox, "question", return_value=self.plugin.QMessageBox.Cancel):
            dialog.delete_field()
        self.assertGreaterEqual(layer.fields().indexFromName("remove"), 0)
        self.assertEqual(layer.undoStack().count(), 0)
        with patch.object(self.plugin.DeleteFieldsDialog, "exec", select_remove), \
             patch.object(self.plugin.QMessageBox, "question", return_value=self.plugin.QMessageBox.Yes):
            dialog.delete_field()
        self.assertEqual(layer.fields().indexFromName("remove"), -1, dialog.status.text())
        self.assertEqual(layer.undoStack().count(), 1)
        layer.undoStack().undo()
        self.assertGreaterEqual(layer.fields().indexFromName("remove"), 0)
        self.assertEqual(next(layer.getFeatures())["remove"], "original")

    def test_add_and_delete_multiple_fields_as_single_undo_commands(self):
        layer = self.make_layer(2)
        dialog = self.create_dialog(layer)
        dialog.edit_cb.setChecked(True)
        def add_options(options):
            options.name.setText("first_new")
            options.add_to_list()
            options.name.setText("second_new")
            options.field_type.setCurrentIndex(options.field_type.findData(QMetaType.Type.Int))
            options.add_to_list()
            options.name.setText("third_new")
            options.field_type.setCurrentIndex(options.field_type.findData(QMetaType.Type.Double))
            options.length.setValue(12)
            options.precision.setValue(3)
            return QDialog.DialogCode.Accepted
        with patch.object(self.plugin.AddFieldDialog, "exec", add_options):
            dialog.add_field()
        for name in ("first_new", "second_new", "third_new"):
            self.assertGreaterEqual(layer.fields().indexFromName(name), 0)
        self.assertEqual(layer.fields().field("first_new").type(), QMetaType.Type.QString)
        self.assertEqual(layer.fields().field("second_new").type(), QMetaType.Type.Int)
        self.assertEqual(layer.fields().field("third_new").type(), QMetaType.Type.Double)
        self.assertEqual(layer.fields().field("third_new").length(), 12)
        self.assertEqual(layer.fields().field("third_new").precision(), 3)
        self.assertEqual(layer.undoStack().count(), 1)
        def delete_options(options):
            for name in ("first_new", "third_new"):
                options.list.findItems(name, Qt.MatchFlag.MatchExactly)[0].setCheckState(Qt.CheckState.Checked)
            return QDialog.DialogCode.Accepted
        with patch.object(self.plugin.DeleteFieldsDialog, "exec", delete_options), \
             patch.object(self.plugin.QMessageBox, "question", return_value=self.plugin.QMessageBox.Yes):
            dialog.delete_field()
        self.assertEqual(layer.fields().indexFromName("first_new"), -1)
        self.assertEqual(layer.fields().indexFromName("third_new"), -1)
        self.assertGreaterEqual(layer.fields().indexFromName("second_new"), 0)
        layer.undoStack().undo()
        self.assertGreaterEqual(layer.fields().indexFromName("first_new"), 0)
        self.assertGreaterEqual(layer.fields().indexFromName("third_new"), 0)
        layer.undoStack().undo()
        self.assertEqual(layer.fields().indexFromName("second_new"), -1)

    def test_attribute_editing_across_geometry_types(self):
        for geometry in ("Point", "LineString", "Polygon", "MultiPoint", "MultiLineString", "MultiPolygon", "None"):
            with self.subTest(geometry=geometry):
                layer = QgsVectorLayer(geometry + "?field=name:string", geometry, "memory")
                self.assertTrue(layer.isValid())
                feature = QgsFeature(layer.fields())
                feature.setAttributes(["before"])
                self.assertTrue(layer.dataProvider().addFeatures([feature])[0])
                dialog = self.create_dialog(layer)
                self.assertTrue(dialog.edit_cb.isEnabled())
                self.assertIn("Editable", dialog.edit_status.text())
                dialog.edit_cb.setChecked(True)
                self.assertTrue(layer.isEditable())
                self.assertIn("Editing", dialog.edit_status.text())
                fid = dialog.row_fid(0)
                dialog.table.item(0, 0).setText("after")
                self.assertEqual(layer.getFeature(fid)["name"], "after")
                dialog.save_edits()
                self.assertEqual(layer.getFeature(fid)["name"], "after")

    def test_readonly_indicator_disables_editing(self):
        layer = self.make_layer(1)
        self.assertTrue(layer.setReadOnly(True))
        dialog = self.create_dialog(layer)
        self.assertIn("Read-only", dialog.edit_status.text())
        self.assertFalse(dialog.edit_cb.isEnabled())
        self.assertFalse(dialog.btn_save.isEnabled())
        self.assertIn("disabled", dialog.edit_status.toolTip())

    def test_select_all_and_unselect_synchronize_table_and_map(self):
        layer = self.make_layer(3)
        dialog = self.create_dialog(layer)
        dialog.select_all()
        self.assertEqual(len(dialog.selected_rows()), 3)
        self.assertEqual(set(dialog.selected_fids()), set(layer.selectedFeatureIds()))
        self.assertEqual(dialog.selection_status.text(), "3 selected")
        dialog.run_search()
        self.assertEqual(len(dialog.selected_rows()), 3)
        dialog.unselect_all()
        self.assertEqual(dialog.selected_rows(), [])
        self.assertEqual(layer.selectedFeatureCount(), 0)
        self.assertEqual(dialog.selection_status.text(), "0 selected")

    def test_large_page_selection_and_external_selection_with_hidden_first_column(self):
        self.remember_page_size_preference()
        uri = "None?" + "&".join("field=field{}:string".format(i) for i in range(12))
        layer = QgsVectorLayer(uri, "large selection", "memory")
        features = []
        for row in range(1000):
            feature = QgsFeature(layer.fields())
            feature.setAttributes([str(row)] * 12)
            features.append(feature)
        self.assertTrue(layer.dataProvider().addFeatures(features)[0])
        dialog = self.create_dialog(layer)
        dialog.page_size.setCurrentIndex(dialog.page_size.findData(1000))
        dialog.table.setColumnHidden(0, True)
        dialog.select_all()
        self.assertEqual(len(dialog.selected_rows()), 1000)
        self.assertEqual(set(dialog.selected_fids()), set(layer.selectedFeatureIds()))
        ids = dialog.all_fids()
        expected = ids[::2]
        layer.selectByIds(expected)
        self.assertEqual(dialog.selected_fids(), expected)
        self.assertEqual(dialog.selection_status.text(), "500 selected")
        dialog.run_search()
        self.assertEqual(dialog.selected_fids(), expected)

    def test_existing_and_external_qgis_selection_is_reflected_without_changing_map(self):
        layer = self.make_layer(3)
        ids = [feature.id() for feature in layer.getFeatures()]
        layer.selectByIds([ids[0], ids[2]])
        dialog = self.create_dialog(layer)
        self.assertEqual(set(dialog.selected_fids()), {ids[0], ids[2]})
        self.assertEqual(set(layer.selectedFeatureIds()), {ids[0], ids[2]})
        layer.selectByIds([ids[1]])
        self.assertEqual(set(dialog.selected_fids()), {ids[1]})
        self.assertEqual(dialog.selection_status.text(), "1 selected")
        layer.removeSelection()
        self.assertEqual(dialog.selected_fids(), [])

    def test_external_selection_outside_page_is_kept_and_shown_on_its_page(self):
        layer = self.make_layer(205)
        ids = [feature.id() for feature in layer.getFeatures()]
        layer.selectByIds([ids[150]])
        dialog = self.create_dialog(layer)
        dialog.page_size.setCurrentIndex(dialog.page_size.findData(100))
        self.assertEqual(dialog.selected_fids(), [])
        self.assertEqual(dialog.selection_status.text(), "1 selected (0 on page)")
        dialog.change_page(1)
        self.assertEqual(dialog.selected_fids(), [ids[150]])
        self.assertEqual(layer.selectedFeatureIds(), [ids[150]])

    def test_layer_choice_survives_restore_resize_and_active_layer_changes(self):
        first = self.make_layer(2)
        second = self.make_layer(3)
        dialog = self.create_dialog(first)
        dialog.show()
        QgsApplication.processEvents()
        QgsProject.instance().addMapLayer(second)
        self.addCleanup(QgsProject.instance().removeMapLayer, second.id())
        dialog.rebuild_layer_list(first.id())
        current = [first]
        dialog.iface.activeLayer = lambda: current[0]
        dialog.open_field_filter("name")
        row = dialog.filter_rows[0]
        row.widget.hide()
        row.value.set_selected_values(["1"])
        dialog.refresh_dependent_values()
        self.wait_for_results(dialog)
        original_ids = dialog.result_ids
        original_version = dialog.query_version
        current[0] = second
        plugin = self.plugin.QuickFilter(dialog.iface)
        plugin.dlg = dialog
        dialog.showMinimized()
        QgsApplication.processEvents()
        plugin.show()
        dialog.resize(dialog.width() + 100, dialog.height() + 50)
        dialog.showMaximized()
        QgsApplication.processEvents()
        dialog.showNormal()
        QgsApplication.processEvents()
        self.assertEqual(dialog.current_layer().id(), first.id())
        self.assertEqual(dialog.filter_rows[0].value.selected_values, ["1"])
        self.assertEqual(dialog.result_ids, original_ids)
        self.assertEqual(dialog.query_version, original_version)
        dialog.refresh_available_layers()
        self.assertEqual(dialog.current_layer().id(), first.id())
        dialog.layer.setCurrentIndex(dialog.layer.findData(second.id()))
        self.wait_for_results(dialog)
        self.assertEqual(dialog.current_layer().id(), second.id())
        self.assertEqual(len(dialog.result_ids), 3)

    def test_horizontal_scroll_moves_by_pixels(self):
        dialog = self.create_dialog(self.make_layer(2))
        dialog.show()
        dialog.table.horizontalHeader().setStretchLastSection(False)
        for column in range(dialog.table.columnCount()):
            dialog.table.setColumnWidth(column, 1500)
        QgsApplication.processEvents()
        self.assertEqual(dialog.table.horizontalScrollMode(), QAbstractItemView.ScrollMode.ScrollPerPixel)
        scrollbar = dialog.table.horizontalScrollBar()
        scrollbar.setValue(0)
        scrollbar.setValue(20)
        self.assertEqual(dialog.table.horizontalHeader().sectionViewportPosition(0), -20)

    def test_unavailable_layer_is_hidden_and_valid_layer_remains_usable(self):
        valid = self.make_layer(2)
        invalid = QgsVectorLayer("D:/quicktable-missing-layer-test.gpkg|layername=missing", "unavailable", "ogr")
        self.assertFalse(invalid.isValid())
        QgsProject.instance().addMapLayer(invalid)
        self.addCleanup(QgsProject.instance().removeMapLayer, invalid.id())
        dialog = self.create_dialog(valid)
        dialog.show()
        QgsApplication.processEvents()
        self.assertEqual(dialog.layer.findData(invalid.id()), -1)
        self.assertGreaterEqual(dialog.layer.findData(valid.id()), 0)
        dialog.refresh_available_layers()
        self.assertEqual(dialog.current_layer().id(), valid.id())
        self.assertEqual(len(dialog.result_ids), 2)

    def test_unavailable_layer_list_is_empty_and_recovers_after_validity_changes(self):
        layer = self.make_layer(2)
        dialog = self.create_dialog(layer)
        dialog.show()
        QgsApplication.processEvents()
        layer.setValid(False)
        deadline = time.monotonic() + 5
        while dialog.layer_list_timer.isActive() and time.monotonic() < deadline:
            QgsApplication.processEvents()
            time.sleep(0.01)
        self.assertEqual(dialog.layer.findData(layer.id()), -1)
        self.assertIsNone(dialog.current_layer())
        self.assertEqual(dialog.status.text(), "No available vector layers")
        layer.setValid(True)
        deadline = time.monotonic() + 5
        while dialog.layer_list_timer.isActive() and time.monotonic() < deadline:
            QgsApplication.processEvents()
            time.sleep(0.01)
        self.wait_for_results(dialog)
        self.assertGreaterEqual(dialog.layer.findData(layer.id()), 0)
        self.assertEqual(dialog.current_layer().id(), layer.id())
        self.assertEqual(len(dialog.result_ids), 2)

    def test_multi_selection_mode_can_be_toggled(self):
        dialog = self.create_dialog(self.make_layer(3))
        dialog.multi_cb.setChecked(True)
        self.assertEqual(dialog.table.selectionMode(), QAbstractItemView.SelectionMode.MultiSelection)
        dialog.multi_cb.setChecked(False)
        self.assertEqual(dialog.table.selectionMode(), QAbstractItemView.SelectionMode.ExtendedSelection)

    def test_column_preferences_preserve_feature_ids_and_export_visible_fields(self):
        layer = QgsVectorLayer("None?field=id:integer&field=name:string", "columns", "memory")
        feature = QgsFeature(layer.fields())
        feature.setAttributes([12, "Alice"])
        layer.dataProvider().addFeatures([feature])
        dialog = self.create_dialog(layer)
        key = dialog.column_settings_key()
        self.addCleanup(QSettings().remove, key)
        QSettings().setValue(key, ["id"])
        dialog.apply_column_visibility()
        dialog.select_all()
        self.assertEqual(len(dialog.selected_fids()), 1)
        self.assertEqual(set(dialog.selected_fids()), set(layer.selectedFeatureIds()))
        self.assertEqual(dialog.table_rows(), [["name"], ["Alice"]])
        dialog.run_search()
        self.assertTrue(dialog.table.isColumnHidden(0))
        self.assertEqual(dialog.table_rows(), [["name"], ["Alice"]])
        reopened = self.plugin.FinderDialog(dialog.iface)
        self.addCleanup(reopened.shutdown)
        reopened.refresh()
        self.wait_for_results(reopened)
        self.assertTrue(reopened.table.isColumnHidden(0))
        QSettings().setValue(key, ["id", "name"])
        dialog.apply_column_visibility()
        self.assertFalse(dialog.table.isColumnHidden(0))

    def test_operators_match_layer_data(self):
        layer = QgsVectorLayer("None?field=name:string&field=amount:integer", "filters", "memory")
        for name, amount in (("Alpha", 5), ("alpha extra", 15), ("Beta", 25), (None, 35), ("", 45)):
            feature = QgsFeature(layer.fields())
            feature.setAttributes([name, amount])
            layer.dataProvider().addFeatures([feature])
        dialog = self.create_dialog(layer)
        dialog.open_field_filter("name")
        dialog.filter_rows[0].widget.hide()

        def matches(field, operator, value="", upper=""):
            for widget in (dialog.field1, dialog.op1, dialog.value1, dialog.upper1):
                widget.blockSignals(True)
            dialog.field1.setCurrentText(field)
            dialog.op1.setCurrentText(operator)
            dialog.value1.setEditText(value)
            dialog.upper1.setText(upper)
            for widget in (dialog.field1, dialog.op1, dialog.value1, dialog.upper1):
                widget.blockSignals(False)
            expression = dialog.part_expr(dialog.field1, dialog.value1)
            query = QgsExpression(expression)
            self.assertFalse(query.hasParserError(), query.parserErrorString())
            return [f["amount"] for f in layer.getFeatures(QgsFeatureRequest().setFilterExpression(expression))]

        self.assertEqual(matches("name", "Contains", "ALPHA"), [5, 15])
        self.assertEqual(matches("name", "Equals", "Alpha"), [5])
        self.assertEqual(matches("amount", "Greater than", "25"), [35, 45])
        self.assertEqual(matches("amount", "Between", "15", "35"), [15, 25, 35])
        self.assertEqual(matches("name", "Is empty"), [35, 45])
        self.assertEqual(matches("name", "Is not empty"), [5, 15, 25])

    def test_readonly_field_cannot_be_edited_in_a_writable_layer(self):
        layer = self.make_layer(1)
        form = layer.editFormConfig()
        form.setReadOnly(0, True)
        layer.setEditFormConfig(form)
        dialog = self.create_dialog(layer)
        dialog.edit_cb.setChecked(True)
        self.assertTrue(layer.isEditable())
        self.assertFalse(dialog.table.item(0, 0).flags() & Qt.ItemFlag.ItemIsEditable)

    def remember_page_size_preference(self):
        key = "LayerFilter/pageSize"
        settings = QSettings()
        previous = settings.value(key) if settings.contains(key) else None
        self.addCleanup(lambda: settings.remove(key) if previous is None else settings.setValue(key, previous))

    def test_pagination_reaches_every_match_beyond_old_row_limit(self):
        self.remember_page_size_preference()
        layer = self.make_layer(2205)
        dialog = self.create_dialog(layer)
        dialog.page_size.setCurrentIndex(dialog.page_size.findData(100))
        visited = []
        while True:
            visited.extend(dialog.all_fids())
            if not dialog.btn_next.isEnabled():
                break
            dialog.change_page(1)
        self.assertEqual(len(visited), 2205)
        self.assertEqual(len(set(visited)), 2205)
        self.assertEqual(set(visited), {feature.id() for feature in layer.getFeatures()})
        self.assertEqual(dialog.table.rowCount(), 5)
        self.assertIn("2201–2205 of 2205", dialog.page_status.text())
        self.assertTrue(dialog.btn_previous.isEnabled())

    def test_all_results_turns_pagination_off(self):
        self.remember_page_size_preference()
        dialog = self.create_dialog(self.make_layer(2105))
        dialog.page_size.setCurrentIndex(dialog.page_size.findData(100))
        dialog.change_page(1)
        self.assertEqual(dialog.page, 1)
        dialog.page_size.setCurrentIndex(dialog.page_size.findData(0))
        self.assertEqual(dialog.table.rowCount(), 2105)
        self.assertEqual(dialog.page, 0)
        self.assertFalse(dialog.btn_next.isEnabled())
        self.assertFalse(dialog.btn_previous.isEnabled())
        self.assertEqual(dialog.btn_select.text(), "Select all")

    def test_page_selection_and_exports_are_limited_to_current_page(self):
        self.remember_page_size_preference()
        layer = self.make_layer(205)
        dialog = self.create_dialog(layer)
        dialog.page_size.setCurrentIndex(dialog.page_size.findData(100))
        dialog.select_all()
        self.assertEqual(layer.selectedFeatureCount(), 100)
        self.assertEqual(len(dialog.table_rows()), 101)
        first = set(dialog.selected_fids())
        dialog.change_page(1)
        self.assertEqual(dialog.selected_rows(), [])
        self.assertEqual(layer.selectedFeatureCount(), 100)
        self.assertEqual(dialog.selection_status.text(), "100 selected (0 on page)")
        self.assertTrue(first.isdisjoint(dialog.all_fids()))
        dialog.select_all()
        self.assertEqual(set(layer.selectedFeatureIds()), set(dialog.all_fids()))

    def test_new_filter_resets_to_first_page(self):
        self.remember_page_size_preference()
        dialog = self.create_dialog(self.make_layer(305))
        dialog.page_size.setCurrentIndex(dialog.page_size.findData(100))
        dialog.change_page(1)
        dialog.edit.setText("2")
        dialog.run_search()
        self.wait_for_results(dialog)
        self.assertEqual(dialog.page, 0)
        self.assertTrue(all("2" in dialog.table.item(row, 0).text() for row in range(dialog.table.rowCount())))

    def test_id_search_respects_filters_and_cancellation(self):
        layer = self.make_layer(10)
        expected = tuple(feature.id() for feature in layer.getFeatures()
                         if feature["name"] == "3")
        ids = self.plugin.collect_feature_ids(SimpleNamespace(isCanceled=lambda: False),
                                              QgsVectorLayerFeatureSource(layer), '"name" = \'3\'')
        self.assertEqual(ids, expected)
        self.assertIsNone(self.plugin.collect_feature_ids(SimpleNamespace(isCanceled=lambda: True),
                                                         QgsVectorLayerFeatureSource(layer), ""))

    def test_obsolete_search_completion_cannot_replace_latest_results(self):
        layer = self.make_layer(3)
        dialog = self.create_dialog(layer)
        tasks = []

        def make_task(description, function, **kwargs):
            task = SimpleNamespace(canceled=False, callback=kwargs["on_finished"])
            task.cancel = lambda: setattr(task, "canceled", True)
            task.setDependentLayers = lambda layers: None
            tasks.append(task)
            return task

        with patch.object(self.plugin, "QgsTask", SimpleNamespace(fromFunction=make_task)), \
             patch.object(self.plugin, "QgsApplication", SimpleNamespace(
                 taskManager=lambda: SimpleNamespace(addTask=lambda task: None))):
            dialog.edit.setText("0")
            dialog.run_search()
            dialog.edit.setText("1")
            dialog.run_search()
            self.assertTrue(tasks[0].canceled)
            tasks[0].callback(None, ((),))
            self.assertIs(dialog.query_task, tasks[1])
            self.assertIsNone(dialog.result_ids)
            latest = tuple(feature.id() for feature in layer.getFeatures() if feature["name"] == "1")
            tasks[1].callback(None, (latest,))
        self.assertEqual(dialog.result_ids, latest)
        self.assertEqual(dialog.table_rows(), [["name"], ["1"]])

    def test_data_refresh_clamps_page_after_records_are_removed(self):
        self.remember_page_size_preference()
        layer = self.make_layer(250)
        dialog = self.create_dialog(layer)
        dialog.page_size.setCurrentIndex(dialog.page_size.findData(100))
        dialog.change_page(1)
        dialog.change_page(1)
        self.assertEqual(dialog.page, 2)
        removed = [feature.id() for feature in layer.getFeatures() if int(feature["name"]) < 200]
        self.assertTrue(layer.dataProvider().deleteFeatures(removed))
        dialog.soft_refresh()
        self.wait_for_results(dialog)
        self.assertEqual(dialog.page, 0)
        self.assertEqual(dialog.table.rowCount(), 50)
        self.assertFalse(dialog.btn_next.isEnabled())

    def test_font_settings_apply_after_save_and_survive_reopening(self):
        settings = QSettings()
        for key in ("LayerFilter/fontFamily", "LayerFilter/fontSize", "LayerFilter/theme", "LayerFilter/pinned"):
            previous = settings.value(key) if settings.contains(key) else None
            self.addCleanup(lambda key=key, previous=previous:
                            settings.remove(key) if previous is None else settings.setValue(key, previous))
        layer = self.make_layer(2)
        dialog = self.create_dialog(layer)
        family = None
        original_size = dialog.font_size
        original_theme, original_pin = dialog.theme, dialog.pinned
        chosen_theme = "dark" if original_theme == "light" else "light"
        self.assertFalse(hasattr(dialog, "font_picker"))
        self.assertFalse(hasattr(dialog, "btn_pin"))
        self.assertFalse(hasattr(dialog, "btn_theme"))

        def save(settings_dialog):
            nonlocal family
            self.assertTrue(settings_dialog.isModal())
            picker = settings_dialog.font_picker
            self.assertGreater(picker.count(), 0, "The offscreen test platform must load installed fonts")
            chosen_index = 0 if picker.currentIndex() != 0 else min(1, picker.count() - 1)
            picker.setCurrentIndex(chosen_index)
            family = picker.currentFont().family()
            settings_dialog.font_size_spin.setValue(14)
            settings_dialog.theme_picker.setCurrentIndex(settings_dialog.theme_picker.findData(chosen_theme))
            settings_dialog.pin_cb.setChecked(not original_pin)
            self.assertEqual(dialog.font_size, original_size)
            self.assertEqual(dialog.theme, original_theme)
            self.assertEqual(dialog.pinned, original_pin)
            self.assertIn("font-size: 14pt", settings_dialog.preview.styleSheet())
            self.assertEqual(settings_dialog.font_delegate.theme, chosen_theme)
            index = settings_dialog.font_picker.model().index(chosen_index, 0)
            self.assertEqual(settings_dialog.font_delegate.preview_font(index).family(), family)
            return QDialog.DialogCode.Accepted

        with patch.object(self.plugin.SettingsDialog, "exec", save):
            dialog.show_settings()
        self.assertEqual(dialog.font_family, family)
        self.assertEqual(dialog.font_size, 14)
        self.assertEqual(dialog.theme, chosen_theme)
        self.assertEqual(dialog.pinned, not original_pin)
        self.assertEqual(bool(dialog.windowFlags() & Qt.WindowType.WindowStaysOnTopHint), not original_pin)
        self.assertIn("font-size: 14pt", dialog.styleSheet())
        self.assertIn('font-family: "' + family + '"', dialog.styleSheet())
        self.assertGreaterEqual(dialog.table.verticalHeader().defaultSectionSize(), QFontMetrics(QFont(family, 14)).height() + 10)
        dialog.open_field_filter("name")
        dialog.filter_rows[0].widget.hide()
        self.assertIn("font-size: 14pt", dialog.value1.view().styleSheet())
        self.assertIsNone(dialog.value1.completer())
        reopened = self.plugin.FinderDialog(dialog.iface)
        self.addCleanup(reopened.shutdown)
        self.assertEqual(reopened.font_family, family)
        self.assertEqual(reopened.font_size, 14)
        self.assertEqual(reopened.theme, chosen_theme)
        self.assertEqual(reopened.pinned, not original_pin)

    def test_canceling_font_settings_keeps_previous_preferences(self):
        dialog = self.create_dialog(self.make_layer(1))
        before = (dialog.font_family, dialog.font_size, dialog.theme, dialog.pinned, dialog.styleSheet())
        settings = QSettings()
        keys = ("LayerFilter/fontFamily", "LayerFilter/fontSize", "LayerFilter/theme", "LayerFilter/pinned")
        stored = [settings.value(key) for key in keys]

        def cancel(settings_dialog):
            settings_dialog.font_size_spin.setValue(24 if dialog.font_size != 24 else 8)
            settings_dialog.theme_picker.setCurrentIndex(0 if dialog.theme == "dark" else 1)
            settings_dialog.pin_cb.setChecked(not dialog.pinned)
            return QDialog.DialogCode.Rejected

        with patch.object(self.plugin.SettingsDialog, "exec", cancel):
            dialog.show_settings()
        self.assertEqual((dialog.font_family, dialog.font_size, dialog.theme, dialog.pinned, dialog.styleSheet()), before)
        self.assertEqual([settings.value(key) for key in keys], stored)

    def test_font_preview_painter_uses_each_rows_font(self):
        from qgis.PyQt.QtCore import QRect
        from qgis.PyQt.QtGui import QImage, QPainter
        from qgis.PyQt.QtWidgets import QStyleOptionViewItem

        class TrackingPainter(QPainter):
            def setFont(self, font):
                self.selected_family = font.family()
                super().setFont(font)

        parent = self.create_dialog(self.make_layer(1))
        settings = self.plugin.SettingsDialog(parent, parent.font_family, parent.font_size, parent.theme, parent.pinned)
        self.addCleanup(settings.deleteLater)
        model = settings.font_picker.model()
        option = QStyleOptionViewItem()
        option.rect = QRect(0, 0, 400, 50)
        for row in range(min(3, model.rowCount())):
            index = model.index(row, 0)
            image = QImage(400, 50, QImage.Format_ARGB32)
            image.fill(Qt.GlobalColor.transparent)
            painter = TrackingPainter(image)
            try:
                settings.font_delegate.paint(painter, option, index)
                self.assertEqual(painter.selected_family, index.data(Qt.ItemDataRole.DisplayRole))
            finally:
                painter.end()
            self.assertEqual(settings.font_delegate.preview_font(index).family(), index.data(Qt.ItemDataRole.DisplayRole))
            self.assertGreater(settings.font_delegate.sizeHint(option, index).height(), 0)

    def test_settings_support_button_opens_link_without_closing(self):
        widgets = sys.modules[self.plugin.IconButton.__module__]
        parent = self.create_dialog(self.make_layer(1))
        settings = self.plugin.SettingsDialog(parent, parent.font_family, parent.font_size, parent.theme, parent.pinned)
        self.addCleanup(settings.deleteLater)
        settings.show()
        with patch.object(widgets, "QDesktopServices") as services:
            settings.support_button.click()
        services.openUrl.assert_called_once()
        self.assertEqual(services.openUrl.call_args.args[0].toString(), "https://buymeacoffee.com/ivxnzzz")
        self.assertTrue(settings.isVisible())
        self.assertFalse(settings.support_button.autoDefault())
        settings.close()

    def test_main_window_support_button_opens_link_and_enter_never_presses_toolbar(self):
        from qgis.PyQt.QtTest import QTest
        from qgis.PyQt.QtWidgets import QPushButton
        widgets = sys.modules[self.plugin.IconButton.__module__]
        dialog = self.create_dialog(self.make_layer(2))
        dialog.show()
        with patch.object(widgets, "QDesktopServices") as services:
            dialog.edit.setFocus()
            QTest.keyClick(dialog.edit, Qt.Key.Key_Return)
            services.openUrl.assert_not_called()
            dialog.support_button.click()
        services.openUrl.assert_called_once()
        self.assertFalse([b.text() for b in dialog.findChildren(QPushButton) if b.autoDefault()])

    def test_edit_bar_is_shown_only_while_editing_with_tools_visible(self):
        dialog = self.create_dialog(self.make_layer(2))
        dialog.show()
        dialog.btn_toolbar.setChecked(True)
        self.assertFalse(dialog.edit_tools.isVisible())
        dialog.edit_cb.click()
        self.assertTrue(dialog.edit_tools.isVisible())
        self.assertEqual(dialog.table_area.property("editing"), "true")
        dialog.btn_toolbar.click()
        self.assertFalse(dialog.edit_tools.isVisible())
        dialog.btn_toolbar.click()
        self.assertTrue(dialog.edit_tools.isVisible())
        dialog.edit_cb.click()
        self.assertFalse(dialog.edit_tools.isVisible())

    def test_empty_results_offer_clear_filters(self):
        dialog = self.create_dialog(self.make_layer(3))
        dialog.show()
        self.assertFalse(dialog.btn_clear_filters.isEnabled())
        self.assertFalse(dialog.empty_state.isVisible())
        dialog.edit.setText("nothing matches this")
        self.assertTrue(dialog.btn_clear_filters.isEnabled())
        dialog.run_search()
        self.wait_for_results(dialog)
        self.assertTrue(dialog.empty_state.isVisible())
        dialog.empty_state.button.click()
        self.wait_for_results(dialog)
        self.assertFalse(dialog.empty_state.isVisible())
        self.assertEqual(dialog.table.rowCount(), 3)
        self.assertFalse(dialog.btn_clear_filters.isEnabled())

    def test_default_window_width_fits_and_long_status_does_not_widen_it(self):
        dialog = self.create_dialog(self.make_layer(3))
        dialog.font_family, dialog.font_size = "Segoe UI", 9
        dialog.apply_theme()
        dialog.show()
        dialog.edit_cb.setChecked(True)
        dialog.select_all()
        QgsApplication.processEvents()
        width = dialog.minimumSizeHint().width()
        self.assertLessEqual(width, 1040)
        dialog.status.setText("A long message. " * 60)
        QgsApplication.processEvents()
        self.assertEqual(dialog.minimumSizeHint().width(), width)

    def test_unchecked_filter_values_store_a_state_so_their_boxes_are_drawn(self):
        dialog = self.create_dialog(self.make_layer(3))
        dialog.open_field_filter("name")
        row = dialog.filter_rows[0]
        row.value.addItem("extra")
        row.choices.refresh_choices()
        items = row.choices.items
        self.assertIn("extra", items)
        self.assertTrue(all(item.data(Qt.ItemDataRole.CheckStateRole) is not None for item in items.values()))
        short = row.choices.list.height()
        row.value.addItems(["more %d" % i for i in range(20)])
        row.choices.refresh_choices()
        self.assertGreater(row.choices.list.height(), short)
        self.assertLessEqual(row.choices.list.height(), 260)
        row.widget.hide()

    def test_numbers_align_right_and_edited_cells_are_marked(self):
        from qgis.PyQt.QtWidgets import QStyleOptionViewItem
        edited_role = sys.modules[self.plugin.FilterHeader.__module__].EDITED_ROLE
        layer = QgsVectorLayer("None?field=label:string&field=amount:double", "aligned", "memory")
        feature = QgsFeature(layer.fields())
        feature.setAttributes(["A", 1.5])
        layer.dataProvider().addFeatures([feature])
        dialog = self.create_dialog(layer)
        for column, expected in ((0, Qt.AlignmentFlag.AlignLeft), (1, Qt.AlignmentFlag.AlignRight)):
            option = QStyleOptionViewItem()
            dialog.table.itemDelegateForColumn(column).initStyleOption(option, dialog.table.model().index(0, column))
            self.assertTrue(option.displayAlignment & expected)
        dialog.edit_cb.setChecked(True)
        dialog.table.item(0, 0).setText("B")
        self.assertTrue(dialog.table.item(0, 0).data(edited_role))
        self.assertFalse(dialog.table.item(0, 1).data(edited_role))
        layer.undoStack().undo()
        dialog.soft_refresh()
        self.wait_for_results(dialog)
        self.assertFalse(dialog.table.item(0, 0).data(edited_role))

    def test_date_statistics_report_first_and_last_dates(self):
        layer = QgsVectorLayer("None?field=day:date&field=name:string", "date range", "memory")
        for day in (QDate(2025, 5, 1), QDate(2024, 2, 3), None):
            feature = QgsFeature(layer.fields())
            feature.setAttributes([day, "a"])
            layer.dataProvider().addFeatures([feature])
        task = SimpleNamespace(isCanceled=lambda: False)
        result = self.plugin.collect_column_statistics(
            task, QgsVectorLayerFeatureSource(layer), [(0, False), (1, False)], [f.id() for f in layer.getFeatures()])
        self.assertEqual(result["summaries"][0][6]["range"], ("2024-02-03", "2025-05-01"))
        self.assertNotIn("range", result["summaries"][1][6])

    def test_size_arrows_are_visible_and_clickable_in_both_themes(self):
        from qgis.PyQt.QtTest import QTest
        from qgis.PyQt.QtWidgets import QStyle, QStyleOptionSpinBox
        parent = self.create_dialog(self.make_layer(1))
        for theme in ("light", "dark"):
            with self.subTest(theme=theme):
                settings = self.plugin.SettingsDialog(parent, parent.font_family, 10, theme, parent.pinned)
                self.addCleanup(settings.deleteLater)
                settings.show()
                QgsApplication.processEvents()
                spin = settings.font_size_spin
                option = QStyleOptionSpinBox()
                spin.initStyleOption(option)
                up = spin.style().subControlRect(QStyle.ComplexControl.CC_SpinBox, option, QStyle.SubControl.SC_SpinBoxUp, spin)
                down = spin.style().subControlRect(QStyle.ComplexControl.CC_SpinBox, option, QStyle.SubControl.SC_SpinBoxDown, spin)
                image = spin.grab().toImage()
                for rect in (up, down):
                    self.assertGreater(rect.width(), 0)
                    self.assertGreater(rect.height(), 0)
                    center = rect.adjusted(3, 2, -3, -2)
                    colors = {image.pixelColor(x, y).rgba() for x in range(center.left(), center.right() + 1)
                              for y in range(center.top(), center.bottom() + 1)}
                    self.assertGreater(len(colors), 1, "Arrow area is blank")
                QTest.mouseClick(spin, Qt.MouseButton.LeftButton, pos=up.center())
                self.assertEqual(spin.value(), 11)
                QTest.mouseClick(spin, Qt.MouseButton.LeftButton, pos=down.center())
                self.assertEqual(spin.value(), 10)
                settings.close()

    def test_multiple_values_match_any_barangay_and_combine_with_second_filter(self):
        layer = QgsVectorLayer("None?field=barangay:integer&field=status:string", "multiple", "memory")
        for barangay, status in ((1, "Open"), (2, "Closed"), (2, "Open"), (3, "Open")):
            feature = QgsFeature(layer.fields())
            feature.setAttributes([barangay, status])
            layer.dataProvider().addFeatures([feature])
        dialog = self.create_dialog(layer)
        dialog.open_field_filter("barangay")
        dialog.filter_rows[0].widget.hide()
        dialog.field1.setCurrentText("barangay")
        dialog.op1.setCurrentText("Equals")

        dialog.value1.set_selected_values(["1", "2"])
        dialog.refresh_dependent_values()
        self.wait_for_results(dialog)
        self.assertEqual(dialog.value1.selected_values, ["1", "2"])
        self.assertEqual(len(dialog.result_ids), 3)
        self.assertIn('"barangay" IN (1, 2)', dialog.build_expr())
        dialog.open_field_filter("status")
        dialog.filter_rows[1].widget.hide()
        dialog.field2.setCurrentText("status")
        dialog.value2.setEditText("Open")
        dialog.run_search()
        self.wait_for_results(dialog)
        self.assertEqual(len(dialog.result_ids), 2)
        self.assertIn(' AND ', dialog.build_expr())
        dialog.soft_refresh()
        self.wait_for_results(dialog)
        self.assertEqual(dialog.value1.selected_values, ["1", "2"])
        self.assertEqual(len(dialog.result_ids), 2)
        dialog.clear_filters()
        self.wait_for_results(dialog)
        self.assertEqual(dialog.filter_rows, [])

    def test_equals_popup_search_and_missing_values(self):
        parent = self.create_dialog(self.make_layer(3))
        parent.open_field_filter("name")
        parent.filter_rows[0].widget.hide()
        parent.field1.setCurrentText("name")
        combo = parent.value1
        combo.showPopup()
        popup = combo.checkbox_popup
        self.assertTrue(popup.isVisible())
        popup.search.setText("99")
        popup.add_typed_value()
        self.assertEqual(combo.selected_values, ["99"])
        self.assertTrue(popup.isVisible())
        self.assertIn("99", popup.items)
        popup.items[None].setCheckState(Qt.CheckState.Checked)
        self.assertEqual(combo.selected_values, [])
        self.assertEqual(combo.currentText(), self.plugin.ALL_VALUES)
        popup.hide()

    def test_dynamic_filter_rows_apply_all_constraints_and_remove_cleanly(self):
        layer = QgsVectorLayer("None?field=a:integer&field=b:string&field=c:integer&field=d:string", "dynamic", "memory")
        for attrs in ([1, "Open", 20, "Yes"], [2, "Open", 20, "No"], [2, "Open", 5, "Yes"], [3, "Open", 20, "Yes"]):
            feature = QgsFeature(layer.fields())
            feature.setAttributes(attrs)
            layer.dataProvider().addFeatures([feature])
        parent = self.create_dialog(layer)
        parent.add_filter_row()
        parent.add_filter_row()
        third = parent.add_filter_row()
        fourth = parent.add_filter_row()
        parent.filter_rows[0].field.setCurrentText("a")
        parent.filter_rows[0].value.set_selected_values(["1", "2"])
        parent.filter_rows[1].field.setCurrentText("b")
        parent.filter_rows[1].value.set_selected_values(["Open"])
        third.field.setCurrentText("c")
        third.operator.setCurrentText("Greater than")
        third.value.setEditText("10")
        fourth.field.setCurrentText("d")
        fourth.value.set_selected_values(["Yes"])
        parent.refresh_dependent_values()
        self.wait_for_results(parent)
        self.assertEqual(len(parent.filter_rows), 4)
        self.assertEqual(len(parent.result_ids), 1)
        parent.remove_filter_row(fourth)
        self.wait_for_results(parent)
        self.assertEqual(len(parent.result_ids), 2)
        for row in list(parent.filter_rows[1:]):
            parent.remove_filter_row(row)
        self.assertEqual(len(parent.filter_rows), 1)
        parent.remove_filter_row(parent.filter_rows[0])
        self.assertEqual(len(parent.filter_rows), 0)
        for _ in range(8):
            parent.add_filter_row()
        self.assertEqual(len(parent.filter_rows), 8)
        parent.clear_filters()
        self.wait_for_results(parent)
        self.assertEqual(len(parent.result_ids), 4)
        self.assertTrue(all(not row.value.selected_values for row in parent.filter_rows))

    def test_equals_checkboxes_keep_dropdown_open_for_multiple_clicks(self):
        from qgis.PyQt.QtTest import QTest
        from qgis.PyQt.QtCore import QPoint
        parent = self.create_dialog(self.make_layer(3))
        parent.open_field_filter("name")
        parent.filter_rows[0].widget.hide()
        parent.field1.setCurrentText("name")
        combo = parent.value1
        combo.addItem("1")
        combo.addItem("2")
        combo.showPopup()
        popup = combo.checkbox_popup
        QgsApplication.processEvents()
        for value in ("1", "2"):
            item = popup.items[value]
            popup.list.scrollToItem(item)
            QgsApplication.processEvents()
            rect = popup.list.visualItemRect(item)
            QTest.mouseClick(popup.list.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(rect.left() + 8, rect.center().y()))
            self.assertIn(value, combo.selected_values)
            self.assertTrue(popup.isVisible())
        self.assertEqual(set(combo.selected_values), {"1", "2"})
        popup.hide()


if __name__ == "__main__":
    unittest.main()
