# DPIP Implementation: Spec Gap Report

## Resolution (2026-10-30)

The findings below describe the original implementation. Fixes are applied in place:

- `textures/dpip_long_input.py` carries raw display rows, effective-stop occurrences,
  and identity-keyed translations. It ports `longStop_extract.py` spacing and roll
  rows in memory, preserving repeated visits and adjacent effective-stop duplicates.
- `generation.py` passes that input to all three long-list families and plans their
  assets from display rows and family-specific geometry, rather than filtered unique
  stops. The duplicate exception handler is removed.
- `TemplateAssets` and preflight include all eight long templates. Reference
  artwork is added to test fixtures; application runs use the external asset
  directory, following the existing packaging convention. The local external
  asset directory already contains these eight files.
- Long rendering uses template artwork, reference colors, progress-column heights,
  roll offsets, effective-stop duplication, and stop-list control/pass/dot rows.
  Font fitting continues below 10px and text measurement has the fallback used by
  the basic generators.
- Regression tests cover pixels/template provenance, control rows, effective
  duplicates, repeated visits, raw-line limits, roll boundaries, and completeness.

Validation: `.venv/bin/python -m pytest tests -q` completed with **1,113 passed,
6 skipped**. `git diff --check` is clean. Licensed production fonts remain external;
image tests use an installed DejaVu font plus controlled/reference templates.

Two source details qualify the original findings:

- Raw display rows originate in `longStop_extract.py`, which transforms
  `effectiveStops` into spaced GenLists; they are not simply HOF sequence lines.
  Fare-section metadata is not a display control row. HOF-only announcements are
  excluded, while explicit display controls are retained.
- The reference color list starts with two `-1` entries and includes the `-` header;
  its page count can differ from dots and stop-list pages for the same route. The
  100-item rejection applies to raw display lines, including generated roll rows.

The original audit is retained below for traceability.

Investigation of `app/kmb_hof/textures/dpip_basic.py` and `app/kmb_hof/textures/dpip_long.py`
against the original reference tooling in
`/mnt/the_dick_disk/users/user/Documents/New folder/DPIPv2`.

Reference sources compared:

| Family | Reference script(s) |
|---|---|
| 8-word | `texGen_8word.py`, `copy_8word.py` |
| 3-stop | `texGen_3stop.py`, `copy_3stop.py` |
| 5-stop | `texGen_5stop.py`, `copy_5stop.py` |
| long route | `texGen_longRoute.py` |
| long color | `texGen_longColor.py` |
| long dot | `texGen_longDot.py` |
| long stop list | `texGen_longStopList.py` |

---

## Original Verdict

`dpip_basic.py` is **faithful to spec** for 8-word, 3-stop, and 5-stop output on
the reference path. Its extra `raqm_layout` fallbacks are defensive additions.

`dpip_long.py` is **not to spec**. All four long families are reimplementations that
match some canvas dimensions and anchors but diverge from reference behavior. The
test suite asserts only page counts, status, and filenames, so the divergence is not
caught in CI.

Review status: every original finding was confirmed, with two qualifications:

- Page thresholds match the reference, but page counts are not reliably equivalent
  because the current code counts filtered `StopRecord` objects instead of GenList lines.
- Missing templates are one root cause, not the only root cause. The current long-family
  API also discards GenList control lines and `effectiveStops` data before rendering.

---

## 1. dpip_basic.py — Conformant

Verified line-by-line against the reference scripts. All match exactly:

### 3-stop (`generate_dpip_3stop_item`)
- Font ladder: `314`, then `size -= 4*i` for `i` in `8..49`, breaking when width `< 2561`.
- English: start `142`, decrement until width `<= 2561`.
- Canvas `2598x558`, color `#e1e6ed`.
- Anchors: CHI `(14,164)` `lm`, ENG `(21,463)` `lm`.
- Blank fallback copies `blank_3stop.png` for empty Chinese.

### 5-stop (`generate_dpip_5stop_item`)
- Sliding-window English wrap (`@` to space if it fits, else newline), first 2 and
  last 2 groups, `max_width=1094`.
- CHI max width `1054`, ENG max width `1680`.
- ENG initial size `65` when `@`/`|` present, else `79`.
- Opens `base_5stop.png`, anchors `(547,240)` `mm` / `(547,457)` `mm`, fill black.
- The `raqm_layout` fallback branches are additive only; they do not change the
  reference path.

### 8-word (`generate_dpip_8word_item`)
- Font size `135`, canvas `1080x181`, text `(540,34)` anchor `mt`.
- Empty page and `_DINGDONG` both copy `rail.png`.

