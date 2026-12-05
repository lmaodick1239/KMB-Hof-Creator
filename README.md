# KMB HOF Creator

A desktop GUI application for generating **Hanover** and **Gorba** HOF (IBIS) files for KMB bus routes in OMSI 2, along with matching **GX7767** display textures, multi-language stop announcement audio, fare resolution, and a JSON generation manifest.

---

## Features

- **HOF & Database Generation**: Exports v1 (human-readable), v2 (tab-separated), and SQLite (`.db`) HOF files with ERIC encoding and GX-compatible `[infosystem_busstop_list]` blocks.
- **Multi-Route Queue**: Queue multiple routes, bounds, and service variants for a single combined export with automatic direction pairing and DDU route labeling.
- **Display Textures (9 Families)**: Generates LED (8-word, 6-word, paper sign) and DPIP (8-word, 3-stop, 5-stop, Long Route, Long Color, Long Dot, Long Stop List) textures in the `GX7767Electronics/GX7767_GPSHoilun/` layout.
- **Multi-Language Audio**: Assembles Cantonese → English → Mandarin announcement WAVs with automatic caching and concurrent clip preparation.
- **Fare Resolution & Human Review**: Automatically fetches full fares and aligned section fares, with a built-in **Human Review** editor for overrides, fare-source remapping, and historical prices saved in `human-review.json`.
- **Asset Planning & Manifest**: Deduplicates shared assets across queued routes, checks for path conflicts before rendering, tracks progress accurately, and writes a complete `manifest.json` report.

---

## Requirements

