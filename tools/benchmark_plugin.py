"""Reproducible QGIS benchmark; run with QGIS Python, outside the test suite."""

import argparse
from array import array
import importlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root.parent))


def _active_cancel_task(cancel_after=250):
    calls = [0]

    def is_canceled():
        calls[0] += 1
        return calls[0] > cancel_after

    return SimpleNamespace(isCanceled=is_canceled)


def _measure_layer(app, module, layer, scenario, count, signal):
    from qgis.core import QgsProject, QgsRectangle, QgsVectorLayerFeatureSource

    task = SimpleNamespace(isCanceled=lambda: False)
    source = QgsVectorLayerFeatureSource(layer)
    fields = layer.fields()
    row = {
        'scenario': scenario,
        'rows': count,
        'fields': fields.count(),
        'spatial': layer.isSpatial(),
        'provider': layer.providerType(),
    }
    began = time.perf_counter()
    ids = module.collect_feature_ids(task, source, '')
    row['collect_ids_seconds'] = time.perf_counter() - began
    row['id_cache_bytes'] = sys.getsizeof(ids) + (0 if isinstance(ids, array) else sum(sys.getsizeof(fid) for fid in ids))
    began = time.perf_counter()
    module.collect_feature_ids(task, source, '', 'number', False)
    row['sort_seconds'] = time.perf_counter() - began
    if fields.count() >= 2:
        began = time.perf_counter()
        module.collect_feature_ids(task, source, '', 'label', True, extra_sorts=(('number', False),))
        row['multi_sort_seconds'] = time.perf_counter() - began
    columns = [(i, module.field_kind(fields[i]) in ('integer', 'number')) for i in range(fields.count())]
    began = time.perf_counter()
    module.collect_column_statistics(task, source, columns, ids)
    row['statistics_seconds'] = time.perf_counter() - began
    began = time.perf_counter()
    module.collect_feature_ids(SimpleNamespace(isCanceled=lambda: True), source, '')
    row['precanceled_seconds'] = time.perf_counter() - began
    began = time.perf_counter()
    module.collect_feature_ids(_active_cancel_task(250), source, '')
    row['active_cancel_seconds'] = time.perf_counter() - began
    if layer.isSpatial():
        began = time.perf_counter()
        module.collect_feature_ids(task, source, '', filter_rect=QgsRectangle(0, 0, 20, 20))
        row['extent_filter_seconds'] = time.perf_counter() - began
        origin = [ids[0]] if ids else []
        began = time.perf_counter()
        module.collect_nearby(task, source, origin, None, max_matches=101, max_candidates=50000)
        row['touching_seconds'] = time.perf_counter() - began
    QgsProject.instance().addMapLayer(layer)
    iface = SimpleNamespace(activeLayer=lambda: layer, currentLayerChanged=signal)
    dialog = module.FinderDialog(iface)
    began = time.perf_counter()
    dialog.refresh()
    deadline = time.monotonic() + 120
    while dialog.query_task is not None and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.001)
    if dialog.result_ids is None:
        raise RuntimeError(dialog.status.text())
    row['first_page_seconds'] = time.perf_counter() - began
    began = time.perf_counter()
    dialog.change_page(1)
    row['next_page_seconds'] = time.perf_counter() - began
    dialog.shutdown()
    QgsProject.instance().removeMapLayer(layer.id())
    app.processEvents()
    return row


def main():
    from qgis.core import Qgis, QgsApplication, QgsFeature, QgsGeometry, QgsVectorLayer
    from qgis.PyQt.QtCore import QSettings

    parser = argparse.ArgumentParser()
    parser.add_argument('--sizes', type=int, nargs='+', default=[10000, 100000, 1000000])
    parser.add_argument('--scenarios', choices=('narrow', 'wide', 'spatial'), nargs='+', default=['narrow'])
    parser.add_argument('--wide-columns', type=int, default=40)
    parser.add_argument('--output', type=Path, default=root / 'dist' / 'benchmark.json')
    args = parser.parse_args()
    app = QgsApplication([], False)
    app.initQgis()
    module = importlib.import_module(root.name + '.quicktable.layer_filter')
    signal = SimpleNamespace(connect=lambda slot: None, disconnect=lambda slot: None)
    measurements = []
    with tempfile.TemporaryDirectory(prefix='quicktable-benchmark-') as profile:
        QSettings.setDefaultFormat(QSettings.Format.IniFormat)
        QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, profile)
        QSettings().setValue('LayerFilter/pageSize', 500)
        for scenario in args.scenarios:
            for count in args.sizes:
                if scenario == 'narrow':
                    layer = QgsVectorLayer('None?field=number:integer&field=label:string', 'benchmark', 'memory')
                    for start in range(0, count, 5000):
                        batch = []
                        for number in range(start, min(start + 5000, count)):
                            feature = QgsFeature(layer.fields())
                            feature.setAttributes([number, 'category_' + str(number % 100)])
                            batch.append(feature)
                        layer.dataProvider().addFeatures(batch)
                elif scenario == 'wide':
                    extra = '&'.join('field=col{}:string'.format(i) for i in range(args.wide_columns - 2))
                    layer = QgsVectorLayer('None?field=number:integer&field=label:string&' + extra, 'benchmark_wide', 'memory')
                    for start in range(0, count, 2000):
                        batch = []
                        for number in range(start, min(start + 2000, count)):
                            feature = QgsFeature(layer.fields())
                            feature.setAttributes([number, 'category_' + str(number % 100)] +
                                                  ['val_{}_{}'.format(i, number % 50) for i in range(args.wide_columns - 2)])
                            batch.append(feature)
                        layer.dataProvider().addFeatures(batch)
                else:
                    layer = QgsVectorLayer('Polygon?crs=EPSG:3857&field=number:integer&field=label:string',
                                           'benchmark_spatial', 'memory')
                    side = max(1, int(count ** 0.5))
                    for start in range(0, count, 2000):
                        batch = []
                        for number in range(start, min(start + 2000, count)):
                            x, y = number % side, number // side
                            feature = QgsFeature(layer.fields())
                            feature.setAttributes([number, 'zone_' + str(number % 50)])
                            feature.setGeometry(QgsGeometry.fromWkt(
                                'POLYGON (({0} {1}, {2} {1}, {2} {3}, {0} {3}, {0} {1}))'.format(x, y, x + 1, y + 1)
                            ))
                            batch.append(feature)
                        layer.dataProvider().addFeatures(batch)
                row = _measure_layer(app, module, layer, scenario, count, signal)
                measurements.append(row)
                print(json.dumps(row), flush=True)
    app.exitQgis()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({'qgis': Qgis.QGIS_VERSION, 'platform': sys.platform,
        'measurements': measurements}, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
