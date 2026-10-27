# KMB HOF Creator Handoff

## Current Objective

Implement the approved route-fare-list integration:

- `routeFareList.json` is the primary section-fare source.
- `JSON_BUS.json` remains the route-level `FULL_FARE` source.
- Explicit `FARE` records corroborate section fares.
- Disagreement between sources is unresolved conflict.
- HOF.py remains the sole authority for `$` formatting, numeric serialization,
  and unresolved-price sentinels.

Approved design:
`docs/superpowers/specs/2026-10-27-route-fare-list-design.md`

Implementation plan:
`docs/superpowers/plans/2026-10-27-route-fare-list-integration.md`

## Completed Worktree Commits

The managed worktree is:
`.kilo/worktrees/feat-route-fare-list-loader-4b5c4a6d838c3543`

Branch: `feat/route-fare-list-loader`

Completed commits:

- `88b66bf` adds route-fare-list models, loader, HTTPS cache/fallback, fixture,
  and initial tests.
- `f44e5f4` fixes the loader to match the real published schema: root
  `routeList` dictionary, composite route keys, `serviceType`, and `orig`/
  `dest` objects or strings.
- `5170584` adds strict route matching, explicit FARE corroboration, conflict
  detection, and backward-compatible resolver parameters.

Task 1 fare tests passed: `44 passed`.
Task 2 report states: `51 passed` in `tests/test_fare_data.py`, plus `63 passed`
across route/HOF tests, `114 passed` total for its targeted run.

The current integration retry is an Agent Manager local session in that same
managed worktree. It was dispatched to complete Task 3 after an earlier
integration session died with a request error. Inspect its status before
starting overlapping work.

## Task 3 In Progress

The integration retry must:

- Wire `fetch_route_fare_list` and the extended `resolve_route_fares` into
  GUI fare loading and generation.
- Add route-fare-list source URL/hash/cache metadata to manifests.
- Add unresolved and source-conflict diagnostics to manifests and warnings.
- Preserve independent family publication behavior.
- Keep HOF.py price encoding untouched.
- Add focused tests in `tests/test_gui.py`, `tests/test_generation.py`, and
  `tests/test_hof_builder.py`.
- Run targeted tests, commit intended changes, and report the commit hash.

The failed prior integration session left partial uncommitted changes in the
managed worktree. Do not reset or discard them. Inspect `git status` and the
diff first; preserve valid changes and complete or correct them.

## Main Workspace State

The main workspace is on `master` and already contains unrelated uncommitted
changes from earlier work. Do not revert them. Current dirty paths include
`app/kmb_hof/fare_data.py`, `generation.py`, `hof_builder.py`, GUI/export files,
and related tests, plus the new approved plan/spec files. Use the managed
worktree for the route-fare-list implementation and avoid mixing branches.

## Next Steps

1. Check Agent Manager status for the Task 3 integration retry.
2. Retrieve and inspect its commit and test report.
3. Review the integration diff against the approved spec, especially the real
   `routeList` schema and HOF.py price boundary.
4. Run `python3 -m pytest -q` from the completed worktree.
5. Run `python3 tests/validate_packaging.py`.
6. Update README or this handoff only if fare-source documentation is stale.
7. Perform a final code review before deciding how to integrate the managed
   branch.

Do not claim native Windows/Linux PyInstaller builds are verified on this Linux
host. Production texture generation still requires user-provided/licensed
assets documented in the existing README.

## Suggested Skills

- `using-superpowers` before any action
- `verification-before-completion` before claiming tests or builds pass
- `systematic-debugging` if integration or test failures appear
- `requesting-code-review` before final review
- `finishing-a-development-branch` when deciding how to integrate the branch
- `kilo-config` for Agent Manager or packaging configuration questions
