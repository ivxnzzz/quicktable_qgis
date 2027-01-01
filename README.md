# ⚡ QuickTable

**A faster attribute table for QGIS.** Search, filter, edit and export vector-layer attributes in one window, even for tables without geometry.

**Version 3.10** · QGIS 3.44+ (3.x) · [Install](#-install) · [Quick start](#-quick-start) · [Report a bug](https://github.com/ivxnzzz/quicktable_qgis/issues) · [Buy me a coffee ☕](https://buymeacoffee.com/ivxnzzz)

![QuickTable main window with column statistics, edit mode and Features Preview turned on](https://raw.githubusercontent.com/ivxnzzz/quicktable_qgis/main/docs/images/quicktable-interface.png)

## ✨ What you can do

| Task | How QuickTable helps |
|---|---|
| **Find records** | Search every attribute at once, filter by column, and match several values in one filter. |
| **Save your setup** | Save and restore the search, filters, sorting and visible columns for each layer. |
| **Edit in bulk** | Change cells, bulk edit, autofill, find and replace, or calculate with QGIS expressions. Undo works until you save. |
| **See nearby features** | Select a feature to see it on a small map with the features that touch it. |
| **Understand columns** | See distinct and missing values, histograms, top values and date ranges for your filtered results. |
| **Export** | Copy rows for Excel or export CSV, using only the columns you can see. |

## 📦 Install

1. In QGIS, open **Plugins → Manage and Install Plugins**.
2. In **All**, search for **QuickTable**.
3. Select it and click **Install Plugin**, or **Upgrade Plugin** if you already have it.
4. Restart QGIS after updating.

QuickTable needs QGIS **3.44 or later in the 3.x series**. QGIS 4 is not supported. No extra Python packages are needed.

To install from a ZIP instead, download `quicktable_latest-3.10.zip` from the [latest release](https://github.com/ivxnzzz/quicktable_qgis/releases/latest), then choose **Install from ZIP** and select it. Do not use the "Source code" files.

## 🚀 Quick start

1. **Open it** from the toolbar or the Plugins menu, then choose a layer. The arrow beside the toolbar button opens QuickTable with only the selected features, the features visible on the map, or your unsaved edits.
2. **Narrow the list.** Type in **Search all attributes**, or use the **Filter** box under a column name.
3. **Sort** by clicking a column name. `Shift`-click more names to sort by several columns.
4. **Select rows** to select the same features in QGIS, then use the **Zoom to selected** icon to find them on the map.
5. **Edit** by turning on **Edit mode** and double-clicking a cell. Click **Save edits** when you are done.

| Shortcut | Action |
|---|---|
| `Ctrl+F` | Search |
| `Ctrl+C` | Copy rows |
| `Ctrl+Z` / `Ctrl+Y` | Undo / redo |
| `Ctrl+S` | Save edits |

## 🔎 Filter and save views

| Pick values | Set a range |
|---|---|
| ![Column filter with two land use values checked](https://raw.githubusercontent.com/ivxnzzz/quicktable_qgis/main/docs/images/filter-values.png) | ![Number filter for values between 1500 and 2000](https://raw.githubusercontent.com/ivxnzzz/quicktable_qgis/main/docs/images/filter-between.png) |

- **Conditions:** Equals, Contains, Greater than, Less than, Between, Is empty and Is not empty.
- **Several values:** With **Equals**, check as many values as you need. A record matches if it has any of them.
- **Several columns:** Filters on different columns are combined, and the search box narrows the results further.
- **Literal text:** Search and Contains treat `%` and `_` as ordinary characters.
- **Display options:** The same menu wraps long text and changes how numbers are shown. Stored values do not change.

Use **Saved filters** to keep a setup for later, and **Clear filters** to start again. Clearing keeps your map selection.

## 🎯 Work with selections

![QuickTable showing only the selected features, with the list frozen](https://raw.githubusercontent.com/ivxnzzz/quicktable_qgis/main/docs/images/selected-features.png)

- **Choose what is listed:** All features, Selected features, Visible on map, or Edited and new.
- **Freeze list** keeps the selected features listed while you click them one at a time.
- **Lock selection** keeps the current selection while you click rows or edit cells.
- **Multi-select** adds or removes rows with a click, without holding `Ctrl`.

## ✏️ Edit attributes

![Edit mode with three rows selected and one changed cell outlined](https://raw.githubusercontent.com/ivxnzzz/quicktable_qgis/main/docs/images/edit-mode.png)

Turn on **Edit mode** to show the editing tools. Changed cells are outlined until you save them.

| Tool | What it does | Works on |
|---|---|---|
| **Bulk edit** | Sets one field to the same value | Selected rows on the page |
| **Autofill** | Repeats a value or list, counts up in steps, or sets NULL | Selected rows on the page, or the whole page |
| **Find and replace** | Replaces text in one or all writable text columns | Selected rows, filtered results or the entire layer |
| **Calculate** | Fills a field from a QGIS expression | Selected rows on the page, the whole page or all filtered results |
| **Fields** | Adds or deletes fields, if the layer allows it | The whole layer |

Bulk edit, Autofill, Find and replace, and Calculate all show a preview before anything changes:

| Find and replace | Calculate field |
|---|---|
| ![Find and replace with a before and after preview](https://raw.githubusercontent.com/ivxnzzz/quicktable_qgis/main/docs/images/find-and-replace.png) | ![Calculate field with an expression and a before and after preview](https://raw.githubusercontent.com/ivxnzzz/quicktable_qgis/main/docs/images/calculate-field.png) |
| **Bulk edit** | **Autofill** |
| ![Bulk edit with a before and after preview](https://raw.githubusercontent.com/ivxnzzz/quicktable_qgis/main/docs/images/bulk-edit.png) | ![Autofill set to a number sequence](https://raw.githubusercontent.com/ivxnzzz/quicktable_qgis/main/docs/images/autofill.png) |

> [!IMPORTANT]
> **Discard edits** affects the whole layer, including unsaved edits made elsewhere in QGIS.

To set a cell to NULL or to empty text, right-click it while Edit mode is on. QuickTable treats the two as different values.

## 🗺️ Features Preview

Turn on **Features Preview**, then select a feature. It appears in green with the features that touch it. Touching features outside the current table or visible map have a dashed amber outline.

- **Move around:** Drag to pan and scroll to zoom.
- **Jump to a row:** Click a feature on the preview to select it and go to its row, even on another page.
- **Show labels:** Choose a field under **Labels**, such as a lot number.

The preview never filters the table. It stops after 100 touching features or 50,000 checked candidates.

## 📊 Statistics and export

Turn on **Statistics** to summarize each visible column across all filtered results, not only the current page.

**Export CSV** can save the selected rows on the page, the whole page or all filtered results. **Copy rows** uses the selected rows on the page, or the whole page if nothing is selected. Both use only visible columns and protect spreadsheets from text that looks like a formula. NULL and empty text become blank cells.

## 🌗 Light or dark

![QuickTable main window in the dark theme](https://raw.githubusercontent.com/ivxnzzz/quicktable_qgis/main/docs/images/quicktable-dark.png)

Open **Settings** to change the theme, font and text size, or to keep QuickTable on top of other windows.

<img src="https://raw.githubusercontent.com/ivxnzzz/quicktable_qgis/main/docs/images/settings.png" width="440" alt="Settings window with font, theme and window options">

## 🛠️ Development

Run these from the repository root. Use **QGIS's Python environment** for the integration suite and the package smoke test.

```sh
python -m unittest discover -s tests -v
python tests/run_qgis_tests.py
python tools/package_plugin.py
python tools/smoke_package.py
```

The build creates `dist/quicktable_latest-3.10.zip`. Automated checks have been run on **Windows with QGIS 3.44.12**. Linux and macOS are unverified.

GitHub Actions runs `python3 tests/run_qgis_tests.py --skip-postgis`. To include the PostGIS test locally, set `QUICKTABLE_TEST_POSTGIS_URI` to a disposable database and `QUICKTABLE_REQUIRE_POSTGIS=1`.

See the [remediation guide](https://github.com/ivxnzzz/quicktable_qgis/blob/main/docs/remediation-guide.md) and [performance notes](https://github.com/ivxnzzz/quicktable_qgis/blob/main/docs/performance.md) for validation details and limits.

<details>
<summary>Folder structure</summary>

```text
quicktable_qgis/
├── __init__.py                  # QGIS plugin classFactory entry point
├── metadata.txt                 # QGIS plugin metadata and changelog
├── README.md                    # Documentation
├── LICENSE                      # GNU GPL v2 or later
├── quicktable/                  # Plugin implementation modules
│   ├── __init__.py
│   ├── layer_filter.py          # Plugin orchestration, toolbar scopes, and main dialog UI
│   ├── compact_filters.py       # Column headers, statistics strip, and cell presentation
│   ├── filter_widgets.py        # Multi-select checkable Equals dropdown popup
│   ├── filter_logic.py          # Filter expression builder (Qt/QGIS independent)
│   ├── filter_utils.py          # Numeric conversions and spreadsheet serialization
│   ├── editing.py               # Typed attribute conversion and layer-constraint validation
│   ├── data_analysis.py         # Literal text replacement helpers
│   ├── numeric_statistics.py    # Exact integer and bounded-memory Decimal totals
│   ├── pagination.py            # Page boundary calculations
│   ├── preview_panel.py         # Interactive Features Preview sidebar and map-anchored labels
│   ├── table_actions.py         # Schema management and batch editing actions
│   ├── dialogs.py               # Settings, field, bulk edit, find/replace, and autofill dialogs
│   ├── tasks.py                 # Background QgsTask workers (query, stats, nearby, replace)
│   ├── exporting.py             # Background CSV snapshot exporter
│   ├── themes.py                # Light/dark themes, stylesheets, and SVG/PNG icon helpers
│   └── widgets.py               # Shared buttons, labels, preview tables, and dialog layout
├── icons/                       # Toolbar PNG and theme-aware SVG UI icons
├── docs/
│   ├── performance.md           # Benchmarks, controls, and scale limits
│   ├── remediation-guide.md     # Validation and hardening notes
│   └── images/                  # README images
├── tests/
│   ├── run_qgis_tests.py        # Offscreen QGIS test runner
│   ├── test_qgis_integration.py # End-to-end UI and workflow integration tests
│   ├── priority_checks.py       # Regression checks for core features
│   ├── provider_checks.py       # Disk-provider and opt-in PostGIS tests
│   └── test_*.py                # Pure-Python unit tests
├── tools/
│   ├── package_plugin.py        # Build and verify quicktable_latest-<version>.zip
│   ├── smoke_package.py         # Isolated ZIP load, query, render, and unload smoke check
│   └── benchmark_plugin.py      # Standalone local QGIS benchmark script
├── dist/                        # Built plugin ZIP archives
└── .github/workflows/
    └── verify.yml               # Automated CI test and package workflow
```

</details>

## 💬 Support & license

Report bugs or request features through [GitHub Issues](https://github.com/ivxnzzz/quicktable_qgis/issues). Include your QGIS version, operating system and the steps to reproduce the problem.

If QuickTable saves you time, you can buy me a coffee:

[![Buy me a coffee](https://img.shields.io/badge/Buy%20me%20a%20coffee-FFDD00?logo=buymeacoffee&logoColor=black)](https://buymeacoffee.com/ivxnzzz)

Images are design previews with made-up sample data, so small details may differ from your window.

© 2026 Iven Paul Rolloque · [GNU GPL v2 or later](LICENSE) · Distributed without warranty.