### Trip page seeding (`seed_dpip_trip_pages`)
- 3-stop: blanks `00`,`01` plus 2 trailing blanks (matches `copy_3stop.py`).
- 5-stop: blank `00` plus 4 trailing blanks, end overlay `end_5stop.png` at `(0,550)`
  (matches `copy_5stop.py`).

No defects found. No changes recommended.

---

## 2. dpip_long.py — Not to spec

### 2.1 Long route (`generate_dpip_long_route`, `dpip_long.py:136`)

| Aspect | Reference | Current | Impact |
|---|---|---|---|
| Base image | `Image.open('Template 2023/longRoute_Base.png')` | `Image.new(2598,755)` — template ignored | Missing base artwork; wrong visual output |
| Text/background colors | `#e1e6ed` text drawn on the template | black text on a flat `#e1e6ed` canvas | Inverted foreground/background treatment |
| Font shrink floor | `drawitem` decrements with no floor | `_auto_scale_text` stops at `size > 10` (`:73`) | Long route text overflows at 10px |

The four layout positions (`1593,76`; `1539,247`; `1364,414`; `1196,587`) and the
`len(inputChi) > 6` branch are ported correctly; the failure is the base image and
the shrink floor.

### 2.2 Long color (`generate_dpip_long_color`, `dpip_long.py:240`)

| Aspect | Reference | Current | Impact |
|---|---|---|---|
| Base image | `Image.open('longColor_Base.png')` | `Image.new(2048,100)` | Missing base artwork |
| Column heights | Derived per stop from GenList line index (`0..step`) | Every stop a **full-height** `0..100` column | Produces a solid grey block, not a progress bar |
| Roll markers | `stepList0[k]==44 and stepList0[k-1]==37` inserts `41,41,41` and `rollAmount += 40` | Not implemented | No gaps for roll points |
| Effective stops | Injected from `effectiveStops_*.json` (`')'` entries duplicate prior stop) | Not implemented | Wrong bar geometry |
| Max stops | Raw `len(listLine) > 100` | `len(served_stops) > 100` (filtered) | Off-by-N when control lines exist |
| Page split | `_2` if `len(stepList) > 41`, `_3` if `> 82` | Thresholds are 41/82, but applied to filtered/deduplicated stops | Can produce the wrong page count |

### 2.3 Long dot (`generate_dpip_long_dot`, `dpip_long.py:314`)

| Aspect | Reference | Current | Impact |
|---|---|---|---|
| Marker art | `Image.open('longDot.png')` pasted | 10x10 ellipse fabricated in code | Wrong art |
| X position | `25 + step*49` where `step` is a line index with roll offset | `25 + (idx % 42)*49` | Resets every 42 stops regardless of GenList layout; dots after the reset use unrelated columns |
| Roll markers | `rollAmount += 42` at the reference roll boundary | Not implemented | Wrong x for post-roll stops |
| Y position | `144 + 72*i` | `pos_y = 144`, `+= 72` | OK |
| Max stops / page count | Raw GenList lines determine rejection and `stepList` length determines suffix pages | Filtered served-stop count drives both | Control/effective-stop records can change acceptance and page count |

### 2.4 Long stop list (`generate_dpip_long_stop_list`, `dpip_long.py:434`)

| Aspect | Reference | Current | Impact |
|---|---|---|---|
| Chrome | Pastes `longStop_Head/Stop/Pass/End/Row` pngs | `Image.new` only | No headers, row separators, pass rows, or end cap |
| Per-line markers | `-` stop, `=` end, `\n` pass, `.` dot | Assumes every item is a stop row | Structure lost |
| Name source | CHI translation table lookup | `StopRecord` names | Different data path |
| Text fill | `(0,0,0,0)` transparent | `"black"` (`:456`, `:460`) | Text color wrong |
| Page split | Raw GenList lines are sliced 41 per page, up to 3 | Served stops are sliced 41 per page | Same thresholds, different input cardinality |
| `heightList` | 41 row heights | Same table | OK |

### 2.5 Shared helper drift

`_textsize` in `dpip_long.py:51` has no `getbbox()` fallback, so it raises on
`raqm_layout` failures where `dpip_basic._textsize` (`dpip_basic.py:35`) survives.

### 2.6 Caller and input-contract defects (`generation.py`)

These defects are outside `dpip_long.py` but directly affect its outputs:

