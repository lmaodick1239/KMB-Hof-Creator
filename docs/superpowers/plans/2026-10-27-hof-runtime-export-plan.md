# HOF Runtime Export Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Refactor generation so workbook-driven HOF records, exact government/FARE fare resolution, and OMSI `GX7767_GPSHoilun` assets are exported with one consistent runtime contract.

**Architecture:** Keep Google workbook retrieval, fare retrieval, route selection, and the route shopping cart. Add a shared export model/planner that derives runtime names and OMSI target paths once; make HOF construction consume that plan through `HOF.py`; make audio and texture families write to the planned paths. Preserve staged publication and manifests, and add project-level `.hof`, `.hof` v2, and `.db` outputs.

**Tech Stack:** Python 3, dataclasses, PySide6, openpyxl, requests, Pillow, pydub/FFmpeg, SQLite, pytest, existing `HOF.py` APIs.

## Global Constraints

- Google workbook remains authoritative for routes, stops, sequences, audio fields, and `name_en`.
- Government `JSON_BUS.json` is a GeoJSON `FeatureCollection` and supplies route metadata plus `FULL_FARE`; it does not supply section fares.
- FARE records are matched exactly by `ROUTE_ID`, `ROUTE_SEQ`, `ON_SEQ`, and `OFF_SEQ`; missing/conflicting matches remain unresolved and are never derived from `FULL_FARE`.
- `HOF.py` remains the serialization boundary; use `create_hof`, `add_terminus`, `add_stopreporter`, `add_ddu`, `add_infosystem`, `export_hof`, `export_hof_v2`, and `save_to_db`.
- `EngDisplay` is copied verbatim from workbook `name_en`, including `@`; missing `name_en` is unresolved.
- Welcome/thank-you encoded names use `~<route>_<terminus-code>` and `#<route>_<terminus-code>` without a stop-sign number.
- Assets must follow the exact `GX7767Electronics/GX7767_GPSHoilun` paths consumed by `GPShoilun.osc`, including page/index suffixes.
- Generate under staging, validate before publishing, and preserve unrelated pre-existing worktree changes.
- Do not rewrite `HOF.py`, replace the workbook source, redesign the cart, or invent a new database schema.

---

### Task 1: Canonical Fare Inputs and Exact Section Resolution

**Files:**
- Modify: `app/kmb_hof/fare_data.py`
- Modify: `app/kmb_hof/models.py`
- Modify: `app/gui/workers.py`
- Modify: `app/gui/main_window.py`
- Test: `tests/test_fare_data.py`
- Test: `tests/test_generation.py`

**Interfaces:**
- Consumes: `FareDataset`, `RouteFareRecord`, `FareRecord`, `fetch_json_bus`, existing explicit FARE parser.
- Produces: a generation-ready fare dataset whose route records carry `FULL_FARE` and only exact, unambiguous section records; GUI generation receives the same dataset without silently treating JSON_BUS as section-fare-complete.

- [ ] **Step 1: Add failing tests for fare-source semantics.**

Add tests asserting that a `JSON_BUS.json` feature with `FULL_FARE` produces a route-level fare but no section fares, that exact `(route_id, route_seq, on_seq, off_seq)` matching resolves a price, and that two different `DAY_CODE`/price records for the same exact pair produce an unresolved conflict rather than an arbitrary fare.

- [ ] **Step 2: Run the focused tests and verify failure.**

Run: `./.venv/bin/python -m pytest tests/test_fare_data.py -q`

Expected: new conflict/source-flow assertions fail against the current resolver behavior or missing GUI wiring.

- [ ] **Step 3: Implement the minimal explicit fare-source contract.**

Keep `fetch_json_bus()` focused on GeoJSON route records. Add a small resolver result or validation helper that groups FARE records by `(route_id, route_seq, on_seq, off_seq)`, accepts one unique price, and reports conflicts with their candidate records. Update worker/UI wiring so the generation dataset preserves unresolved section records instead of fabricating values.

- [ ] **Step 4: Run fare and generation tests.**

