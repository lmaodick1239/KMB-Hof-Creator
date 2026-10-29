# Post-Merge Review Findings

Branch `hof-reimpl-baseline` merged into `master` as `4cb9e43` (merge commit), head of branch `923f97f`.

Source: `/review branch` run after the final whole-branch review. Both findings are non-blocking; neither changes generated output today.

---

## Finding 1 — WARNING: infosystem validation labels precede the single-inbound list swap

**Location:** `app/kmb_hof/hof_builder.py:776` (validation call at `:773`, swap at `:874`)

### Problem

`_validate_infosystem_references` is invoked with the lists labelled statically:

```python
_validate_infosystem_references(
    hof,
    (
        ("direction 1", stop_names_dir1, stop_ids_dir1),
        ("direction 2", stop_names_dir2, stop_ids_dir2),
    ),
)
```

For a single view whose boundary classifies as inbound, the lists are swapped immediately before export:

```python
if dir2_view is None and slot == "inbound":
    stop_names_dir1, stop_names_dir2 = stop_names_dir2, stop_names_dir1
    stop_ids_dir1, stop_ids_dir2 = stop_ids_dir2, stop_ids_dir1
```

Validation therefore runs on the pre-swap arrangement while the error text asserts post-swap meaning. When it fails on that path, the raised `HOFBuilderError` names "direction 1" for entries that will actually be written as `dir2`.

The exported HOF is correct — both lists are validated and the swap preserves name/ID pairing. Only the direction attribution in the error message shown in the unresolved/review UI is wrong.

### Suggested fix

Move the swap above validation so the labels describe the final placement:

```python
if dir2_view is None and slot == "inbound":
    stop_names_dir1, stop_names_dir2 = stop_names_dir2, stop_names_dir1
    stop_ids_dir1, stop_ids_dir2 = stop_ids_dir2, stop_ids_dir1

_validate_infosystem_references(
    hof,
    (
        ("direction 1", stop_names_dir1, stop_ids_dir1),
        ("direction 2", stop_names_dir2, stop_ids_dir2),
    ),
)
```

Note: this requires hoisting the `slot` computation (currently at `:826`) above the validation call at `:773`, because `slot` derives from `dir1_fare_bound`, which is computed in the DDU block. Hoist `slot` (and therefore `dir1_fare_bound`) to just after the direction lists are built, before `_validate_infosystem_references`. Verify `_find_fare_price`/`_supplemental_fares` call order is unaffected.

### Verification

Add or extend a test that forces a validation failure on a single inbound-class view and asserts the failing direction label matches `add_infosystem` placement.

---

## Finding 2 — SUGGESTION: rollback truncates appended records but does not undo in-place mutations

**Location:** `app/kmb_hof/hof_builder.py:888` (the `except BaseException` handler closing `build_hof_from_route`)

### Problem

```python
except BaseException:
    del hof.termini[termini_mark:]
    del hof.stopreporter[stopreporter_mark:]
    del hof.ddu[ddu_mark:]
    del hof.infosystem[infosystem_mark:]
    raise
```

This correctly undoes the records added by the failed build. It does not undo any in-place edit to a record created by an earlier route in the same shared HOF.

Today `add_terminus`, `add_stopreporter`, `add_ddu` and `add_infosystem` only append, so there is no live bug. The rollback contract is, however, nowhere stated: a future edit of a shared record would silently leak across a failed route in `run_generation_multi`, where the accumulated HOF is still exported.

### Suggested fix

Record the assumption at the point of risk:

```python
except BaseException:
    # Rollback assumes the four HOF lists are append-only during a build;
    # any in-place mutation of an existing record must be undone here too.
    del hof.termini[termini_mark:]
    ...
    raise
```

Optionally add a test that patches `add_ddu` to raise and asserts the shared HOF's pre-existing records are byte-identical (current tests only assert list lengths and that a later build succeeds).

---

## Status

| Finding | Severity | Blocking | Fixed |
|---|---|---|---|
| 1 — pre-swap validation labels | WARNING | No | No |
| 2 — rollback contract undocumented | SUGGESTION | No | No |

Full suite at merge: 771 passed, 8 skipped.