| Severity | Location | Defect | Impact |
|---|---|---|---|
| High | `generation.py:997-1003` | Long-color deduplicates by `stop_id`; dot and stop-list preserve route occurrences through `_numbered_trip_stops` | A route that revisits the same stop has fewer color columns/pages than dots and stop-list rows |
| High | `generation.py:970-971`, `1063-1064`, `1149-1150` | Callers intentionally remove section/annotation/control records before invoking long generators | The renderers cannot reproduce GenList line-index geometry, roll markers, pass rows, dots, or section ends even after templates are added |
| Medium | `generation.py:314-325` | Completeness planning repeats the same filtered counts, including unique-stop counting for long-color | CI/completeness checks expect the same wrong files as the generator and therefore cannot expose count drift |
| Low | `generation.py:1212-1231` | `_run_dpip_long_stop_list_family` has two identical consecutive `except Exception` blocks | Second block is unreachable dead code and suggests this path was copied without review |

---

## 3. Missing Template Assets (one root cause)

`check_template_assets` (`app/kmb_hof/textures/common.py:100`) validates only:

- `templates/pixel.png`
- `templates/rail.png`
- `templates/blank_3stop.png`
- `templates/base_5stop.png`
- `templates/end_5stop.png`

The long families require templates that are **not modeled in `TemplateAssets` at all**:

- `longRoute_Base.png`
- `longColor_Base.png`
- `longDot.png`
- `longStop_Head.png`
- `longStop_Stop.png`
- `longStop_Pass.png`
- `longStop_End.png`
- `longStop_Row.png`

Because these paths do not exist in the asset model, the current code synthesizes
everything with `Image.new` and `draw`. Adding the assets is necessary but insufficient:
the generators also need an input model that preserves GenList control lines, raw line
indices, roll points, and `effectiveStops` duplicate entries.

---

## 4. Test Coverage Gap

`tests/test_dpip_long.py` primarily asserts:

- Stop-count to page-count mapping (`41 -> 1`, `42 -> 2`, `82 -> 2`, `83 -> 3`, `> 100 -> failed`)
- `status == "complete"`
- Output filenames (`test.png`, `test_2.png`, `test_3.png`)

There are no pixel, geometry, template-provenance, repeated-stop, control-marker, or
effective-stop assertions, so the long-family divergence is invisible to CI. The
completeness tests derive expected counts from the same filtered helpers used by
generation, so they cannot independently detect the count mismatch.
`tests/test_dpip_basic.py` covers 3/5/8-word behavior adequately.

---

## 5. Recommended Fix Order

1. Define a long-display input model that preserves raw GenList records, control markers,
   repeated route occurrences, and effective-stop duplication; stop passing only filtered
   `tuple[StopRecord, ...]`.
2. Add the eight long template files to `TemplateAssets` and `check_template_assets`.
3. Rewrite `generate_dpip_long_color`, `generate_dpip_long_dot`, and
   `generate_dpip_long_stop_list` to open their templates and port the `stepList`,
   `rollAmount`, pass/section, and effective-stop behavior from the reference.
4. Fix `generate_dpip_long_route` to open `longRoute_Base.png`, draw in `#e1e6ed`,
   and remove the `size > 10` floor (or match reference shrink-to-zero).
5. Make expected-asset planning derive from the new independent long-display model, not
   the same lossy counts used by generation.
6. Port the `getbbox()` fallback into `dpip_long._textsize` and remove the duplicate
   `except` block.
7. Add pixel/geometry and repeated-stop/control-marker regression tests.

---

## Appendix: Reference Behavior Notes

### GenList per-line markers (longColor / longDot / longStopList)

`hof_effectiveStop.py` extracts effective occurrences from HOF stop lists, then
`longStop_extract.py` produces `GenList/longStop_<suffix>/<stopname>.txt`, inserting
pass/header/end rows for short routes and six-dot roll gaps for longer routes.
Reference scripts skip markers:

- longColor: skip lines starting with `.`, `\n`, `=`
- longDot: skip lines starting with `.`, `-`, `\n`, `=`
- longStopList: `-` begins a stop block, `=` ends it, `\n` is a pass row, `.` is a dot row

Line indices (not stop ordinals) drive pixel positions; this is why control lines and
roll markers change layout.

### Effective stops

`lists/effectiveStops_<hof>.json` maps each route stop-list filename to the served
stop names. A name starting with `)` duplicates the previous stop entry in the
reference geometry.

### Filename prefixes (`stop_name_encoder.py`)

- `_` autoskip
- `!` 2 pages, `!!` 3 pages
- `~` 6w/8w differ (8w 1 page), `!~` 8w 2 pages
- trailing `!` English 3/4 line marker
