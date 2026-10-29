# HOF and DPIP Reimplementation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Align route-generated HOF data, directional lists, fares, audio, DPIP assets, and publication status with the approved reimplementation design.

**Architecture:** Keep `HOF.py` as the serialization boundary. Correct workbook interpretation and fare matching in their domain modules, build direction-specific HOF records in `hof_builder.py`, and keep pairing/rendering/publication orchestration in `generation.py`. Preserve existing user changes and verify progressively with targeted pytest suites and end-to-end output checks.

**Tech Stack:** Python, existing dataclasses and HOF object model, pytest, project virtual environment at `.venv/bin/python`.

## Global Constraints

- Preserve `-1.0` as the unknown-fare sentinel; never replace unknown fares with zero.
- Never synthesize the opposite route by reversing a single direction.
- Keep runtime HOF identities separate from filesystem-safe asset names.
- Preserve `_hof_display()` conversion of `|` and `>` to `@` and preserve existing `@` characters.
- Every infosystem name and ID list must be parallel, semantically aligned, and resolve to stopreporter records.
- Keep workbook control and blank records in HOF/audio where specified; exclude them from display textures that cannot represent them.
- Keep low-level `HOF.py` serialization/parser behavior, aggregate catalog reconstruction, and all-exit support out of scope.
- Preserve all unrelated existing worktree changes.

---

## File Map

- `app/kmb_hof/route_data.py`: classify section/control/announcement rows and derive terminal metadata.
- `app/kmb_hof/fare_data.py`: select route/direction fare data and map supplemental fares to stop identities/sequences.
- `app/kmb_hof/hof_builder.py`: construct stopreporters, synthetic entries, directional labels/counts/fares, deterministic IDs, validated infosystem arrays, and field-local audio failures.
- `app/kmb_hof/generation.py`: pair views, pass renderer inputs, apply family inclusion rules, publish outputs, and report route-scoped outcomes.
- `app/kmb_hof/export_plan.py` and `app/kmb_hof/naming.py`: separate semantic runtime identities from output stems.
- `app/kmb_hof/textures/dpip_basic.py`, `dpip_long.py`, and `led.py`: preserve renderer contracts and page/blank-stop behavior only where required.
- `app/kmb_hof/models.py`: change report/result shapes only if needed to represent route-specific unresolved/publication state.
- Tests: `tests/test_route_data.py`, `tests/test_fare_data.py`, `tests/test_hof_builder.py`, `tests/test_generation.py`, `tests/test_dpip_basic.py`, `tests/test_dpip_stop_name.py`, `tests/test_led_textures.py`, and `tests/test_task6_integration.py`.
- User-facing docs: update `HOF_CONFORMANCE_HANDOFF.md`, `HOF_REFERENCE_CONFORMANCE_SPEC.md`, or `HOF_EXPORT_GUIDE.md` only if behavior changes require it.

## Task 1: Repair the DPIP 8-Word Call Contract

**Files:**
- Modify: `app/kmb_hof/generation.py`
- Test: `tests/test_generation.py`

**Interfaces:**
- Each call uses `generate_dpip_8word_item(stop_name, eng_text, chi_text, output_stem, ...)` and supplies `eng_text` from the corresponding welcome or stop record.
- Welcome and stop paths apply the same explicit Chinese marker policy.

- [ ] **Step 1: Add a production-path regression.** Create a minimal `RouteView` with welcome and regular stop records, call `_run_dpip_8word_family` with available renderer resources (or a test double with the exact required signature), and assert no failure says `eng_text` is missing.
- [ ] **Step 2: Confirm failure.** Run `.venv/bin/python -m pytest tests/test_generation.py -k '8word' -q`; expected: the new test reproduces the missing-argument failure.
- [ ] **Step 3: Fix both calls.** Supply `welcome_en` and `stop.name_en` respectively. Apply the chosen marker transformation consistently to both `chi_text` arguments.
- [ ] **Step 4: Verify.** Run `.venv/bin/python -m pytest tests/test_generation.py tests/test_dpip_basic.py -q`.

## Task 2: Correct Sequence Classification and Terminal Derivation

**Files:**
- Modify: `app/kmb_hof/route_data.py`
- Test: `tests/test_route_data.py`
- Test: `tests/test_export_plan.py`

**Interfaces:**
- Classification distinguishes ordinary stops, section boundaries, control/blank rows, and welcome/thank-you announcements.
- Terminal lookup selects the last real non-announcement stop after skipping controls.

- [ ] **Step 1: Add classifier tests.** Cover `BLANK*` and other controls at sequence 999, `SECT*` at 998, and adjacent real stops; assert controls are not treated as display stops.
- [ ] **Step 2: Add terminal tests.** Add fixtures with trailing 998/999 controls and terminal-adjacent announcements; assert selection returns the actual last stop.
- [ ] **Step 3: Confirm failure.** Run `.venv/bin/python -m pytest tests/test_route_data.py tests/test_export_plan.py -q`; expected: edge-case assertions fail.
- [ ] **Step 4: Implement classification and reverse scan.** Use sequence position and known ID families; preserve control records but exclude them from terminal candidates.
- [ ] **Step 5: Verify.** Re-run the same targeted test command.