Run: `./.venv/bin/python -m pytest tests/test_fare_data.py tests/test_generation.py -q`

Expected: PASS, with existing route-level `FULL_FARE` tests unchanged and new conflict tests green.

- [ ] **Step 5: Commit the fare contract.**

```bash
git add app/kmb_hof/fare_data.py app/kmb_hof/models.py app/gui/workers.py app/gui/main_window.py tests/test_fare_data.py tests/test_generation.py
git commit -m "feat: enforce exact section fare resolution"
```

### Task 2: Runtime Identifier and OMSI Path Planner

**Files:**
- Create: `app/kmb_hof/export_plan.py`
- Modify: `app/kmb_hof/models.py`
- Test: `tests/test_export_plan.py`

**Interfaces:**
- Consumes: `RouteView`, `StopRecord`, `TerminusRecord`, selected families, and project output root.
- Produces: `RuntimeAsset`, `RouteExportPlan`, and `ProjectExportPlan` dataclasses plus deterministic planner functions such as `build_project_export_plan(...)` and `runtime_asset_path(...)`.

- [ ] **Step 1: Write failing identifier/path tests.**

Cover ordinary workbook names, names containing `@`, welcome/thank-you names `~31_SL` and `#31_SL`, route/terminus code extraction, `Sound`, `Paper_Sign`, `mon`, `8_words_chi`, `3_stop_mon/<name>/02.png`, `LONG_route`, `LONG_5_stop/<name>/02.png`, `LONG_base_color`, `LONG_stop_list`, and `LONG_dot`. Assert the planner never includes the old generic `led8/` or `dpip_3stop/` published folders.

- [ ] **Step 2: Run the new tests to verify failure.**

Run: `./.venv/bin/python -m pytest tests/test_export_plan.py -q`

Expected: FAIL because the planner module and interfaces do not yet exist.

- [ ] **Step 3: Implement the focused planner.**

Create immutable records for runtime stop identity and target paths. Copy `name_en` verbatim into the planned display value; reject missing values as a structured unresolved item. Derive synthetic names from route and terminus code only. Keep path separators platform-independent in the model while materializing `Path` objects under the selected project root.

- [ ] **Step 4: Run planner tests and all model tests.**

Run: `./.venv/bin/python -m pytest tests/test_export_plan.py tests/test_models.py -q`

Expected: PASS.

- [ ] **Step 5: Commit the planner.**

```bash
git add app/kmb_hof/export_plan.py app/kmb_hof/models.py tests/test_export_plan.py
git commit -m "feat: add OMSI runtime export planner"
```

### Task 3: HOF Builder and Database Export Integration

**Files:**
- Modify: `app/kmb_hof/hof_builder.py`
- Modify: `app/kmb_hof/generation.py`
- Test: `tests/test_hof_builder.py`
- Test: `tests/test_hof_export.py`

**Interfaces:**
- Consumes: `ProjectExportPlan`, exact fare resolution results, existing `HOF.py` public APIs.
- Produces: a project-level HOF object and `HOFExportResult` containing v1, v2, and SQLite paths plus unresolved fields.

- [ ] **Step 1: Add failing HOF contract tests.**

Test that workbook `name_en` is preserved as `EngDisplay`, including `@`; that synthetic names are `~route_code`/`#route_code` with workbook display text; that each queued route gets DDU/infosystem records; that exact section prices populate stop reporters; and that a generated `.db` contains the `HOF.py` tables and records.

- [ ] **Step 2: Run focused HOF tests to verify failure.**

Run: `./.venv/bin/python -m pytest tests/test_hof_builder.py tests/test_hof_export.py -q`

Expected: new export and synthetic-record assertions fail because the current builder is route-local and does not emit project-level database output.

- [ ] **Step 3: Implement project-level HOF construction through `HOF.py`.**

Add a builder entry point that creates one HOF instance for the queued project, appends route-specific records without resetting prior records, uses planned runtime names and workbook displays, and resolves section fares only from the exact fare result. Export through `export_hof`, `export_hof_v2`, and `save_to_db`; do not hand-write HOF text or SQL.

