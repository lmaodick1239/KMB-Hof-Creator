# KMB HOF Creator

A GUI application for generating Hanover and Gorba HOF (IBIS) files for KMB bus routes, with integrated texture generation, audio processing, and fare data integration.

## Features

- **Route Management**: Load KMB route data from Excel workbook or cached copies
- **HOF Generation**: Create Hanover or Gorba format HOF files with automatic ERIC encoding. Generated bus stops share an entry when their Chinese and English display inputs, all three language timings, autoskip/display markers, comments, and fares for every shared direction match. Different stop IDs and audio filenames do not force new entries; merged entries use the first recording for audio export. Outbound and inbound occurrences can share one entry with separate directional fares. Distinct variants receive numeric name suffixes starting at `2`, before a trailing `!` (for example, `Central2!`); route references follow the resolved names and IDs while displayed text stays unchanged. This also applies across routes accumulated in one generated HOF. These generated-stop naming rules are not applied when importing an existing HOF. Chinese names use `name_pth` when it is longer than `name_tc`; ties retain `name_tc`.
- **Fare Integration**: Automatic fare resolution from GeoJSON sources with section-level pricing. The DDU header carries the full fare (section 1); only subsequent fare changes carry dollar-prefixed ordinary-stop fields. Repeated fares and autoskip records do not add sections. A final alighting stop omitted from an N-1 fare array has no onward fare and does not create an unresolved section.
- **Texture Generation**: Generate 9 different display textures (DPIP Basic, DPIP Long, LED)
- **Asset Planning**: Resolve HOF runtime names before collecting all selected routes' audio and texture jobs. Matching family inputs render once and supply every consuming route and filename, including numeric variants for section fares or audio timing. Conflicting output paths are reported before rendering, including collisions with extra pages. Two workers execute at a time with at most two pending jobs; image resources close between items and pages. Each physical output publishes once while the manifest retains per-route outcomes. Identical trip inputs can share a trip key; different trip inputs retain the existing conflict report.
- **Audio Processing**: Multi-language audio with FFmpeg-powered normalization and timing preservation. Exported WAVs start with one second of silence. CHI and ENG clips each round up to whole seconds and receive one additional second of trailing silence; available ENG and PTH clips each receive one second of head padding. PTH has no trailing padding. Each HOF language duration counts its own clip and padding, with CHI also counting the initial second and fractional PTH seconds rounded up. Unavailable languages retain zero/`NS`; their silent slots count toward the next available language (or the final available language for trailing slots). This also applies to welcome and thank-you announcements. Stop audio is exported only for autoskip identities, not ordinary arrival variants. Welcome and thank-you announcements are also exported using their HOF trip identities (`~<trip key>.wav` and `#<trip key>.wav`).
- **Control Records (998/999)**: Section and annotation records use only autoskip HOF identities. Section (`_SECT`) records default both fare fields to `SectionFare`; explicit numeric fare overrides take precedence. LED8, LED6, and DPIP 8-word textures follow the same paging rules as ordinary stops, including `@`, `|`, `>`, and the six-word-only `~` separator.
- **Welcome Screens**: Welcome textures prefer the exact W announcement record over the starting stop, retaining the existing trip identity for filenames. Generated English thank-you records display `THANK YOU@FOR TRAVELLING`.
- **DDU Ordering**: Multi-route exports group by service variant in first-selected order. Opposite directions pair only within the same route and variant; unpaired variants remain separate, with destination strings unchanged. Normal service retains the public route identifier. Specials append a positive suffix to the complete identifier: `E321`, `E32A1`, `40X1`, or `249X1`; further specials receive `2`, `3`, and so on in deterministic variant order. This also applies when a special is generated alone. Existing route labels reserve their names, so collisions advance the suffix. The manifest records the output label as `hof_route`; fare lookup, asset trip identities and workbook routes remain original. Numeric trip lookup codes are kept separate where needed for exact single-precision lookup and survive HOF/database reloads. A vehicle's own fixed-width display may still limit how much of a long label it shows.
- **Human Review Editor**: Edit full fares, individual boarding/section fares, fare-source services and stop mappings; saved project corrections can replace missing or incorrect automatic values.
- **Comprehensive Manifest**: JSON output tracking every generated item with status and metadata
- **Generation Progress**: Preparation and job collection show indeterminate progress. Once the asset plan is ready, the bar counts completed unique jobs (shared inputs count once), resolved path conflicts, validation, and publication for single- and multi-route runs. Queued families do not advance it. Workers preserve the actual total, and the bar reaches 100% only after the manifest is written.

## Requirements

