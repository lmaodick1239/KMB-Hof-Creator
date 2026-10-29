# HOF Export Functionality Guide

## Overview

The KMB-Hof-Creator now includes HOF export functionality that generates `.hof` files directly from route data. The HOF export integrates seamlessly with the existing generation pipeline alongside audio and texture families.

## Features

- **Triple Format Export**: Generates v1 (human-readable), v2 (tab-separated), and SQLite database HOF formats
- **Workbook-Driven Display Names**: Stop display values (`EngDisplay`) come from workbook `name_en`, not ERIC encoding
- **Synthetic Welcome/Thank-You Records**: Terminus records use `~<route>_<terminus-code>` and `#<route>_<terminus-code>` naming
- **OMSI Runtime Path Integration**: Assets exported to `GX7767Electronics/GX7767_GPSHoilun/` structure matching GX7767 electronics scripts
- **Fare Integration**: Section fares resolve from approved FARE source; full fare from JSON_BUS GeoJSON
- **Unresolved Field Tracking**: Missing workbook display values reported as unresolved items

## Usage

### In the GUI

To enable HOF export in the GUI application:

1. Open the Generation Options dialog
2. Check the "HOF" family checkbox
3. Select your display system (Hanover or Gorba)
4. Run generation as usual

The generated HOF files will appear in the `hof/` subdirectory of your project output.

### Programmatic Usage

```python
from pathlib import Path
from app.kmb_hof.generation import run_generation
from app.kmb_hof.models import GenerationOptions, RouteView, FareDataset

# Configure generation options with HOF family enabled
options = GenerationOptions(
    display_system="Hanover",  # or "Gorba"
    families=frozenset({"hof", "audio", "led8"}),  # Include "hof" in families
    audio_root=Path("path/to/audio"),
    asset_root=Path("path/to/assets"),
    project_root=Path("path/to/output"),
    reviewed_hof_values={}  # Optional: manually resolved HOF values
)

# Run generation
report = run_generation(
    route_view=route_view,
    fare_dataset=fare_dataset,
    options=options,
    workbook_metadata=workbook_metadata
)

# Check results
for item in report.items:
    if item.family == "hof":
        print(f"HOF Status: {item.status}")
        print(f"Output Files: {item.output_paths}")
        if item.warnings:
            print(f"Warnings: {item.warnings}")
```

## Output Files

For each route, three HOF files are generated:

1. **`{route}_{bound}_{type}_hof_v1.hof`**: Standard HOF format (human-readable)
2. **`{route}_{bound}_{type}_hof_v2.hof`**: Compact HOF format (tab-separated)
3. **`{route}_{bound}_{type}_hof.db`**: SQLite database format

Audio, LED, and DPIP assets are written to OMSI runtime paths under `GX7767Electronics/GX7767_GPSHoilun/`:

- **Sound/**: Audio files named by workbook `name_en` (e.g., "Central Ferry Pier.wav")
- **mon/**, **6mon/**: LED display bitmaps
- **DPIP_data_Microsoft_JhengHei/**: DPIP textures organized by type (8_words_chi, 3_stop_mon, LONG_route, etc.)

Example:
```
output/
├── hof/
│   ├── 31_O_bus_hof_v1.hof
│   ├── 31_O_bus_hof_v2.hof
│   └── 31_O_bus_hof.db
└── GX7767Electronics/GX7767_GPSHoilun/
    ├── Sound/
    │   ├── Central Ferry Pier.wav
    │   ├── ~31_SL.wav
    │   └── #31_SL.wav
    └── DPIP_data_Microsoft_JhengHei/
        └── 8_words_chi/
            └── Central Ferry Pier.png
```

## HOF File Structure

### V1 Format (Human-Readable)

```
------------------------------------------
Created with Hof Creator for Route 31
------------------------------------------
[name]
31
[servicetrip]
Central - Siu Lek Yuen
stringcount_terminus
6
stringcount_busstop
4
[addterminus]
<ERIC code>
<Destination>
<Bus Full Text>
<Flip Pages...>
<RTID>
[addbusstop]
<RuntimeName>          # From workbook name_en (e.g., "Central Ferry Pier")
<EngDisplay>           # From workbook name_en 
<Line 2>
<Outbound Section Fare>
<Inbound Section Fare>
[infosystem_trip]
...
```

**Key Implementation Notes:**
- `RuntimeName` and `EngDisplay` both use workbook `name_en`; `|` and `>` become `@` and existing `@` is kept (runtime names are no longer flattened to spaces)
- Welcome records use `~<route>_<terminus-code>` (e.g., "~31_SL")
- Thank-you records use `#<route>_<terminus-code>` (e.g., "#31_SL")
- ERIC encoding is applied to route/destination fields only, not stop names

### V2 Format (Tab-Separated)

More compact format using tabs as delimiters, optimized for parsing by OMSI scripts.

## Integration with Existing Workflows

The HOF family follows the same pattern as other families (audio, LED, DPIP):

- **Isolated Execution**: HOF generation failures don't affect other families
- **Staging**: Files are staged in temporary directory before publication
- **Validation**: Invalid items are marked as "partial" or "failed" with warnings
- **Manifest Tracking**: All outputs are recorded in `manifest.json` with metadata

## Unresolved Fields

When HOF generation encounters missing workbook display values or fare data that cannot be automatically determined, these are reported as warnings in the generation result:

```python
GenerationItemResult(
    family="hof",
    item_key="31",
    status="partial",
    output_paths=(...),
    warnings=(
        "Missing name_en for stop S001",
        "Missing welcome_display for terminus SL (runtime name: ~31_SL)",
        "Missing thank_you_display for terminus SL (runtime name: #31_SL)"
    )
)
```

**Resolution**: Ensure the workbook includes:
- `name_en` for all stops in the route sequence
- `welcome_display` for each terminus record
- `thank_you_display` for each terminus record

Section fares require a separately approved FARE source; JSON_BUS GeoJSON provides full fare only.

## Identity, Fares, and Publication

- **Asset stems**: `Sound/` and DPIP stems are derived from the runtime name, keeping `@ ~ ! #` and stripping only path-unsafe characters, so every stem resolves to a HOF record. The welcome stem and DPIP trip key share one name with the HOF welcome record.
- **Collisions**: two views that share a trip key, or two names that share a stem, are reported (`dpip_trip_key` failure or stem conflict) and the colliding view's trip-keyed families are skipped.
- **Paired routes**: an opposite view is used only when exactly one view of the same route and type has the opposite bound. A single direction is never reversed to make the other; the missing side stays unresolved.
- **Fares**: lists, labels, section counts and fares are direction-local. A direction without fare data stays `-1.0` (section fares and DDU price); it is never replaced by the other direction's fare or by zero. Supplemental fares are keyed by stop identity and sequence.
- **Reviewed `full_fare`**: with several routes, supply it as `full_fare@<route>_<type>_<bounds>` (for example `full_fare@101_1_I_O`, bounds sorted).
- **Publication**: each file is replaced atomically. An item's status and the manifest `output_items` reflect only files published in this run; a partly published set is marked `partial` with a stale-file warning. When a selection is set, manifest rows carry `route`, `bound` and `route_type`.

## Technical Details

### Architecture

The HOF export functionality is implemented through:

1. **`export_plan.py`**: Runtime asset planning with workbook `name_en` as authority, synthetic welcome/thank-you naming, and OMSI path generation
2. **`hof_builder.py`**: Creates HOF objects from route data using HOF.py APIs
3. **`generation.py`**: Orchestrates HOF and asset family generation, writing to OMSI runtime paths
4. **`HOF.py`**: Legacy module containing HOF format definitions and v1/v2/db export methods

### Data Flow

```
RouteView + FareDataset
    ↓
build_project_export_plan()
    ↓
RuntimeAsset records (name_en, ~/#)
    ↓
build_hof_from_route()
    ↓
HOF_Hanover / HOF_Gorba object
    ↓
export_hof() / export_hof_v2() / save_to_db()
    ↓
.hof files + OMSI runtime assets
```

### Key Functions

- **`build_project_export_plan()`**: Plans all runtime assets from route views with workbook display values
- **`runtime_asset_path()`**: Generates OMSI-compatible paths under `GX7767Electronics/GX7767_GPSHoilun/`
- **`build_hof_from_route()`**: Builds HOF structure from route view and fare data
- **`_run_hof_family()`**: Generation family runner that handles staging and export
- **`_run_omsi_project_export()`**: Writes audio, LED, and DPIP assets to runtime paths
- **`export_hof()`**: Writes v1 format to file
- **`export_hof_v2()`**: Writes v2 format to file
- **`save_to_db()`**: Writes SQLite database format

## Troubleshooting

### HOF generation fails with "Missing name_en for stop"

Ensure all stops in the route sequence have a non-empty `name_en` field in the workbook. The `name_en` value is used as both the runtime identifier and the `EngDisplay` value.

### Missing welcome/thank-you display warnings

Terminus records require explicit display values in the workbook:
- `welcome_display`: Text shown on welcome screen (becomes `~<route>_<terminus-code>` asset)
- `thank_you_display`: Text shown on thank-you screen (becomes `#<route>_<terminus-code>` asset)

### Section fare warnings

Section fares require a separately approved FARE source. The JSON_BUS GeoJSON provides full route fare only. If section fares are unavailable, the HOF will be generated with status "partial" and section fare fields marked as unresolved.

### Audio duration detection

Audio duration is optional but improves accuracy. Ensure:
1. Audio files exist in the OMSI runtime path `GX7767Electronics/GX7767_GPSHoilun/Sound/`
2. Files are named using workbook `name_en` values (e.g., "Central Ferry Pier.wav")
3. `pydub` is installed for duration detection
4. FFmpeg is available on the system path

### Assets not appearing in OMSI

Verify the output path structure matches `GX7767Electronics/GX7767_GPSHoilun/` and subdirectories follow the exact naming:
- `Sound/`, `Paper_Sign/`, `mon/`, `6mon/`
- `DPIP_data_Microsoft_JhengHei/8_words_chi/`, `3_stop_mon/`, `LONG_route/`, etc.

Old generic `led8/` and `dpip_3stop/` folders are not generated by the current implementation.

## Examples

See `tests/test_generation.py` for comprehensive examples of HOF generation in different scenarios:
- Single route generation
- Multi-route batch generation
- Error handling and partial results
- Integration with fare data

## See Also

- [HOF.py](HOF.py) - Legacy HOF format implementation with v1/v2/db export
- [export_plan.py](app/kmb_hof/export_plan.py) - Runtime asset planning and OMSI path generation
- [hof_builder.py](app/kmb_hof/hof_builder.py) - HOF object builder from route data
- [generation.py](app/kmb_hof/generation.py) - Generation orchestrator with OMSI project export