## Task 3: Pair Direction Views and Unify HOF IDs

**Files:**
- Modify: `app/kmb_hof/hof_builder.py`
- Modify: `app/kmb_hof/generation.py`
- Test: `tests/test_hof_builder.py`
- Test: `tests/test_generation.py`

**Interfaces:**
- `build_hof_from_route(route_view, ..., opposite_view=None, ...)` preserves single-view calls; pairing requires same route/type, distinct bound, and a unique counterpart.
- One shared helper returns the occurrence/direction salt used for both stopreporter creation and infosystem ID lookup.
- Builder validation rejects duplicate IDs and IDs absent from stopreporters before serialization.

- [ ] **Step 1: Test shared-stop resolution.** Build opposite-bound views that share stops; assert each emitted infosystem name/ID pair maps to the exact stopreporter identity.
- [ ] **Step 2: Test pair eligibility.** Cover unique, missing, and ambiguous opposite views; a missing view must not produce a reversed list.
- [ ] **Step 3: Confirm failure.** Run `.venv/bin/python -m pytest tests/test_hof_builder.py tests/test_generation.py -q`.
- [ ] **Step 4: Centralize identity salt.** Derive occurrence and direction salt once, use it for record creation and list references, and make synthetic records bound-specific.
- [ ] **Step 5: Add pre-serialization checks.** Verify uniqueness, list length equality, and reference existence; raise the established builder error with the offending name/ID.
- [ ] **Step 6: Verify.** Re-run builder and generation tests.

## Task 4: Construct Direction-Specific Lists, Labels, and DDU Counts

**Files:**
- Modify: `app/kmb_hof/hof_builder.py`
- Test: `tests/test_hof_builder.py`
- Test: `tests/test_final_review_findings.py`

**Interfaces:**
- Each direction's ordered list, terminal, synthetic identities, labels, section counts, and fare values derive from that direction's `RouteView`.
- Eligible stops expand in autoskip, PHTH, ordinary order; only matching direction termini enter each list.
- Missing opposite data or destination is unresolved, not fabricated.

- [ ] **Step 1: Test list order and synthetic direction ownership.** Use asymmetric paired views and assert each list contains only its own synthetic entries and actual ordered stops.
- [ ] **Step 2: Test labels and section counts.** Assert endpoint `name_en` takes precedence over bound text, terminus destination is fallback, and directional counts differ correctly.
- [ ] **Step 3: Test one-view behavior.** Assert the available list is not reversed and the missing direction is explicitly unresolved.
- [ ] **Step 4: Run builder tests and confirm failures.** Run `.venv/bin/python -m pytest tests/test_hof_builder.py tests/test_final_review_findings.py -q`.
- [ ] **Step 5: Implement direction-local construction.** Build parallel names/IDs and DDU fields from the relevant view; keep shared PHTH identity/display/durations exact.
- [ ] **Step 6: Verify.** Re-run the targeted command and HOF serialization tests.

## Task 5: Resolve Directional Full and Section Fares

**Files:**
- Modify: `app/kmb_hof/fare_data.py`
- Modify: `app/kmb_hof/hof_builder.py`
- Modify: `app/kmb_hof/generation.py`
- Test: `tests/test_fare_data.py`
- Test: `tests/test_hof_builder.py`
- Test: `tests/test_export_plan.py`

**Interfaces:**
- Fare lookups accept route, actual bound, and enough route-type/sequence context to disambiguate candidates.
- Shared fare-description helper serves both single- and multi-route reports.
- Supplemental mapping only overrides its owning direction and preserves opposite fares.

- [ ] **Step 1: Test bound mapping.** Cover Chinese workbook bounds mapped to feed bounds, multiple route candidates, and ambiguous selections remaining unresolved.
- [ ] **Step 2: Test supplemental mapping.** Cover stop IDs, non-contiguous sequences, section endpoints, direction ownership, conflicting data, and missing values; unknown remains `-1.0`.
- [ ] **Step 3: Confirm failure.** Run `.venv/bin/python -m pytest tests/test_fare_data.py tests/test_hof_builder.py -q`.
- [ ] **Step 4: Implement canonical fare resolution.** Thread bound through full-fare call paths and map supplemental entries by stop identity and sequence; accept only unambiguous matches.
- [ ] **Step 5: Scope reviewed values.** Key overrides by route selection; prove one route's reviewed fare does not affect another.
- [ ] **Step 6: Consolidate summaries.** Use one fare-description helper in both manifest paths without changing output schema.
- [ ] **Step 7: Verify.** Run `.venv/bin/python -m pytest tests/test_fare_data.py tests/test_hof_builder.py tests/test_export_plan.py -q`.

## Task 6: Make Audio Failures Field-Local

**Files:**
- Modify: `app/kmb_hof/hof_builder.py`
- Test: `tests/test_hof_builder.py`
- Test: `tests/test_audio.py`