- [ ] **Step 4: Run HOF, encoder, and database tests.**

Run: `./.venv/bin/python -m pytest tests/test_hof_builder.py tests/test_hof_export.py tests/test_hof_encoders.py -q`

Expected: PASS.

- [ ] **Step 5: Commit HOF integration.**

```bash
git add app/kmb_hof/hof_builder.py app/kmb_hof/generation.py tests/test_hof_builder.py tests/test_hof_export.py
git commit -m "feat: export project HOF through HOF.py"
```

### Task 4: Audio and Texture Writers Use Runtime Paths

**Files:**
- Modify: `app/kmb_hof/audio.py`
- Modify: `app/kmb_hof/textures/common.py`
- Modify: `app/kmb_hof/textures/led.py`
- Modify: `app/kmb_hof/textures/dpip_basic.py`
- Modify: `app/kmb_hof/textures/dpip_long.py`
- Test: `tests/test_audio.py`
- Test: `tests/test_led_textures.py`
- Test: `tests/test_dpip_basic.py`
- Test: `tests/test_dpip_long.py`

**Interfaces:**
- Consumes: runtime asset targets from `ProjectExportPlan`.
- Produces: audio/LED/DPIP files at `GX7767_GPSHoilun` paths with existing rendering behavior and correct page/index suffixes.

- [ ] **Step 1: Add failing path tests.**

Extend family tests to pass explicit target paths or a target resolver and assert generated files land in `Sound`, `Paper_Sign`, `mon`, `8_words_chi`, `3_stop_mon`, and long-DPIP directories. Include `~`/`#` filenames and multi-page suffixes.

- [ ] **Step 2: Run focused texture/audio tests to verify failure.**

Run: `./.venv/bin/python -m pytest tests/test_audio.py tests/test_led_textures.py tests/test_dpip_basic.py tests/test_dpip_long.py -q`

Expected: new path assertions fail because current functions write into family-local directories and normalize away runtime markers.

- [ ] **Step 3: Implement target-path support without changing render algorithms.**

Change writers to accept planned output locations or a target-root/path callback. Keep existing image/audio rendering and page logic; only replace output directory/stem selection with planned runtime names. Preserve filename safety checks while allowing the intentional leading `~` and `#` markers.

- [ ] **Step 4: Run all asset tests.**

Run: `./.venv/bin/python -m pytest tests/test_audio.py tests/test_led_textures.py tests/test_dpip_basic.py tests/test_dpip_long.py tests/test_textures_common.py -q`

Expected: PASS.

- [ ] **Step 5: Commit runtime asset writers.**

```bash
git add app/kmb_hof/audio.py app/kmb_hof/textures tests/test_audio.py tests/test_led_textures.py tests/test_dpip_basic.py tests/test_dpip_long.py tests/test_textures_common.py
git commit -m "feat: write assets to OMSI runtime paths"
```

### Task 5: Generation Orchestration and Atomic Publication

**Files:**
- Modify: `app/kmb_hof/generation.py`
- Modify: `app/kmb_hof/models.py`
- Test: `tests/test_generation.py`
- Test: `tests/test_packaging_smoke.py`

**Interfaces:**
- Consumes: `ProjectExportPlan`, fare results, HOF exporter, and runtime asset writers.
- Produces: one project-level generation report with v1/v2/db HOF paths, OMSI asset paths, unresolved fare/display warnings, and an atomic manifest.

- [ ] **Step 1: Add failing orchestration tests.**

Test single-route and multi-route cart generation, shared project-level HOF outputs, staged OMSI tree publication, partial status for unresolved section fares, independent texture-family failure, manifest fare metadata, and no publication of obsolete generic family folders.

- [ ] **Step 2: Run focused generation tests to verify failure.**

Run: `./.venv/bin/python -m pytest tests/test_generation.py -q`

Expected: new project-level output assertions fail against current per-family/per-route staging.

- [ ] **Step 3: Refactor orchestration around one export plan.**