- **OS**: Windows 10+ or Linux (Ubuntu 20.04+, Debian 11+, Fedora 35+, or equivalent)
- **Python**: 3.11 or later (Python 3.13+ installs `audioop-lts` automatically via `requirements.txt`)
- **FFmpeg** *(optional, required for audio generation)*:
  - **Windows**: `winget install -e --id Gyan.FFmpeg` or download from [ffmpeg.org](https://ffmpeg.org/download.html)
  - **Linux**: `sudo apt install ffmpeg` (Ubuntu/Debian) or `sudo dnf install ffmpeg` (Fedora)
  - Verify with `ffmpeg -version`. If FFmpeg is unavailable, HOF and texture generation still work.

Core Python dependencies (see [`requirements.txt`](requirements.txt)): `PySide6`, `Pillow`, `openpyxl`, `pydub`, `mutagen`, `requests`.

---

## Installation

> **Note:** Pre-built release binaries are not currently published. Run from source or build a standalone package locally.

### Run from Source

```bash
git clone https://github.com/lmaodick1239/KMB-Hof-Creator.git
cd KMB-Hof-Creator
```

Create and activate a virtual environment:

```powershell
# Windows (PowerShell)
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

```bash
# Linux
python3 -m venv .venv
source .venv/bin/activate
```

Install dependencies and launch the app:

```bash
pip install --upgrade pip
pip install -r requirements.txt
python -m app
```

### Build a Standalone Executable

The build scripts create a `.venv` if needed, install dependencies, and bundle the app with PyInstaller (`KMB-Hof-Creator.spec`) into `dist/KMB-Hof-Creator/`:

```powershell
# Windows (PowerShell)
.\build_windows.ps1
```

```bash
# Linux
./build_linux.sh
```

---

## Usage

### 1. Start a Project

1. Launch the app (`python -m app`).
2. On the welcome screen, choose the display system (**Hanover** or **Gorba**) and click **New Project**.
   *(Import Map, Open Database, and Open HOF are currently placeholders and not yet implemented.)*
3. Pick a **Project Folder**. The app creates and uses:
   - `<ProjectFolder>/audio/` — local source audio files (if used)
   - `<ProjectFolder>/assets/` — font and template files required for texture generation
4. Enter the Google Sheets workbook ID or URL when prompted (the default ID is prefilled). The workbook and fare feeds are fetched automatically with local cache fallback; if fare feeds cannot be reached, you can still proceed and enter fares locally.

### 2. Select & Queue Routes

1. Search and select a route in the route list.
2. Choose the **Bound** and **Route Type** (service variant) and inspect the stop preview.
3. Click **Add to List** to build a multi-route generation queue, or leave the queue empty to generate the currently selected service.

### 3. Review Fares (Optional)

Click **Human Review** beside the generation queue to inspect automatic vs. effective fares for queued services (or the currently selected service):

- Override the full fare for a specific direction and variant.
- Override boarding/section fares for exact stop occurrences (including repeated stop names).
- Remap a service to a different fare-source route and stop occurrences (for example, pointing a `31M` express variant to `31P` without renaming the exported route).
- Enter historical fares when no live feed route matches, with optional notes and service-period text.

Decisions are stored per project in `<ProjectFolder>/human-review.json` without modifying the workbook or cached feeds. Each fare field distinguishes three states: **Automatic**, **Entered value** (`0` is a valid fare), and **Unknown** (suppresses a known-wrong automatic value). If the workbook or fare source changes later, affected saved decisions are flagged as stale until reviewed again.

### 4. Choose Output Families & Generate

1. Check the output families to generate:
   - **HOF** (v1, v2, SQLite `.db`)
   - **Audio** (announcement `.wav` files)
   - **Textures**: LED 8-word, LED 6-word, DPIP 8-word, DPIP 3-stop, DPIP 5-stop, DPIP Long Route, DPIP Long Color, DPIP Long Dot, DPIP Long Stop List
2. Click **Generate**.
   - Preparation shows indeterminate progress; once the asset plan is built, the bar tracks unique jobs, conflict resolution, validation, and publication, reaching 100% after `manifest.json` is written.
   - If any non-fare HOF fields are unresolved, the **Review Unresolved** dialog prompts you to fill them in.
   - Inspect `<ProjectFolder>/manifest.json` for per-route outcomes, fare provenance, and any warnings or errors.

---

## Required Assets for Texture Generation

Licensed fonts and display templates are **not** included in this repository or in packaged builds. Before enabling texture output families, place the required files inside your project's asset folder (`<ProjectFolder>/assets/`):

### Fonts (`<ProjectFolder>/assets/fonts/`)

| File | Purpose |
| --- | --- |
| `MicrosoftJhengHei-Bold.ttf` | Chinese text rendering (Microsoft JhengHei Bold) |
| `NewKailun_MingLiU.ttf` | Traditional Chinese rendering (New Kailun MingLiU) |

> Obtain licensed copies separately. Files must be readable by Pillow (`PIL.ImageFont`).

### Templates (`<ProjectFolder>/assets/templates/`)

| Category | Required Files |
| --- | --- |
| **LED** | `pixel.png` |
| **DPIP Basic** | `rail.png`, `blank_3stop.png`, `base_5stop.png`, `end_5stop.png` |
| **DPIP Long** | `longRoute_Base.png`, `longColor_Base.png`, `longDot.png`, `longStop_Head.png`, `longStop_Stop.png`, `longStop_Pass.png`, `longStop_End.png`, `longStop_Row.png` |

If any required font or template is missing when textures are enabled, texture generation fails at preflight and reports the missing paths in `manifest.json`, while HOF and audio generation continue.

---

## Output Structure

Generated files are written into your selected `<ProjectFolder>`:

```text
<ProjectFolder>/
├── hof/
│   ├── <Route>_<Bound>_<Type>_hof_v1.hof        # Human-readable HOF
│   ├── <Route>_<Bound>_<Type>_hof_v2.hof        # Tab-separated HOF
│   └── <Route>_<Bound>_<Type>_hof.db            # SQLite HOF database
├── GX7767Electronics/GX7767_GPSHoilun/          # Matches GPShoilun.osc paths
│   ├── Sound/<RuntimeName>.wav
│   ├── Paper_Sign/<RuntimeName>.png
│   ├── mon/<RuntimeName>.bmp                    # LED 8-word
│   ├── 6mon/<RuntimeName>.bmp                   # LED 6-word
│   └── DPIP_data_Microsoft_JhengHei/
│       ├── 8_words_chi/<RuntimeName>.png
│       ├── 3_stop_mon/<RuntimeName>/01.png ...
│       ├── LONG_route/<RuntimeName>.png
│       ├── LONG_5_stop/<RuntimeName>/01.png ...
│       ├── LONG_base_color/<RuntimeName>.png
│       ├── LONG_stop_list/<RuntimeName>.png
│       └── LONG_dot/<RuntimeName>.png
├── human-review.json                            # Saved project fare overrides (when used)
└── manifest.json                                # Complete generation report
```

**Runtime naming**:
- Ordinary stops: workbook `name_en` (e.g., `Central Ferry Pier`)
- Welcome announcements: `~<trip_key>` (e.g., `~31_SL`)
- Thank-you announcements: `#<trip_key>` (e.g., `#31_SL`)

---

## Caching

- **Audio Cache**: Downloaded source clips and decoded lossless PCM WAVs are cached automatically across runs (up to 4 clips prepared concurrently). Local file edits invalidate the decoded cache automatically.
  - **Windows**: `%LOCALAPPDATA%\kmb-hof-creator\audio`
  - **Linux**: `$XDG_CACHE_HOME/kmb-hof-creator/audio` (default `~/.cache/kmb-hof-creator/audio`)
  - **Override**: Set `KMB_HOF_AUDIO_CACHE` before launching the app.
  - Contains `downloads/` and `decoded/`. There is no automatic expiry; close the app and delete the folder to reclaim disk space or re-fetch updated audio at the same URL.
- **Workbook & Fare Metadata Cache**: Cached locally (under `~/.cache/kmb-hof-creator/` and the system temp directory) so repeated runs and temporary outages fall back to the last validated copy.

---

## Technical Reference

<details>
<summary><strong>HOF Stop Deduplication &amp; Naming Rules</strong></summary>

- Generated bus stops share a single HOF entry when their Chinese/English display inputs, all three language timings, autoskip/display markers, comments, and fares for every shared direction match.
- Different stop IDs or audio filenames do not force new entries; merged entries export audio from the first recording. Outbound and inbound occurrences can share one entry with separate directional fares.
- Distinct variants get numeric suffixes starting at `2`, placed before a trailing `!` (e.g., `Central2!`); route references follow the resolved names/IDs while displayed text stays unchanged. These rules apply across routes accumulated in one generated HOF, but not when importing an existing HOF.
- Chinese names use `name_pth` when it is longer than `name_tc`; ties keep `name_tc`.
- `[infosystem_busstop_list]` lengths are computed at export time (RTID/route header + every current stop entry, including literal `blank`, excluding empty separator lines) with GX paired direction blocks and dotted terminators.

</details>

<details>
<summary><strong>DDU Route Ordering, Pairing &amp; Special Suffixes</strong></summary>

- Multi-route exports group by service variant in first-selected order. Opposite directions pair only within the same route and variant; unpaired variants remain separate with destination strings unchanged.
- Normal services keep their public route identifier. Special variants append a positive numeric suffix (`1`, `2`, `3`, …) to the full identifier in deterministic order (e.g., `E321`, `E32A1`, `40X1`, `249X1`), even when generated alone. Collisions with existing route labels advance the suffix.
- The manifest records the output label as `hof_route`, while fare lookup, asset trip identities, and workbook routes keep the original identifier. Numeric trip lookup codes remain separate for exact single-precision lookup and survive HOF/database reloads.

</details>

<details>
<summary><strong>Fare Matching &amp; Section Rules</strong></summary>

- Approved `JSON_BUS` GeoJSON supplies full fares automatically (section 1 in the DDU header). Only subsequent fare changes add dollar-prefixed ordinary-stop fields; repeated fares and autoskip records do not create new sections, and a final alighting stop omitted from an `N-1` fare array does not create an unresolved section.
- Section fares come from the supplemental route feed, a configured FARE source, or Human Review overrides (the government GeoJSON alone does not provide section fares).
- Supplemental matching uses official KMB bilingual stop metadata. Exact stop IDs take precedence; otherwise normalized English/Traditional Chinese names are aligned in route order (`SequenceMatcher`, 0.74 pair floor, 0.90 route score, 0.08 margin over alternatives), including origin/terminal `W`/`G` rows. Consecutive equivalent platforms group on the later platform unless an exact workbook ID matches an earlier one. Ambiguous matches stay unresolved rather than guessing.

</details>

<details>
<summary><strong>Audio Timing, Control Records (998/999) &amp; Welcome/Thank-You Screens</strong></summary>

- **Audio assembly**: Clips play Cantonese → English → Mandarin. Stop IDs without the `BLANK` prefix get a 1-second lead-in for Cantonese and English. Cantonese is padded to a whole second; English is padded to a whole second plus 1 extra second; available Mandarin keeps its 1-second lead-in. HOF language durations keep legacy values (`0`/`NS` when unavailable). Stop audio is exported only for autoskip identities; welcome/thank-you announcements use `~<trip key>.wav` and `#<trip key>.wav`.
- **Control records (998/999)**: Section (`_SECT`) and annotation records use autoskip HOF identities. `_SECT` records default both fare fields to `SectionFare` unless overridden numerically. LED8, LED6, and DPIP 8-word textures use ordinary stop paging rules (`@`, `|`, `>`, and 6-word-only `~`).
- **Welcome & thank-you**: Welcome textures prefer the exact `W` announcement record over the starting stop while keeping the trip identity filename. Generated English thank-you records display `THANK YOU@FOR TRAVELLING`.
- **Asset planning & PNG speed**: Runtime names resolve before collecting jobs across all selected routes so matching family inputs render once and supply every consuming route. Path conflicts (including multi-page collisions) are reported before rendering. Two workers run at a time with bounded pending jobs, and large 3-stop/5-stop DPIP PNGs use fast lossless compression (identical pixels, slightly larger files).

</details>

---

## Testing

Run the full test suite:

```bash
python -m pytest
```

Targeted suites:

```bash
# GUI smoke test (standalone)
python tests/smoke_test_gui.py

# Local verification of cached fare integration (set KMB_FARE_WORKBOOK to a local .xlsx)
KMB_FARE_WORKBOOK=/path/to/workbook.xlsx python -m pytest tests/test_cached_fare_integration.py
# Optional offline overrides: KMB_FARE_FEED and KMB_STOP_METADATA
```

### OMSI DDU Script Contract & Patch

To test generated HOFs against a local `ddu_pos.osc` using the bounded interpreter in `tests/omsi_ddu.py`:

```bash
python -m pytest -q tests/test_ddu_runtime_contract.py
```

The vehicle script must detect section fares in the selected direction and reset BCP fare digits before each parse. Those two fixes are in [`patches/ddu_pos.patch`](patches/ddu_pos.patch); apply once to an unpatched copy:

```bash
git apply --unidiff-zero --ignore-space-change --directory=gitignorefolder patches/ddu_pos.patch
```

*(For an installed OMSI vehicle, replace `gitignorefolder` with the vehicle's script directory.)*

---

## Project Structure

```text
KMB-Hof-Creator/
├── app/
│   ├── __main__.py                 # Entry point (`python -m app`)
│   ├── gui/                        # MainWindow, workers, review & add dialogs
│   └── kmb_hof/                    # Core pipeline
│       ├── assets/termini.json     # Terminus definitions
│       ├── textures/               # LED, DPIP Basic, and DPIP Long generators
│       ├── asset_jobs.py           # Asset job planning & conflict detection
│       ├── audio.py                # Audio caching & WAV assembly
│       ├── export_plan.py          # Multi-route pairing & DDU export planning
│       ├── fare_data.py            # GeoJSON & supplemental fare resolution
│       ├── generation.py           # End-to-end generation coordinator
│       ├── hof_builder.py          # HOF construction & deduplication
│       ├── human_review.py         # human-review.json storage & resolution
│       ├── models.py               # Data models
│       ├── naming.py               # Runtime & asset naming rules
│       ├── route_data.py           # Route/variant lookup
│       ├── stop_names.py           # ERIC / display name encoding
│       ├── termini.py              # Terminus utilities
│       └── workbook.py             # Excel workbook fetch, cache & parser
├── patches/ddu_pos.patch           # Optional fixes for local OMSI ddu_pos.osc
├── tests/                          # Unit, integration, contract & GUI tests
├── *.ui                            # Qt Designer UI forms
├── HOF.py                          # HOF v1/v2/SQLite parser & writer
├── KMB-Hof-Creator.spec            # PyInstaller spec
├── build_linux.sh                  # Linux PyInstaller build script
├── build_windows.ps1               # Windows PyInstaller build script
└── requirements.txt                # Python dependencies
```

---

## Troubleshooting

- **`No module named 'PySide6'`**: Activate `.venv` and run `pip install -r requirements.txt`.
- **UI file not found**: Ensure all `*.ui` files are present in the repository root (or distribution root for packaged builds).
- **FFmpeg not found**: Install FFmpeg and verify `ffmpeg -version` works in your terminal. HOF and textures still generate without it.
- **Texture generation fails at preflight**: Check `manifest.json` for missing font or template paths under `<ProjectFolder>/assets/fonts/` and `<ProjectFolder>/assets/templates/`.
- **Unresolved fares**: Open **Human Review** to inspect automatic vs. effective values and supply overrides or a different fare-source route.
- **Verbose logs**: Launch from a terminal (`python -m app` or `dist/KMB-Hof-Creator/KMB-Hof-Creator`) to view console output and tracebacks.

---

## License

This project is licensed under the **Mozilla Public License 2.0 (MPL-2.0)**. See [`LICENSE`](LICENSE) for details.