**Interfaces:**
- Audio resolver errors are isolated to one field, recorded unresolved, and do not discard other fields or the route.
- Valid audio/control records remain in HOF output.

- [ ] **Step 1: Add a single-field failure test.** Raise `AudioValidationError` for one audio field while other fields succeed; assert HOF construction succeeds and only that field is unresolved.
- [ ] **Step 2: Add control audio test.** Verify a blank/control row with valid audio remains represented.
- [ ] **Step 3: Confirm failure.** Run `.venv/bin/python -m pytest tests/test_audio.py tests/test_hof_builder.py -q`.
- [ ] **Step 4: Handle expected audio errors at the field boundary.** Preserve valid field values and record the failed field; do not catch unrelated programming errors.
- [ ] **Step 5: Verify.** Re-run audio and builder tests.

## Task 7: Align Runtime Names, Asset Stems, and Texture Eligibility

**Files:**
- Modify: `app/kmb_hof/naming.py`
- Modify: `app/kmb_hof/export_plan.py`
- Modify: `app/kmb_hof/generation.py`
- Modify: `app/kmb_hof/textures/dpip_basic.py`
- Modify: `app/kmb_hof/textures/dpip_long.py`
- Modify: `app/kmb_hof/textures/led.py` only if page parsing cannot be handled at the call boundary.
- Test: `tests/test_asset_naming_regression.py`
- Test: `tests/test_dpip_basic.py`
- Test: `tests/test_dpip_stop_name.py`
- Test: `tests/test_led_textures.py`
- Test: `tests/test_task6_integration.py`

**Interfaces:**
- Runtime-name and output-stem helpers are separate; stems are collision-resistant and based on the correct trip/stop identity.
- DPIP, LONG, LED, and audio families follow explicit marker/page-count rules.
- Blank/control eligibility is explicit per family.

- [ ] **Step 1: Add naming tests.** Cover separator-to-`@` identity, preservation of existing markers, distinct autoskip/ordinary stems, and trip identity independent of welcome text.
- [ ] **Step 2: Add blank/page tests.** Verify blank DPIP handrail asset, no blank LED output, and multi-page rendering.
- [ ] **Step 3: Add collision tests.** Assert one output per semantic identity and no LONG family overwrite/double write.
- [ ] **Step 4: Confirm failures.** Run `.venv/bin/python -m pytest tests/test_asset_naming_regression.py tests/test_dpip_basic.py tests/test_dpip_stop_name.py tests/test_led_textures.py -q`.
- [ ] **Step 5: Implement separate naming/eligibility rules.** Keep HOF identity out of filename normalization, derive trip keys from route identity, and route controls only to allowed families.
- [ ] **Step 6: Verify integration assets.** Run `.venv/bin/python -m pytest tests/test_task6_integration.py -q`; assert paths are unique and required seed/end pages exist.

## Task 8: Make Reports and Publication Match the Current Run

**Files:**
- Modify: `app/kmb_hof/generation.py`
- Modify: `app/kmb_hof/models.py` only if report API needs per-route selections.
- Test: `tests/test_generation.py`
- Test: `tests/test_task6_integration.py`

**Interfaces:**
- Multi-route reports identify each route outcome and do not present the first selection as the selection for the whole run.
- Manifest artifact status describes files actually published by this run.

- [ ] **Step 1: Add report-selection test.** Verify each multi-route result identifies its route and preserve single-route compatibility.
- [ ] **Step 2: Add stale-output test.** Simulate failed publication with a previous artifact present; assert it is not reported as current output.
- [ ] **Step 3: Confirm failure.** Run `.venv/bin/python -m pytest tests/test_generation.py tests/test_task6_integration.py -q`.
- [ ] **Step 4: Implement run-scoped publication state.** Publish staged outputs only after HOF serialization succeeds and derive manifest statuses from actual outputs.
- [ ] **Step 5: Verify.** Re-run generation and integration tests.

## Task 9: End-to-End Verification and Documentation

**Files:**
- Modify only when behavior requires: `HOF_CONFORMANCE_HANDOFF.md`, `HOF_REFERENCE_CONFORMANCE_SPEC.md`, `HOF_EXPORT_GUIDE.md`.
- Test: `tests/test_task6_integration.py`, `tests/test_hof_export.py`, full suite.

- [ ] **Step 1: Add end-to-end assertions.** Verify HOF serialization/reload, ID uniqueness/resolution, directional fares and unknown sentinels, and asset/manifest freshness in a representative paired-route scenario.
- [ ] **Step 2: Run integration tests.** Run `.venv/bin/python -m pytest tests/test_task6_integration.py tests/test_hof_export.py -q`.
- [ ] **Step 3: Run all tests.** Run `.venv/bin/python -m pytest -q`; distinguish baseline failures and do not weaken relevant assertions.
- [ ] **Step 4: Check repository hygiene.** Run `git diff --check`, inspect `git status --short`, and preserve unrelated logs and dirty files.
- [ ] **Step 5: Update directly affected docs.** Record implemented identity, fare-source, unknown, and publication behavior without duplicating the design in existing guides.