Build the plan once per run, run HOF/audio/textures against it, keep family isolation, publish only complete/partial valid outputs, write manifest atomically, and remove staging in `finally`. Ensure output paths in reports point to published paths rather than deleted staging paths.

- [ ] **Step 4: Run generation and packaging smoke tests.**

Run: `./.venv/bin/python -m pytest tests/test_generation.py tests/test_packaging_smoke.py tests/validate_packaging.py -q`

Expected: PASS.

- [ ] **Step 5: Commit orchestration.**

```bash
git add app/kmb_hof/generation.py app/kmb_hof/models.py tests/test_generation.py tests/test_packaging_smoke.py
git commit -m "feat: orchestrate OMSI project exports"
```

### Task 6: GUI Fare Input and Export UX

**Files:**
- Modify: `Generation.ui`
- Modify: `app/gui/main_window.py`
- Modify: `app/gui/workers.py`
- Test: `tests/test_gui.py`
- Test: `tests/test_generation.py`

**Interfaces:**
- Consumes: explicit fare-source configuration, route queue, `GenerationOptions`, and project-level generation report.
- Produces: GUI controls that make section-fare input/status visible and completion messages that identify `.hof`, `.db`, audio, and texture outputs.

- [ ] **Step 1: Add failing GUI tests.**

Assert generation options carry the explicit FARE source, unresolved fare warnings are shown, and completion output references project-level HOF/database and OMSI asset roots.

- [ ] **Step 2: Run GUI tests to verify failure.**

Run: `./.venv/bin/python -m pytest tests/test_gui.py -q`

Expected: new source/status assertions fail because the GUI currently only wires JSON_BUS-derived fare data and generic family output paths.

- [ ] **Step 3: Implement the smallest GUI change.**

Expose the explicit FARE source path/URL or configured loader already supported by the repository, pass it through workers into generation, and display unresolved fare counts and final HOF/database/runtime roots. Keep existing queue behavior and Designer-loaded UI patterns.

- [ ] **Step 4: Run GUI and generation tests.**

Run: `./.venv/bin/python -m pytest tests/test_gui.py tests/test_generation.py -q`

Expected: PASS.

- [ ] **Step 5: Commit GUI integration.**

```bash
git add Generation.ui app/gui/main_window.py app/gui/workers.py tests/test_gui.py tests/test_generation.py
git commit -m "feat: expose complete HOF export status"
```

### Task 7: Documentation and Full Verification

**Files:**
- Modify: `README.md`
- Modify: `HOF_EXPORT_GUIDE.md`
- Modify: `HOF_EXPORT_CHANGELOG.md`
- Test: all `tests/`

**Interfaces:**
- Consumes: completed export planner, runtime tree, fare-source behavior, and manifest schema.
- Produces: documentation matching actual commands/paths and a verified implementation.

- [ ] **Step 1: Update documentation with exact output contracts.**

Document the workbook/JSON_BUS/FARE split, `EngDisplay` authority, sample-compatible `~`/`#` names, HOF v1/v2/db outputs, and exact `GX7767_GPSHoilun` directories. Remove claims that generic family folders are the final OMSI layout.

- [ ] **Step 2: Run the complete test suite.**

Run: `./.venv/bin/python -m pytest -q`

Expected: all applicable tests pass; report any pre-existing unrelated failures explicitly.

- [ ] **Step 3: Run packaging validation.**

Run: `./.venv/bin/python tests/validate_packaging.py`

Expected: packaging structure validation passes. Native PyInstaller builds remain unverified on this Linux host unless separately run.

- [ ] **Step 4: Inspect final diff and status.**

Run: `git status --short && git diff HEAD~7..HEAD --stat`

Expected: only intended implementation/documentation commits are present; do not revert unrelated user changes.

- [ ] **Step 5: Commit documentation and finish verification.**

```bash
git add README.md HOF_EXPORT_GUIDE.md HOF_EXPORT_CHANGELOG.md
git commit -m "docs: document OMSI HOF export contract"
```
