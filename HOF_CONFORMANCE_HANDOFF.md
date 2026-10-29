# Handoff: KMB-Hof-Creator HOF Conformance Reimplementation

> Status: the fixes listed under "Required Remaining Fixes" are implemented and committed in this repository's history. The "Important Current State" section below is historical. See `HOF_REFERENCE_CONFORMANCE_SPEC.md` section 19 for current behavior.

## User Goal
Continue the HOF builder conformance reimplementation and fix the remaining behavior. The user explicitly said: "fix the remaining items" after a prior implementation/review cycle.

## Canonical Artifacts
Do not duplicate or rewrite these unless requirements change:
- Approved design: `docs/superpowers/specs/2026-10-28-hof-builder-conformance-design.md`
- Detailed implementation plan: `docs/superpowers/plans/2026-10-28-hof-builder-conformance.md`
- Reference findings/spec: `HOF_REFERENCE_CONFORMANCE_SPEC.md`
- Execution ledger/history: `.superpowers/sdd/2026-10-28-hof-builder-conformance/progress.md`
- Prior failure report: `.superpowers/sdd/2026-10-28-hof-builder-conformance/final-completion-report.md`
- Prior final review report is in the conversation history; the three load-bearing findings are restated below.

## Important Current State
The worktree is intentionally dirty. The user authorized working in the current checkout. Current `git status --short` observed:
- Modified: `app/kmb_hof/fare_data.py`
- Modified: `app/kmb_hof/generation.py`
- Modified: `ddu_price_test_log.txt`, `ddu_test_log.txt`, `fare_test_log.txt`, `test_v2_log.txt`
- Modified: `tests/test_fare_data.py`, `tests/test_hof_builder.py`
- Untracked: `tests/test_conformance_gaps.py`, `tests/test_final_review_findings.py`, `tests/test_generation_pairing.py`, `tests/test_task6_integration.py`

Critical history event: a previous implementation agent accidentally ran `git checkout app/kmb_hof/hof_builder.py`, destroying the uncommitted Task 1-6 builder implementation. Do not use destructive commands (`git checkout`, `git reset`, `git clean`, `git restore`) on tracked files. Make a backup/copy or use `apply_patch` only. `app/kmb_hof/hof_builder.py` is currently baseline-like and does **not** accept `opposite_view`.

The existing uncommitted changes in `generation.py`, `fare_data.py`, and tests may be partial remnants. Inspect them carefully and work from the current files, not from old reports as if code still exists.

## Environment / Verification
`.venv` is available and contains optional dependencies. Use:
- `.venv/bin/python -m pytest ...`
- `.venv/bin/python -m pytest -q`

Latest full `.venv` run before the accidental builder revert:
- `550 passed, 8 skipped, 10 failed`
- Failures were stale expectations in asset naming/export/pairing tests plus the three real conformance gaps.

Current surviving conformance-gap tests reproduce the missing builder API:
- `.venv/bin/python -m pytest tests/test_conformance_gaps.py -q`
- Current result: 4 failures, all `TypeError: build_hof_from_route() got an unexpected keyword argument 'opposite_view'`.

## Required Remaining Fixes
These were final-review findings and are load-bearing, not optional:

1. **Directional slot normalization**
   - `build_hof_from_route(route_view, opposite_view)` must normalize actual bounds.
   - Outbound/Y/O/1 belongs in infosystem direction 1 and DDU Y.
   - Inbound/Z/I/2 belongs in direction 2 and DDU Z.
   - Must work when inbound is passed as `route_view` and outbound as `opposite_view`.
   - Unknown/custom bounds need deterministic behavior, as described in the prior report/spec.
   - Add/retain tests in `tests/test_conformance_gaps.py`:
     - `test_directional_slot_normalization_inbound_first`
     - `test_directional_slot_normalization_with_o_i_bounds`