### System Requirements

- **Operating System**: Windows 10+ or Linux (Ubuntu 20.04+, Debian 11+, Fedora 35+, or equivalent)
- **Python**: 3.11 or later (for source installation)
- **Memory**: 4GB RAM minimum, 8GB recommended
- **Disk Space**: 500MB for application + generated outputs

### Python Dependencies

See `requirements.txt` for the complete list. Key dependencies:

- **PySide6** (>=6.5.0): Qt-based GUI framework
- **Pillow** (>=10.0.0): Image processing for texture generation
- **openpyxl** (>=3.1.0): Excel workbook parsing
- **pydub** (>=0.25.1): Audio processing
- **mutagen** (>=1.47.0): Audio metadata handling
- **requests** (>=2.31.0): HTTP requests for workbook/fare data fetching

### Optional Dependencies

- **FFmpeg**: Required for audio normalization and format conversion
  - Windows: Download from [ffmpeg.org](https://ffmpeg.org/download.html) or use `winget install FFmpeg.FFmpeg`
  - Linux: Install via package manager: `sudo apt install ffmpeg` (Ubuntu/Debian) or `sudo dnf install ffmpeg` (Fedora)
  - Verify installation: `ffmpeg -version`
  - **Note**: The application will detect FFmpeg availability and gracefully degrade if not present

## Installation

**Note**: Pre-built binaries are not currently available. Native platform builds and clean-install smoke tests are required before release packages can be published. See [Building from Source](#building-from-source) below.

### Run from Source

#### All Platforms

1. **Clone the repository**:
   ```bash
   git clone https://github.com/lmaodick1239/KMB-Hof-Creator.git
   cd KMB-Hof-Creator
   ```

2. **Create and activate virtual environment**:
   
   **Windows (PowerShell)**:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
   
   **Linux/macOS**:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```

3. **Install dependencies**:
   ```bash
   pip install --upgrade pip
   pip install -r requirements.txt
   ```

4. **Run the application**:
   ```bash
   python -m app
   ```

## Building from Source

### Windows Build

1. Ensure Python 3.11+ is installed
2. Open PowerShell in project directory
3. Run build script:
   ```powershell
   .\build_windows.ps1
   ```
4. Output will be in `dist/KMB-Hof-Creator/`
5. Create release package:
   ```powershell
   Compress-Archive -Path dist\KMB-Hof-Creator -DestinationPath KMB-Hof-Creator-Windows.zip
   ```

### Linux Build

1. Ensure Python 3.11+ is installed
2. Open terminal in project directory
3. Run build script:
   ```bash
   ./build_linux.sh
   ```
4. Output will be in `dist/KMB-Hof-Creator/`
5. Create release package:
   ```bash
   tar -czf KMB-Hof-Creator-Linux.tar.gz -C dist KMB-Hof-Creator
   ```

## Usage

### Workbook Management

The application requires a KMB route/stop workbook in Excel format:

- **Fetch Online**: Automatically download the latest workbook (requires workbook ID/URL)
- **Use Cached**: Load previously fetched workbook from cache
- **Load Local**: Select a local Excel file

**Cache Behavior**: 
- Cached workbooks are stored in the system's temporary directory
- Cache is automatically validated and refreshed when stale
- Manual refresh available via "Fetch Workbook" button

### Route Selection

1. **Select Route**: Choose from loaded routes (e.g., "101", "81C", "N270")
2. **Select Bound**: Choose direction (I - Inbound, O - Outbound, S - Special)
3. **Select Terminus**: Choose destination terminus

### Output Configuration

1. **HOF Type**: Select Hanover or Gorba format
2. **Output Folder**: Choose destination for generated files
3. **Output Families**: Select which outputs to generate:
   - **HOF File**: Main IBIS data file
   - **Textures**: Display images (DPIP Basic, DPIP Long, LED)
   - **Audio**: Multi-language announcements (requires source audio files)
   - **Manifest**: JSON summary of all outputs

### Generation

1. Click **Generate** to start
2. Progress tracked in status window
3. Review unresolved fields if prompted
4. Check manifest JSON for detailed results

Large 3-stop and 5-stop DPIP PNGs use fast lossless compression. Their pixels are unchanged, but the files can be larger than with standard PNG compression.

### Sound Cache

Audio caching is automatic. HOF generation prepares each unique sound once, with up to four clips processed concurrently, and reuses the resulting timings. Downloaded source files persist across application restarts, and decoded clips are stored as lossless PCM WAVs shared by HOF timing checks and announcement generation. Repeated runs avoid downloading and decoding unchanged clips; source WAVs use their existing fast read path. Replacing or editing a local source invalidates its decoded cache. Cache writes are atomic, and an unavailable decoded cache falls back to reading the source normally.

Default cache locations:

- **Windows**: `%LOCALAPPDATA%/kmb-hof-creator/audio`
- **Linux**: `$XDG_CACHE_HOME/kmb-hof-creator/audio`, or `~/.cache/kmb-hof-creator/audio` when unset
- **Override**: Set `KMB_HOF_AUDIO_CACHE` to a writable directory before launching the application.

The cache contains `downloads` and `decoded` subdirectories and is separate from exported assets. It grows as new sounds are used; there is no automatic expiry. Close the application and delete the cache directory to reclaim space or fetch updated audio served at the same URL. It will be recreated on the next run. FFmpeg is still required for audio generation.

### Fare Data

- **Automatic Full Fare**: Approved JSON_BUS GeoJSON supplies route full fare automatically. The supplemental route feed can resolve destination aliases using the actual terminal stop when stop IDs use different namespaces. Fare alignment includes origin and terminal stops represented by W/G announcement rows, so their absence from the ordinary-stop list does not discard section fares. Other stop-count mismatches remain unresolved.
- **Section Fares**: A safely aligned supplemental feed, a separately configured FARE source, or an explicit human correction can supply section amounts. The government GeoJSON source alone does **not** supply section FARE records.
- **Unresolved Section Fares**: Missing or ambiguous amounts remain visible in the manifest. An explanation or a note about a cancelled service does not supply a price.
- **Manual Review**: Human corrections take precedence over automatic values for their exact direction, variant and stop occurrence, including when an automatic value was already populated.

### Human Review

Open **Human review** beside the generation queue to inspect the queued services, or the currently selected service when the queue is empty. The editor shows automatic and effective values and lets you enter corrections directly:

- Set a full fare for one direction and variant.
- Set boarding/section amounts for exact stop occurrences, including repeated stop names.
- Choose a different fare-source service and exact source-stop occurrences when background knowledge identifies the correct mapping. For example, a 31M express variant can use 31P as its fare source without renaming its exported service.
- Enter historical prices even when no current source route matches. Optional notes, references and service-period text document the decision.

**Automatic**, **an entered value**, and **unknown** are distinct states. Zero is a real fare. Restoring automatic removes the override; setting unknown suppresses an automatic amount the reviewer knows is wrong. Correcting a section boundary updates the fare of its following ordinary stop, rather than creating a conflicting second price for the same occurrence.

Corrections are saved in `human-review.json` in the project folder and reused on later runs. They are scoped to the workbook and exact service/occurrence; a changed workbook or selected source makes affected saved decisions stale until deliberately reviewed again. Editing one service does not rebind other stale reviews. Cached feeds and the original workbook are not rewritten.

Save corrections to retain them without exporting, or save and regenerate through the background worker. HOF/DDU prices, section-boundary preview and manifest use the same effective corrections. The manifest retains automatic/source values, effective values and human provenance. A saved explanation alone leaves a missing fare unresolved. The existing unresolved-HOF-field dialog remains available for other missing fields.

### Output Structure

Generated outputs follow this structure:

```
<OutputFolder>/
├── hof/
│   ├── <Route>_<Bound>_<Type>_hof_v1.hof    # Human-readable HOF format
│   ├── <Route>_<Bound>_<Type>_hof_v2.hof    # Tab-separated HOF format  
│   └── <Route>_<Bound>_<Type>_hof.db        # SQLite HOF database
├── GX7767Electronics/GX7767_GPSHoilun/
│   ├── Sound/
│   │   └── <RuntimeName>.wav                # Audio files (from workbook name_en)
│   ├── Paper_Sign/
│   │   └── <RuntimeName>.png                # LED paper signs
│   ├── mon/                                 # LED 8-word displays
│   │   └── <RuntimeName>.bmp
│   ├── 6mon/                                # LED 6-word displays
│   │   └── <RuntimeName>.bmp
│   └── DPIP_data_Microsoft_JhengHei/
│       ├── 8_words_chi/                     # DPIP 8-word displays
│       │   └── <RuntimeName>.png
│       ├── 3_stop_mon/<RuntimeName>/        # DPIP 3-stop pages
│       │   ├── 01.png
│       │   └── 02.png
│       ├── LONG_route/                      # DPIP long route displays
│       │   └── <RuntimeName>.png
│       ├── LONG_5_stop/<RuntimeName>/       # DPIP 5-stop pages
│       │   ├── 01.png
│       │   └── 02.png
│       ├── LONG_base_color/
│       │   └── <RuntimeName>.png
│       ├── LONG_stop_list/
│       │   └── <RuntimeName>.png
│       └── LONG_dot/
│           └── <RuntimeName>.png
├── human-review.json                        # Saved project corrections, when used
└── manifest.json                            # Complete generation report
```

**HOF infosystem lists**: v1 and v2 exports follow GX's paired direction blocks and dotted terminator. Each `[infosystem_busstop_list]` length counts the RTID/route header plus every current stop entry, including a literal `blank` entry when present; separator empty lines are not counted. Counts are derived at export time so list edits cannot leave a stale length.

**Runtime Naming**: 
- Ordinary stops use `name_en` from workbook (e.g., "Central Ferry Pier")
- Welcome messages use `~<route>_<terminus-code>` (e.g., "~31_SL")
- Thank-you messages use `#<route>_<terminus-code>` (e.g., "#31_SL")

**OMSI Integration**: The `GX7767Electronics/GX7767_GPSHoilun/` structure matches the paths expected by the GX7767 electronics scripts (`GPShoilun.osc`). Old generic `led8/` and `dpip_3stop/` folders are not generated.

**Fare matching**: Supplemental route fares use official KMB bilingual stop metadata, fetched with a bounded timeout and a validated last-known-good cache in `~/.cache/kmb-hof-creator/` (or the supplied cache directory). Exact stop IDs take precedence. When workbook IDs differ, normalized English/Traditional Chinese names are aligned in route order with stdlib `SequenceMatcher`; every stop must match, with a 0.74 pair floor, 0.90 route score, and 0.08 margin over alternative alignments. This distinguishes normal/via-stop variants and endpoint aliases without choosing the first feed variant. Only consecutive equivalent platforms are grouped; their later platform supplies the fare, unless an exact workbook platform ID identifies an earlier platform. Source zero fares and missing terminal fares remain unchanged. HOF fares, full-fare selection, manifest sections, and route boundary fares share this resolution. Ambiguous automatic matches remain unresolved; metadata outages retain safe unambiguous legacy endpoint/count matching. The Human review editor can supply explicit values or exact source/occurrence choices without loosening global matching rules.

For local verification of all 13 workbook variants (681, 680, 968, 263, 249X), set `KMB_FARE_WORKBOOK` and run `python -m pytest tests/test_cached_fare_integration.py`. Optionally set `KMB_FARE_FEED` to raw public route-fare JSON and `KMB_STOP_METADATA` to official API JSON or an ID-keyed metadata object for offline verification. Audio fields are blanked during this check; the workbook stays local.

## Templates and Fonts

**Important**: Texture generation requires licensed font and template assets that are **NOT included** in this repository or packaged builds. You must provide these files before enabling texture output families.

### Required Fonts

Texture generators require two specific font files in `app/kmb_hof/fonts/`:

- **MicrosoftJhengHei-Bold.ttf** - Microsoft JhengHei Bold for Chinese text rendering
- **NewKailun_MingLiU.ttf** - New Kailun MingLiU for traditional Chinese characters

**Installation**:
1. Obtain licensed copies of these fonts
2. Create directory: `mkdir -p app/kmb_hof/fonts`
3. Copy font files to `app/kmb_hof/fonts/`
4. Verify: Files must be readable by Pillow's ImageFont

**Licensing**: These fonts are proprietary and **must be licensed separately**. The application does not include or redistribute these fonts. Consult the font vendors for licensing terms.

**Preflight Failure**: If fonts are missing when texture families are enabled, generation will fail at preflight with status "failed" and clear error messages in the manifest. HOF and audio generation (if enabled) will continue.

### Required Templates

Texture generators require template image files in `app/kmb_hof/templates/`:

- **pixel.png** - LED pixel template
- **rail.png** - DPIP rail overlay
- **blank_3stop.png** - 3-stop blank DPIP template
- **base_5stop.png** - 5-stop base DPIP template  
- **end_5stop.png** - 5-stop end DPIP template

**Installation**:
1. Obtain or create compatible template images
2. Create directory: `mkdir -p app/kmb_hof/templates`
3. Place template PNG/BMP files in `app/kmb_hof/templates/`

**Licensing**: Template licensing depends on source. If you create custom templates, you control the license. If using third-party templates, ensure you have appropriate usage rights.

**Preflight Failure**: If templates are missing when texture families are enabled, generation will fail at preflight with status "failed". The manifest will clearly report missing assets.

## Testing

### Run All Tests

```bash
python -m pytest
```

### Run Specific Test Suite

```bash
# Unit tests
python -m pytest tests/test_*.py

# Integration tests
python -m pytest tests/test_integration_*.py

# GUI smoke tests (standalone, no pytest)
python tests/smoke_test_gui.py
```

### Test Categories

- **Unit Tests**: Individual component testing (HOF, fare data, audio, textures)
- **Integration Tests**: End-to-end workflow testing
- **Generator Golden Tests**: Output validation against reference samples
- **GUI Smoke Tests**: UI component loading and instantiation
- **Package Tests**: Verify resource resolution in packaged builds

## Troubleshooting

### Common Issues

**"No module named 'PySide6'"**
- Ensure virtual environment is activated
- Run: `pip install -r requirements.txt`

**"UI file not found"**
- Verify all `.ui` files are in project root (source) or distribution root (packaged)
- Re-run build script to regenerate package

**"FFmpeg not found"**
- Audio generation requires FFmpeg
- Install FFmpeg (see Optional Dependencies section)
- Application will continue without audio if FFmpeg unavailable

**"Workbook fetch failed"**
- Check internet connection
- Verify workbook URL/ID is correct
- Try using a local workbook file instead

**"Unresolved fare data"**
- Some routes may have incomplete fare data in the GeoJSON source
- Review and manually correct in the Unresolved Fields dialog
- Manifest will clearly report which fares were unresolved

**"Texture generation failed"**
- Verify Pillow is installed: `pip show Pillow`
- Check that system fonts are available
- Review manifest for specific error details

### Debug Mode

For verbose output, run from terminal/command prompt:

```bash
# Windows
dist\KMB-Hof-Creator\KMB-Hof-Creator.exe

# Linux
dist/KMB-Hof-Creator/KMB-Hof-Creator
```

Error messages and stack traces will be printed to the console.

## Development

### Project Structure

```
KMB-Hof-Creator/
├── app/                           # Application package
│   ├── gui/                       # GUI components (MainWindow, dialogs, workers)
│   ├── kmb_hof/                   # Core logic
│   │   ├── assets/                # Data files (termini.json)
│   │   ├── textures/              # Texture generators
│   │   ├── audio.py               # Audio processing
│   │   ├── fare_data.py           # Fare resolution
│   │   ├── generation.py          # Main generation coordinator
│   │   ├── hof_builder.py         # HOF file construction
│   │   ├── models.py              # Data models
│   │   ├── route_data.py          # Route/stop data handling
│   │   ├── stop_names.py          # Stop name encoding
│   │   ├── termini.py             # Terminus management
│   │   └── workbook.py            # Excel workbook parsing
│   └── __main__.py                # Application entry point
├── tests/                         # Test suite
├── *.ui                           # Qt Designer UI forms
├── HOF.py                         # Legacy HOF utilities
├── requirements.txt               # Python dependencies
├── KMB-Hof-Creator.spec           # PyInstaller build spec
├── build_windows.ps1              # Windows build script
├── build_linux.sh                 # Linux build script
└── README.md                      # This file
```

### Adding Features

1. Implement feature in appropriate module under `app/`
2. Add tests in `tests/`
3. Update UI forms if needed (`.ui` files)
4. Update `KMB-Hof-Creator.spec` if new data files are required
5. Run full test suite: `python -m pytest`
6. Test packaged build on target platform

### Code Style

- Follow PEP 8 conventions
- Use type hints for function signatures
- Document public APIs with docstrings
- Keep GUI logic separate from business logic

## License

This project is licensed under the MIT License. See LICENSE file for details.

## Contributing

Contributions are welcome! Please:

1. Fork the repository
2. Create a feature branch
3. Add tests for new functionality
4. Ensure all tests pass
5. Submit a pull request

## Support

For issues, questions, or feature requests, please open an issue on GitHub.

---

**Note**: This application generates IBIS-compatible HOF files for KMB bus routes. Ensure you have the necessary permissions and data sources before use.

For the local vehicle script, run `pytest -q tests/test_ddu_runtime_contract.py`. The bounded interpreter in `tests/omsi_ddu.py` executes `gitignorefolder/ddu_pos.osc` against generated HOF objects; it does not run the OMSI engine. The local script must detect section fares in the selected direction and reset BCP fare digits before each parse. Those two fixes are preserved in [patches/ddu_pos.patch](patches/ddu_pos.patch); apply it once with `git apply --unidiff-zero --ignore-space-change --directory=gitignorefolder patches/ddu_pos.patch` to an unpatched local copy. For an installed vehicle, use its script directory instead of `gitignorefolder`. The full vehicle script and generated project outputs remain ignored.
