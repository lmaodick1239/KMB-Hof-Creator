# HOF Runtime Export Design

## Purpose

Correct the export flow so generated HOF data and assets match the existing
OMSI runtime contract used by `GPShoilun.osc` and the legacy `HOF.py` format.
The existing Google workbook route retrieval and route shopping cart remain in
place; this design refactors the boundary between selected route data and
published HOF/audio/texture assets.

## Authorities

The exporter has three authoritative input sources:

- Google workbook: routes, sequences, stops, audio source fields, and English
  display text (`name_en`).
- Government `JSON_BUS.json`: GeoJSON `FeatureCollection` containing route
  metadata and route-level `FULL_FARE`, keyed by `ROUTE_ID` and `ROUTE_SEQ`.
- FARE records: explicit section-fare records containing `ROUTE_ID`,
  `ROUTE_SEQ`, `DAY_CODE`, `ON_SEQ`, `OFF_SEQ`, `PRICE`, and optional update
  date.

`JSON_BUS.json` does not provide section fares. Section fares must never be
  derived from `FULL_FARE`. Exact section prices are resolved only from FARE
  records and remain unresolved when no unique matching record exists.

## HOF Contract

`HOF.py` is the serialization boundary and remains responsible for HOF text
and SQLite database structure. Application code builds records through its
public APIs (`create_hof`, `add_terminus`, `add_stopreporter`, `add_ddu`, and
`add_infosystem`) and writes outputs through `export_hof`, `export_hof_v2`, and
`save_to_db`.

The generated project HOF contains records for every route variant in the
shopping cart. Each route contributes its DDU and infosystem data; terminus
records are taken from maintained terminus data.

For each stop reporter record:

- The encoded HOF `name` is the runtime identifier used by OMSI.
- `EngDisplay` is copied from the workbook's `name_en` exactly, including `@`
  page separators and workbook spelling.
- Missing English display text is unresolved and cannot be silently replaced.

Welcome and thank-you records follow the sample HOF convention. Their encoded
names use `~<route>_<terminus-code>` and `#<route>_<terminus-code>` respectively.
The route/terminus identifier does not include a stop-sign number. Their
`EngDisplay` values come from the workbook `name_en` field; no hardcoded speech
text replaces workbook data.

## OMSI Asset Contract

The selected project output root represents the runtime asset root. Generated
files are placed beneath the same `GX7767_GPSHoilun` tree referenced by the
vehicle script, rather than generic family folders.

Required path families include:

- `GX7767Electronics/GX7767_GPSHoilun/Sound/<runtime-name>.wav`
- `GX7767Electronics/GX7767_GPSHoilun/mon/<runtime-name>.bmp`
- `GX7767Electronics/GX7767_GPSHoilun/6mon/<runtime-name>.bmp` # for 6 word displays
- `GX7767Electronics/GX7767_GPSHoilun/DPIP_data_Microsoft_JhengHei/8_words_chi/<runtime-name>.png`
- `GX7767Electronics/GX7767_GPSHoilun/DPIP_data_Microsoft_JhengHei/3_stop_mon/<runtime-name>/<index>02.png`
- `GX7767Electronics/GX7767_GPSHoilun/DPIP_data_Microsoft_JhengHei/LONG_route/<runtime-name>.png`
- `GX7767Electronics/GX7767_GPSHoilun/DPIP_data_Microsoft_JhengHei/LONG_5_stop/<runtime-name>/<index>02.png`
- `GX7767Electronics/GX7767_GPSHoilun/DPIP_data_Microsoft_JhengHei/LONG_base_color/<runtime-name>.png`
- `GX7767Electronics/GX7767_GPSHoilun/DPIP_data_Microsoft_JhengHei/LONG_stop_list/<runtime-name>.png`
- `GX7767Electronics/GX7767_GPSHoilun/DPIP_data_Microsoft_JhengHei/LONG_dot/<runtime-name>.png`

The path planner must preserve script-specific page suffixes and indexes such
as `_2`, `_3`, and `02`. Audio, paper signs, LED monitor files, and DPIP files
must use the same runtime identifier as the corresponding HOF stop reporter.

## Data Flow

1. Fetch and validate the Google workbook, retaining cache fallback behavior.
2. Fetch/cache/validate `JSON_BUS.json` and load the explicit FARE records.
3. Resolve the route shopping cart into canonical route views.
4. Build a project-level export plan containing HOF records, runtime names,
   fare resolutions, and OMSI target paths.
5. Generate all files beneath a staging directory.
6. Validate HOF references, exact fare outcomes, required workbook display
   values, and runtime path layout.
7. Publish valid files atomically and write a manifest containing input hashes,
   fare resolutions, unresolved values, and output paths.

## Error Handling

- Missing or malformed workbook data remains a validation error.
- Missing FARE records, missing exact section matches, and conflicting
  day-code/price matches are unresolved; they do not become zero fares.
- Missing workbook `name_en` for a generated stop reporter is unresolved.
- Missing texture/font assets fail only the affected texture family, while
  HOF and audio results retain independent status.
- A manifest records partial/failed results and the precise reason for each
  unresolved field.

## Testing

Add focused tests for:

- Government GeoJSON shape and route-level `FULL_FARE` normalization.
- FARE record matching by route, route sequence, on sequence, and off
  sequence, including missing and conflicting records.
- Workbook-driven `EngDisplay` preservation, including `@` separators.
- Welcome/thank-you runtime names using route and terminus code only.
- OMSI path planning for every `GPShoilun.osc` family and page/index suffix.
- HOF v1, HOF v2, and SQLite output through `HOF.py`.
- Staging/publication and manifest behavior for complete, partial, and failed
  generation runs.

## Scope Boundaries

This refactor does not replace the Google workbook source, redesign the route
shopping cart, rewrite `HOF.py`, or invent a new database schema. It changes
the export planner, fare-input wiring, runtime identifier handling, texture
path layout, and validation needed to make the existing flow produce an OMSI-
compatible HOF project.