2. **Opposite-view fare resolution**
   - Opposite-view stopreporters must not be created with `-1.0` for both fare fields.
   - Resolve exact `FareDataset` fares with the opposite view's own bound/route sequence, announcement filtering, repeated occurrences, and supplemental RouteFareList ownership/mapping.
   - Both autoskip and ordinary variants must carry identical resolved fare values.
   - Existing fare rules: unknown remains `-1.0`; supplemental data overrides only the direction it owns; never fabricate zero.
   - Add/retain `test_opposite_view_stopreporter_fare_resolution` in `tests/test_conformance_gaps.py`.
   - Prefer shared fare-resolution helpers rather than copying two fragile loops.

3. **Direction-specific synthetic terminus entries**
   - Paired infosystem list 1 must contain only its applicable direction's `~route_code` welcome and `#route_code` thank-you identities.
   - List 2 must contain only the opposite direction's synthetic identities.
   - Stopreporter registration may retain all records needed by both lists, but list construction must filter termini by actual bound/code.
   - Add/retain `test_terminus_synthetic_filtering_by_direction` in `tests/test_conformance_gaps.py`.

4. **Stale tests from the prior full run**
   Update assertions to approved conformance behavior, not weaken them:
   - `tests/test_asset_naming_regression.py`: HOF runtime identity is lossless and separate from asset filename normalization; expect autoskip/ordinary variants.
   - `tests/test_generation_pairing.py`: paired routes now produce one combined builder/HOF contribution, not two builder calls.
   - `tests/test_hof_export.py`: update stop counts and positional fare assumptions for autoskip + ordinary records; use semantic name lookup; preserve display `@` behavior.

## Existing Approved Behavior to Preserve
- Runtime HOF identity uses `name_en` or `stop_id`, without `safe_normalize_output_name`.
- `_hof_display` converts `|` and `>` to `@`, preserves existing `@`.
- Each regular stop emits autoskip `_<name>`, shared PHTH `_PleaseHoldTheHandrail_HKBTS_KMB` where required, and ordinary `<name>`.
- Infosystem names and IDs must be equal length and same-index semantic identity.
- PHTH has exact display `Please Hold The Handrail`, deterministic shared ID, and no duplicate on HOF reuse.
- One-view mode leaves opposite list/count/label unresolved; never reverse the available list.
- DDU counts are independent per direction.
- Exact fare lookup honors bound/route_seq and rejects ambiguous records.
- Supplemental fares map using `RouteFareListEntry.stop_ids`, override only owned direction, preserve opposite FareDataset fare.
- No all-exit support, no HOF.py parser/serializer changes, no aggregate KTKW catalog work.

## Suggested Workflow
1. Invoke `systematic-debugging`, `test-driven-development`, `subagent-driven-development`, and `verification-before-completion` skills.
2. Before editing, inspect current `hof_builder.py`, `generation.py`, `fare_data.py`, and all four conformance-gap tests. Run the current focused failures.
3. Create a safety backup of current files outside Git before any complex refactor; never use destructive Git restore commands.
4. Implement with TDD in small slices: restore `opposite_view` API and core paired builder, then normalization, fare union/resolution, terminus filtering, then stale test updates.
5. Use Sonnet 5.5 / `tokenshop1` for implementation subagents. Use GPT-6.1-sol / `tokenshop3` for review subagents.
6. Run focused tests after each slice, then `.venv/bin/python -m pytest -q`.
7. Run `git diff --check` on changed source/tests. Preserve unrelated generated log changes.
8. Do not claim completion until the full `.venv` suite has fresh evidence and all load-bearing review findings are addressed.

## Model Preferences
User requested:
- Implementation subagents: tokenshop Sonnet 5.5 (`model=claude-sonnet-5-5`, `provider=tokenshop1`), suitable variant usually `high`.
- Review subagents: GPT-6.1-sol (`model=gpt-6.1-sol`, `provider=tokenshop3`), suitable variant usually `high`.

## Safety Warning
The prior agent lost the core builder implementation by running `git checkout` on a dirty file. Do not repeat that. The current uncommitted files are the only working copy of some changes; make backups before refactoring and never reset/restore tracked files.

## Suggested Skills
- `systematic-debugging`
- `test-driven-development`
- `subagent-driven-development`
- `verification-before-completion`
- `receiving-code-review` when applying review findings
- `finishing-a-development-branch` only after all tests/reviews pass and the user chooses integration
