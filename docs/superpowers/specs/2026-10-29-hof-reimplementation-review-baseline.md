# HOF and DPIP Reimplementation Design

## Goal

Make generated HOF records, directional infosystem lists, fares, audio, and associated DPIP assets internally consistent with the workbook and OMSI runtime naming contract.

## Current Context

The 2026-10-29 implementation review reports reproduced issues in HOF accumulation, direction pairing, fare lookup, audio error handling, and asset identity. The current checkout also contains uncommitted changes. One production mismatch is independently visible: `generate_dpip_8word_item()` requires `eng_text`, but both production call sites omit it. Focused DPIP tests pass but do not exercise those calls. The review also identifies a paired-mode ID mismatch where infosystem IDs may not refer to any stopreporter record.

This is a new implementation baseline incorporating the existing conformance guidance and later review findings. It does not authorize reverting or replacing user changes.

## Scope

Cover route interpretation, HOF construction and generation orchestration, fare/audio resolution, DPIP asset identity and generation, and end-to-end output verification.

Exclude changes to low-level `HOF.py` serialization/parser behavior, aggregate catalog deduplication, all-exit terminus records, and unrelated GUI or packaging work.

## Requirements

### Route and terminus interpretation

- Use each selected `RouteView`'s actual sequence order and directional bound. Never synthesize the opposite direction by reversing one view.
- Pair only a uniquely matching opposite-bound view with the same route and route type. Missing or ambiguous pairs remain unresolved.
- Find the terminal by scanning backward past welcome/thank-you announcements and control rows. Sequence 998 section controls precede their associated stop; sequence 999 controls follow it.
- Preserve applicable control and blank sequence records in HOF/audio, but exclude them from display texture families that cannot render them.

### HOF identities and infosystem lists

- Keep runtime HOF identities separate from filesystem-safe asset names.
- Build runtime stopreporter names using the reference English key semantics: convert `|` and `>` to `@`, retain the required three-marker padding when the source has exactly two `@` markers, and use stop ID when English identity is absent. Preserve control markers and autoskip prefixes.
- Keep `EngDisplay` on `_hof_display()` semantics: convert `|` and `>` to `@`, preserve existing `@`, and do not apply filename normalization.
- Emit autoskip, shared PHTH, and ordinary identities in the required order for eligible stops. PHTH identity is `_PleaseHoldTheHandrail_HKBTS_KMB`, display is `PLEASE HOLD THE@HANDRAIL`, and durations are 3/4 seconds.
- Add welcome and thank-you identities only to the direction that owns them.
- Keep every infosystem name/ID list equal in length and index-aligned. Every ID must resolve to the matching stopreporter, including paired routes with shared stops.
- Use one occurrence-and-direction salt rule for record creation and list references. Reject duplicate IDs before export with a clear error.

### Direction labels and fares

- Derive directional labels from terminal stop `name_en`; use matching terminus metadata only as fallback. Missing labels remain unresolved.
- Normalize direction from actual bounds, supporting Chinese workbook bounds and known Y/O/1 and Z/I/2 aliases. Do not assume the selected view is outbound.
- Populate DDU counts/fares from each direction's own route data. Unknown values stay `-1.0`; never fabricate zero.
- Use government data for available fares and the supplemental route-fare feed for section fares. Map supplemental values through stop identity and sequence, not coincidental array position; reject ambiguous route/bound candidates.
- Supplemental values may override only their owned direction and must not clear the opposite resolved fare.
- Scope reviewed fare values to the reviewed route/selection, not globally across multi-route generation.
- Use a shared fare-summary helper for single- and multi-route manifest/report paths.

### Audio, textures, and publication

- A missing/invalid audio file degrades only its field, records an unresolved result, and does not abort route HOF construction. Preserve valid audio and required control-row records.
- Blank stops retain blank display text; DPIP uses the designated handrail asset, while LED emits no display texture.
- Pass English text to every production call of `generate_dpip_8word_item()` and test the unmocked generation-family call contract.
- Derive asset stems consistently from semantic trip/stop identity while preserving markers required by OMSI. Prevent autoskip/ordinary collisions, welcome-key collisions, and duplicate LONG writes.
- Render page counts from multi-page encoded names and generate required per-trip seed/end assets where the reference contract requires them.
- Failed publication must not leave a manifest claiming failed outputs are current. Tie manifest status to artifacts actually published by the run.

## Architecture and Data Flow

Keep `HOF.py` as serializer. `route_data.py` owns workbook sequence classification and terminal derivation. `fare_data.py` owns fare matching and direction selection. `hof_builder.py` consumes a route view and optional unique opposite view, builds direction-specific stopreporters, DDU values, aligned infosystem names/IDs, and unresolved fields. `generation.py` pairs views, invokes the builder, runs texture families, and publishes artifacts. Texture modules remain rendering owners; generation supplies correct semantic text and paths.

Before adding infosystem records, the builder validates ID uniqueness and every reference. Generation reports preserve per-route failure context and describe only artifacts produced by that run.

## Errors and Unknowns

- Report unknown stop references and omit them from display lists; preserve controls for HOF/audio as specified.
- Missing/ambiguous opposite views, fare sources, terminals, or audio remain explicitly unresolved.
- Unknown fares remain `-1.0` and use the existing serializer fallback.
- Duplicate IDs or invalid list/ID alignment fail HOF export; never silently de-duplicate.
- Texture failures remain item-scoped unless publication integrity requires the whole run to be marked failed.

## Testing and Acceptance

Add focused tests for classification/terminal derivation, unique pairing and one-view unresolved behavior, runtime/display naming, direction-specific synthetic entries, shared-stop ID resolution, duplicate IDs, directional fare mapping/precedence, field-local audio failure, blank/control texture policy, real DPIP 8-word family calls, page counts, asset collisions, and manifest freshness.

Run affected tests after each task, followed by `.venv/bin/python -m pytest -q`. Verify representative HOF serialization/reload, resolution of every infosystem ID, and same-run manifest/artifact identity. Record baseline failures separately; do not weaken assertions to accommodate defects.

## Non-Goals

- Changing `HOF.py` parser/serializer format.
- Adding all-exit terminus support or recreating aggregate reference catalogs.
- Replacing the `-1.0` unknown-fare sentinel.
- Reverting/cleaning existing worktree changes.
- Refactoring unrelated UI, packaging, or asset families.
