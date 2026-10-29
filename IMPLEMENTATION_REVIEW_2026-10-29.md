# Implementation Review — HOF / DPIP / Audio Generator

**Date:** 2026-10-29
**Scope:** verification of the reported findings against the current implementation, and additional defects found while verifying.
**Status:** review + one small fix applied (see [§5](#5-applied-change)).

---

## 1. How the findings were verified

Nothing below is inferred from logs alone. Each item was reproduced against the real inputs.

**Inputs**

| Artifact | Path |
|---|---|
| Workbook | `~/.cache/kmb-hof-creator/workbook_188l5UhBZCs5mXlgId8o6dT_0fVqBF-hI.xlsx` (5.3 MB, 919 routes / 11 512 stops / 82 689 sequence rows) |
| Fare data | `https://static.data.gov.hk/td/routes-fares-geojson/JSON_BUS.json` (fresh download; SHA-256 `1cd38d2e…f2e5` matches the manifest) |
| Supplemental fares | `https://github.com/hkbus/hk-bus-crawling/raw/refs/heads/gh-pages/routeFareList.json` |
| Run output | `.gitignorefolder/NF/manifest.json`, `NF/hof/project_hof_v1.hof`, `NF/hof/project_hof_v2.hof`, `NF/GX7767Electronics/` |
| Reference scripts | `.gitignorefolder/ddu_pos.osc`, `.gitignorefolder/6/GPShoilun.osc`, `.gitignorefolder/8/GPShoilun.osc`, `.gitignorefolder/DPIPv2/*` |
| Reference HOFs | `.gitignorefolder/KTKW.hof`, `Project76K.hof`, `Cherryland_VC_KMB_6W.hof` |
| Reference naming rules | `scratchpad.py` |

**Methods**

- Workbook parsed through the production entry point `app.kmb_hof.workbook._parse_workbook_bytes`.
- Fare dataset materialized with `_normalize_geojson_features` only, mirroring `app/gui/workers.py:133` (no supplemental section fares are ever merged in production).
- HOF accumulation replayed exactly as `run_generation_multi` does it (`generation.py:1590-1625`), then `HOF.save_to_db` called.
- Asset trees compared by content hash, not just by name.
- Baseline test run: `662 passed, 8 skipped` — **no existing test covers any path in this report.**

**Manifest facts used below**

- `25 × failed` out of 3 656 items: 6 `audio HI04N09500`, 5 `dpip_5stop BLANK00001`, 11 `dpip_long_route`, 3 `hof …_all`, 1 `hof project`.
- All 10 routes: `full_fare: ""`, `resolved_section_fares: []`.
- Actual output timestamps: `hof/` directory **2026-10-28 03:37**, but the manifest claims 2026-10-29 — the published HOF/DB are stale from an earlier run because the project export threw.

---

## 2. Verification of the reported findings

### Summary table

| # | Reported finding | Verdict | Cause as reported | Real cause |
|---|---|---|---|---|
| 1 | `UNIQUE constraint failed: stopreporter.busstopID` | **Confirmed** | cross-route collision, missing PHTH-style guard | opposite direction never paired; duplicated per-direction salts |
| 2 | Full/section fares never resolve | **Confirmed** | Chinese bound vs `Y/O/Z/I` | correct, plus: no section-fare source at all |
| 3 | `$-1.0` and `_SANDS` fallback in DDU/busstop | **Confirmed** | empty fare + `HOF.py` fallback | as reported; DDU Y/Z also swapped |
| 4 | Stop 1 has no trip identifier (no welcome record) | **Confirmed** | `terminus_bound` vs `dir1_bound` | `termini` is *always empty* — the check is never reached |
| 5 | DPIP directory/file naming wrong | **Confirmed** | `~`/`!` stripped | true, plus `_` collisions, wrong directory key, double-writing (`stopreporter.name` is affected too — see A12) |
| 6 | `dpip_long_route` Chinese destination empty | **Confirmed** | code reading `termini[0].destination` is defective | that code does not exist; the empty `termini` tuple is the cause |
| 7 | `BLANK00001` breaks 5-stop | **Confirmed** | `_classify_sequence_record` misclassifies | classification *is* wrong (`seq 999` + `BLANK*`), and the 5-stop family also ignores `record_kind` |
| 8 | Audio 404 crashes HOF | **Confirmed** | uncaught `AudioValidationError` | as reported (reproduced) |
| 9 | `_` stripping breaks runtime lookup | **Confirmed** | names not prefix-encoded | true for `_`; far larger issues in same area |
| 10 | Multi-trip merging in workbook parser | **Not reproducible** | two `start` values for 101/堅尼地城 | one `start` only; the real defect is `seq 998`/`999` control-row classification |

Detail follows.

---

### Finding 1 — HOF export fails with `UNIQUE constraint failed: stopreporter.busstopID`

**Verdict: confirmed.** Reproduced end-to-end: chaining all 10 route views produces **793 stopreporter rows** and `save_to_db` raises `sqlite3.IntegrityError: UNIQUE constraint failed: stopreporter.busstopID`.

`HOF.py:369-374` honours `provided_id` and `HOF.py:808-812` declares `busstopID TEXT primary key`, so any duplicate UUID aborts the whole project export. `HOF.load_from_hof` (`HOF.py:1451-1465`) silently de-duplicates on reload, so the natural fix path hides the bug.

Two independent causes, both real:

1. **The paired builder is never used.** `generation.py:1600-1606` calls `build_hof_from_route(...)` without `opposite_view`. `hof_builder.py:355-403` implements directional normalization, and `tests/test_conformance_gaps.py` covers it, but nothing in production passes the argument. Both directions of a route are therefore folded into `route_view` and each stop emits per-direction rows.
2. **The per-occurrence salt is not unique per direction.** `hof_builder.py:658` builds `occ_suffix = f"_seq{dir1_seq or 0}_{dir2_seq or 0}"` and lines 662-697 salt the UUID with `{stop_id}_autoskip{suffix}` / `{stop_id}_ordinary{suffix}`. When stop `X` is at sequence 12 in both directions, both occurrences produce `..._seq12_0` for dir 1 and `..._seq0_12` for dir 2 — but in single-view mode both directions come from the same view, so the strings collide.
3. **Synthetic terminus UUIDs collide too.** `welcome_{terminus_code}` / `thankyou_{terminus_code}` (lines 721, 753) are identical for both directions because `termini` codes are `{route}-{Chinese bound}` regenerated per view.

Duplicate names are also present (164 duplicated name pairs), so a name-indexed lookup would silently resolve to the wrong UUID even after the PK conflict is fixed.

**Repro**

```python
views = [svc.select(RouteSelection(*s)) for s in ALL_10_SELECTIONS]
# chain build_hof_from_route(hof=accumulated) exactly as generation.py does
accumulated.save_to_db("out.db")   # IntegrityError: UNIQUE constraint failed: stopreporter.busstopID
```

---

### Finding 2 — Full fares and section fares never resolve

**Verdict: confirmed.** Every one of the 10 routes has `full_fare: ""` and `resolved_section_fares: []`.

**Correction to the reported analysis:** the claim that `RouteFareRecord.route_id` holds a government integer surrogate key (e.g. `"12345"`) is **false**. `_normalize_geojson_features` (`fare_data.py:480`) reads `ROUTE_ID` → `routeNameE` → `routeId`, and the government file has **no** `ROUTE_ID` key, only `routeId: 1482`. Every record therefore gets `route_id = "606"` / `"101"`. Verified:

```
('101', 1, '12.2', 'KMB+CTB') × 50
('101', 1, '12.9', 'KMB+CTB') × 90
('101', 2, '12.9', 'KMB+CTB') × 35
('606', 1, '12.9', 'KMB+CTB') × 94
('606', 2, '12.9', 'KMB+CTB') × 41
```

So causes 1, 2 and 4 of the report hold; cause 3 does not.

Real chain:

1. No composite match: `f"{route_id}-{bound}"` = `"101-堅尼地城"` is never a `route_id`.
2. `route_id_matches` is non-empty, so the `bound` branch at `fare_data.py:377` runs.
3. `expected_seq = 1 if bound in ("Y","O") else 2 if bound in ("Z","I") else None` → `None` for `"堅尼地城"`.
4. With `expected_seq is None` the function falls straight through to `return None` (line 408). The `len(fare_dataset.routes) == 1` legacy fallback at line 393 is inside the `expected_seq is not None` branch and can never run against the real 56 103-record file.

**Second, independent blocker:** the file is a *stop-level* GeoJSON (one feature per stop, `routeSeq` 1/2, `stopSeq` 1..N). It contains **no fare arrays at all**. Section fares can only come from the supplemental feed, and **no production code ever calls `parse_section_fares` / `resolve_route_fares`** — they exist only in tests. Even with the bound fix, `find_route_fare(...).section_fares` is `()` and `_find_fare_price` returns `None` for every stop.

A key-related nuance worth recording: 101 has **two distinct outbound services** in the same `routeSeq` (`fullFare` 12.2 × 50 and 12.9 × 90, `specialType` 0/1). `find_route_fare` already rejects ambiguous `route_seq` duplicates (`fare_data.py:387-389`), so 101 outbound will stay unresolved unless service type is part of the key.

---

### Finding 3 — `$-1.0` in the route header and `_SANDS` in the section-fare slots

**Verdict: confirmed.** Observed in `NF/hof/project_hof_v1.hof`:

```
[addbusstop]
101
KENNEDY TOWN|BUS TERMINUS          3
KWUN TONG|YUE MAN SQ. B/T           2
$-1.0
$-1.0
```

and for every intermediate stop:

```
[addbusstop]
_SANDS STREET
SANDS STREET
03 03 09
_SANDS STREET
_SANDS STREET
```

- `hof_builder.py:960-961` passes `-1.0` for both DDU prices when `full_fare_value` is `None`; `HOF.Busstop_DDU` formats that as `$-1.0`.
- `HOF.py:379/384` renders the record's own `name` (PHTH uses `comment`) whenever the fare is `-1.0`. Reproduced directly:

```python
h.add_stopreporter(name='A', EngDisplay='A', Outbound_sectionfare=-1.0, Inbound_sectionfare=-1.0, comment='Welcome')
str(h.stopreporter[0])
# -> "$ ... Welcome / Welcome"      (comment used)
h.add_stopreporter(name='_SANDS', EngDisplay='SANDS', Outbound_sectionfare=-1.0, ...)
# -> "_SANDS / _SANDS"              (name used)
```

- `bcp` in `ddu_pos.osc:573-585` only accepts `$0`..`$9` prefixes, so `$-1.0` is unparseable and `_SANDS` is shortened to `_SANDS`/6 chars and discarded. That is the intended "no section fare" behaviour, so the visible defect is the `$-1.0` header, not the `_SANDS` fallback.
- **Additional, not in the report:** the DDU section counts are swapped for Chinese bounds. `hof_builder.py:934-953` tests `dir1_bound in ("Y","O","1")`; the bound is `"堅尼地城"`, so it takes the "inbound" branch. Verified: `sectiontimes_Y=-1`, `sectiontimes_Z=3` for 101/堅尼地城 even though three SECT markers belong to that outbound list.

---

### Finding 4 — Stop 1 of `[infosystem_busstop_list]` has no trip identifier

**Verdict: confirmed; the cited cause is not the operative one.**

Observed list begins `103 / 101 / _NGAU TAU KOK|STATION` — the first regular stop, with no `~`/`!` welcome identity.

`terminus_bound in ("Y","O","1") and dir1_bound in (...)` (`hof_builder.py:833-838`) would indeed be `False` for `"堅尼地城"`, **but the code never gets that far**, because `RouteDataService.select` produces `termini == ()` for every route. Verified for 101/堅尼地城, 101/觀塘裕民坊, 606/小西灣藍灣半島, 606/彩雲豐盛街.

Cause: `route_data.py:193-201`

```python
terminal = next(
    (seq for seq in reversed(classified_sequences)
     if seq.record_kind == "stop"
     and seq.sequence != 0
     and seq.start is None
     and not seq.stop_id.endswith(("W", "G"))),
    None,
)
```

Every real trip ends with `…<route>G` (e.g. `KE01T10000101G`) and starts with `…<route>W`, i.e. with `sequence == 0`; the last candidate with `start is None` after the `G` row does not exist, so `terminal` is `None`.

**Consequences beyond the missing list entry**

- No `~route_code` welcome stopreporter and no `#route_code` thank-you stopreporter are created anywhere in the project HOF.
- The reference pairs stop 0 and stop 1 as the same trip identity: `KTKW.hof` stop 0 `33` / stop 1 `~33_YT`; `Project76K.hof` stop 0 `76K` / stop 1 `!76KSSCHTOLPE`; `Cherryland_VC_KMB_6W.hof` stop 0 `4` / stop 1 `!4TOCTS_KMB_CLGPS`. So the pairing matters, and it is absent.
- `get_welcome_stop` still works off the `W` row, which is why welcome *text* appears in `8_words_chi` while the HOF identity is missing.

---

### Finding 5 — DPIP directory and asset naming

**Verdict: confirmed and significantly understated.** Observed tree:

```
DPIP_data_Microsoft_JhengHei/
  3_stop_mon/{CHEERFUL GARDEN, CHOI WAN ESTATE, WELCOME ONBOARD}/
  LONG_5_stop/{CHEERFUL GARDEN, CHOI WAN ESTATE, WELCOME ONBOARD}/
  LONG_base_color/{CHEERFUL GARDEN.png, CHOI WAN ESTATE.png, CHOI WAN ESTATE_2.png,
                   WELCOME ONBOARD.png, WELCOME ONBOARD_2.png, ~101_KTBT.png, ~101_KWT.png}
  LONG_dot/~101_KTBT.png ~101_KWT.png ~606_CHG.png ~606_CWE.png ~606_CWE_2.png
           ~606_FSSBT.png ~606_IRBT.png ~606_IRBT_2.png
  LONG_route/~101_KTBT.png ~101_KWT.png
  LONG_stop_list/(same eight files as LONG_dot)
```

**5a. `~`/`!` and punctuation are stripped instead of preserved.**
`safe_normalize_output_name` → `normalize_output_name` (`textures/common.py:143-175`) replaces `@ | ~` and all non-alphanumerics with spaces. `"NGAU TAU KOK|STATION"` becomes `NGAU TAU KOK STATION`, while the HOF list keeps `NGAU TAU KOK|STATION`. `GPShoilun.osc:921/1672/1946` build paths from `nowhoilun_busstop`, the literal HOF list entry, so nothing matches.

**5b. `_` is not preserved → autoskip and ordinary variants collapse.**
`safe_normalize_output_name('_SANDS STREET')` and `(…'SANDS STREET')` both return `'SANDS STREET'`. `_served_hof_stop_names` (`generation.py:62-79`) emits both identities, and the second write overwrites the first. Verified on disk: `Sound/`, `mon/`, `6mon/`, `8_words_chi/` contain **zero** files starting with `_`.

**5c. The 3-stop/5-stop directory key is the welcome record.**
`get_dpip_stop_name` (`export_plan.py:180-212`) prefers `get_welcome_stop(...)[1]`, i.e. `"WELCOME ONBOARD"` for nearly every route in the workbook (confirmed across 130+ route/bound/type combinations). `GPShoilun.osc:1246` uses `DPIP_stop_name` = stop index 1 of the HOF list, i.e. the *trip identity*, not the welcome text. Direct consequence: the three folders above are shared by all 10 route variants and later writes overwrite earlier ones.

**5d. Route-level LONG families are written twice, under two naming schemes.**
`build_hof_from_route` uses `get_route_dpip_name` → `~<route>_<code>`; `_run_dpip_long_color_family` (`generation.py:716`) uses `get_dpip_stop_name` → `WELCOME ONBOARD`; and `dpip_long.py:249` (`img_base.save(output_path)` with `output_stem`) plus `:343` write `<stem>.png` regardless of the `_2`/`_3` targets the planner computed. Hence both `WELCOME ONBOARD.png` and `~606_*` files, plus `_2` duplicates in `LONG_base_color`.

**5e. Duplicate content confirms the 5c collision.** Content-hash comparison of `NF/GX7767Electronics/GX7767_GPSHoilun/DPIP_data_Microsoft_JhengHei`: 434 PNGs, 89 duplicate groups (215 files). Every page of `3_stop_mon/CHOI WAN ESTATE` is byte-identical to `3_stop_mon/WELCOME ONBOARD`.

**5f. Reference files are not written for terminals.** `DPIPv2/copy_5stop.py` copies `blank_3stop.png` as `00.png` per route directory, appends `end_5stop.png` at the trip end, and pads four blanks; `copy_3stop.py` seeds `00.png`/`01.png`. The generator starts at `01.png` and never emits `00.png` or end markers.

**5g. `/` handling is now resolved — see §5.** `~101_KWT` **was correct** (2 letters of word 1 + first of word 2). The code only produced it through an accidental `/`-specific branch. Per the operator's clarification the rule is the general one, *after* removing terminus wording, which also makes `~101_KTBT` → `~101_KET` etc. Fixed and tested.

---

### Finding 6 — `dpip_long_route` fails with "Destination Chinese text empty"

**Verdict: confirmed; the quoted code does not exist.**

`_run_dpip_long_route_family` (`generation.py:637-642`):

```python
destination_tc = ""
destination_en = ""
if route_view.termini:
    destination_tc = route_view.termini[0].destination
    destination_en = route_view.termini[0].destination
```

`route_view.termini` is always empty (Finding 4), so both fields stay `""` and `generate_dpip_long_route` (`textures/dpip_long.py:119-124`) returns `failed`. All 11 manifest failures are explained by this one line.

Additionally, when a terminus *is* present, both fields are assigned the same value, so `destination_en` receives Chinese text. Per the operator, the fallbacks should be `route_view.selection.bound` (Chinese, e.g. `堅尼地城`, `小西灣藍灣半島`) and the terminal stop's `name_en`.

---

### Finding 7 — `dpip_5stop BLANK00001` fails

**Verdict: confirmed; the cited cause is wrong.**

`BLANK00001` rows are at `sequence == 999` (5 rows: 606 不上耀東, 606 經彩石里不上耀東, 606 不入環翠道, 606 彩雲豐盛街 不上耀東, 606 彩雲豐盛街 不入環翠道). `_classify_sequence_record` (`route_data.py:87-89`) already returns `"annotation"` for `seq == 999` with `ATTEN`/`NOTE`… but **not for `BLANK`**, so these rows are returned as `"stop"`.

The 5-stop family then fails because `_run_dpip_5stop_family` (`generation.py:538-541`) filters only on `record_kind == "stop"`, `seq != 0` and `not stop_id.endswith("G")`. It never excludes `"annotation"`, so `"stop"` and `"annotation"` rows are treated identically and `BLANK00001` (empty `name_tc`, empty `name_en`) reaches `generate_dpip_5stop_item`, which returns `failed` (`textures/dpip_basic.py:336-341`).

Same defect at other sequence numbers (70 rows total in the workbook):

| Route | Bound | Type | Seq | Stop id |
|---|---|---|---|---|
| 62X | 兆康站南 | 正常 | 22 | `NOTE000750` (names empty) |
| 690S | 坑口 | 正常 | 12 | `NOTE000670` |
| 690S | 中環交易廣場 | 正常 | 9 | `NOTE000690` |
| 75X | 九龍城碼頭 | 正常 | 6 | `NOTE000670` |
| N116 | 慈雲山中 | 正常 | 10 | `NOTE019000` |

None of those are in this run, so they are latent.

**Agreed behaviour** (per operator): a blank stop stays blank in Chinese and English, mirroring the workbook; DPIP must copy `handrail.png` for it; LED must not generate it. **Audio must still be generated and must stay in the HOF** for blank stops — the workbook's blank rows are there precisely to host in-route audio/controls, and the reference `.hof` files keep those records (`Project76K.hof` carries `_DingDong*` audio records with no display text). So `BLANK00001` belongs in `[addbusstop]` with its real `ChiSeconds`/`EngSeconds`/`ManSeconds`, just with empty Chinese/English display.

Correction to the earlier draft of this report: `BLANK00001` was *not* one of the 404 items — its audio is served. The only 404 in the run is `HI04N09500` (Finding 8). `BLANK00001` fails in the texture families, not the audio family, and that remains the defect to fix.

---

### Finding 8 — Audio 404 aborts HOF accumulation

**Verdict: confirmed.** Reproduced:

```python
assemble_audio(cantonese_file='https://rrstopreporter.github.io/kmbsound_A/HI04N09500_A.mp3', ...)
# -> AudioValidationError: Failed to download URL '…HI04N09500_A.mp3': HTTP Error 404: Not Found
```

`audio.py:115-138` raises for any non-404-retry failure. `hof_builder.py:602-636` calls `_resolve_audio_filename` for `audio_tc` / `audio_en` / `audio_pth` with no `try`, so the exception unwinds to `generation.py:1631`, which records `HOF accumulation failed for <route>` and **skips the route**. Three `hof …_all` failures follow.

Diagnostics that pin it further:

- The multiple variables for `HI04N09500` resolve to the same 404 URL (`HI04N09500_A.mp3`), so a single bad stop kills a whole route.
- The failure is data-side, not generator-side: the URL simply does not exist upstream. A single missing file must degrade one field, never the whole route.

**Fix direction:** catch `AudioValidationError` per field inside `hof_builder.py:602-636`, record an `UnresolvedField` with `ChiSeconds`/`EngSeconds`/`ManSeconds` = 0, and continue the route. Audio that *does* exist must still be generated and still be carried into the HOF (see Finding 7).

**Correction — PHTH durations are correct as-is.** An earlier draft of this report claimed PHTH should carry `NS NS 18` and that `ManSeconds = 0` was a defect. Both claims were wrong:

- `NS NS 18` in `KTKW.hof:2639-2641` belongs to `_!WTSTempleKMBFareSaver`, an unrelated FareSaver record, not to PHTH.
- The reference PHTH record is `KTKW.hof:3839-3843`: `_PleaseHoldTheHandrail_HKBTS_KMB` / `PLEASE HOLD THE@HANDRAIL` / `03 04`. Two values, no `ManSeconds`, which is exactly what `Line2String` produces for `ChiSeconds=3, EngSeconds=4`.

So the required change is only: give the shared PHTH record the fixed defaults `ChiSeconds=3, EngSeconds=4` (`hof_builder.py:578-586` currently passes `0/0/0` plus `comment="PHTH"`, which also makes `HOF.py:379/384` substitute the comment into both fare slots). The `03 03 09`-style `Line2String` behaviour for real stops is correct and must not be "fixed" by forcing durations.

---

### Finding 9 — `_` stripping breaks runtime audio/LED lookup

**Verdict: confirmed.** See 5b for the mechanism (`normalize_output_name` does not treat `_` as a prefix). `GPShoilun.osc:1334` decides autoplay from `nowhoilun_busstop[0] == "_"`, so an autoskip stop with only an unprefixed file plays nothing. The `@`-flattening half of the same problem is **A12**, which affects `stopreporter.name` for every stop with a `|` in its English name (`EngDisplay` is already correct).

**Scope note, correcting the report:** in this workbook only two 101/606 stops are `~`-only (`LOWER|NGAU TAU KOK EST>PARK`, `SHEK TONG TSUI|UC COMPLEX`), so the `~`/`!` page-prefix problem is latent here, whereas the `_`/ordinary collision is already destructive (5b).

**Design gap behind it:** the reference (`scratchpad.py:143-157`) *derives* the prefix from the Chinese text:

```python
c8 = name_tc.replace("|","@").replace(">","@").count("@")
c6 = name_tc.replace("|","@").replace(">","@").replace("~","@").count("@")
lead = {"(2,2)":"!!", "(1,2)":"~!", "(1,1)":"!", "(0,1)":"~"}.get((c8,c6), "")
tail = "!" if runtime_name(name_en).count("@") == 3 else ""
```

Nothing in `app/` implements this. `naming.runtime_name` normalizes `|`/`>` only, and `naming.hof_display` keeps `~`/`!` as `@`; `textures/led.py:38` can *parse* such a prefix but nothing ever *creates* one. Output therefore uses bare names with no page/skip encoding. 2 stops in this dataset are affected by the `~`-only `(0,1)` case; all are affected by the missing `_`.

---

### Finding 10 — Multi-trip merging in the workbook parser

**Verdict: not reproducible on this workbook.**

101/堅尼地城/正常 has exactly **one** `start` (`KW16T11000`) across 73 rows, and `stops` contains a single `NG05W10000` at sequence 1. There is no second trip to merge, and no interleaved duplicate sequence numbers.

Where multiple `start` values *do* exist (8 route/bound/type keys), they are separate variants, not merged trips:

| Route | Bound | Type | Starts |
|---|---|---|---|
| 265S | 香港教育大學 | 經元朗特別班 | `TU04T10500`, `TI04T09000` |
| 268P | 朗屏站 | 正常 | `None`, `KW12T14500` |
| 285A | 火炭駿洋(循環線) | 正常 / 只往駿洋 | `FO03T10000`, `FO02T10000` |
| A41 | 機場 | 經國泰城民航處 | `NG03W11102`, `SH31T10000` |

**Correction — the `seq 999` / `seq 998` reading in an earlier draft was wrong.** The operator clarified the workbook ordering convention:

- **`seq 999` sits *after* the normal stop it belongs to.** It carries that stop's announcement/attention/note/audio control record.
- **`seq 998` sits *before* the normal stop it belongs to.** It carries the section-fare boundary.
- **Audio for these control rows is required and must be generated**, and the control records belong in the HOF exactly as in the reference — `Project76K.hof` keeps `_DingDong*` records (`__Dingdong1_76K1` at line 1273, `_DingDong_KMB_CLGPS_L…` in Cherryland) with audio but no meaningful display name.

Consequences for the classifier:

1. The "spurious stop" claim above is withdrawn. `61A`'s `HO04W1500061AW`, `HO02E10000`, `HO02E10500` at `seq 999`, and `238S`/`267S`'s `ATTEN10010OLD` at `seq 998`, are legitimate control rows — the defect is only that they are currently *dropped* by the texture families and *misclassified* as ordinary display stops, not that they are included.
2. `_classify_sequence_record` (`route_data.py:76-91`) encodes the "998 = section" half correctly, but treats **any** `seq 999` row without an `ATTEN`/`NOTE` prefix — and any `seq 998` row without a `SECT` prefix — as an ordinary stop. That is the real classification defect behind Finding 7.
3. **Bound resolution must not rely on the record at the end of the sorted list.** Because `seq 999`/`998` rows sort *after* the real stops, "last element" is a control row. The correct rule (used by `scratchpad.py:202-203` for `W` rows, and requested for Finding 6) is: traverse the sequence **backwards and take the first row that is not a thank-you/welcome announcement** (`…G` / `…W`), then read that stop as the terminal. `route_data.py:193-201` currently reverses the sorted list and additionally requires `start is None`, which is why it yields nothing (Finding 4).

---

## 3. Additional findings

### A1. Section-fare data has no production source
`RouteFareRecord.section_fares` is only ever `()`. No caller of `parse_section_fares`/`resolve_route_fares` exists outside tests, and `JSON_BUS.json` contains no fare arrays. Section fares must come from `routeFareList.json` (`fares[i]` is the fare from `stops[i]` onward). This blocks Findings 2 and 3 permanently regardless of the `bound` fix.

### A2. Supplemental fare matching cannot work with workbook bounds
`find_route_fare_list_entry` (`fare_data.py:90-103`) requires `entry.bound == bound` and exact English `orig`/`dest`. The feed uses `bound = "O"/"I"` and termini such as `KWUN TONG (YUE MAN SQUARE)`, `SIU SAI WAN (ISLAND RESORT)`, while the workbook uses `堅尼地城` and `KENNEDY TOWN|BUS TERMINUS`. Nothing can match. The feed also contains **two different `606 O` entries** (45 and 49 stops, 44 and 48 fares), so a correct matcher must disambiguate by stop sequence or route type rather than returning `matches[0]`.

### A3. `normalize_output_name` silently drops the `|` into a space, and the marker regex is redundant
`textures/common.py:167-168` applies two substitutions in a row:

```python
normalized = re.sub(r'[@|~]', ' ', text)          # strips @ | ~
normalized = re.sub(r'[^a-zA-Z0-9\s]', ' ', normalized)   # strips everything else
```

Verified on Python 3.14.4: `re.sub(r'[@|~]', ...)` compiles and runs fine (the `|` inside a character class is a literal, not alternation), so an earlier claim that Python 3.14 rejects it was **wrong and is withdrawn**. The line is also functionally dead, because the second substitution already removes `@`, `|` and `~`. The observable defect is Finding 5a: markers are discarded instead of preserved, and `NGAU TAU KOK|STATION` becomes `NGAU TAU KOK STATION`.

### A4. DDU direction labels and prices are wrong for Chinese bounds
`hof_builder.py:918-964`. `dir1_dest` is the terminal `name_en` (`KENNEDY TOWN|BUS TERMINUS`) while `dir2_dest` is `"(unresolved)"`; `Outbound_price` and `Inbound_price` are both the full fare, so a one-way fare is shown for both. With the Y/Z decision keyed on `("Y","O","1")`, the counts land on the wrong axis (Finding 3).

### A5. Single-run generation never pairs directions
`run_generation` (`generation.py:1293`) and `_run_hof_family` call `build_hof_from_route` without `opposite_view`. Bounds in this workbook are always Chinese, so the "single view" branch at `hof_builder.py:400-403` is taken whenever a user generates a single route selection, and `_resolve_fares_for_stop_occurrence` falls back to `dir1_route_seq = 1` for every unknown bound (lines 224-229, 282-287).

### A6. Reviewed values are global, not per route
`_get_reviewed_price` (`hof_builder.py:129-137`) reads only `reviewed_hof_values["full_fare"]`, and `run_generation_multi` hands the same dict to every route. Reviewing one route's fare silently applies it to all routes in the project.

### A7. Manifest fare logic is duplicated in two functions
`_write_manifest` (`generation.py:1783+`) and `_write_manifest_multi` (`generation.py:2070+`) contain near-identical section-fare blocks. Any fix must be applied twice, and they already differ in shape (single route vs `routes[]`). A single shared `describe_route_fares(route_view, fare_dataset)` would prevent drift.

### A8. `GenerationReport.selection` silently returns the first route's selection for multi-route runs
`models.py:152-155`. Harmless today, but it makes "which route failed" ambiguous in callers that read `.selection` from a multi-route report.

### A9. Published outputs can be stale while the manifest claims success-per-item
Because the project export throws after the HOF family items were staged, `_publish_valid_items` never copies the new files, yet `hof/*_all` items marked `complete` still appear. `NF/hof/*` are dated 2026-10-28 while `manifest.json` is from 2026-10-29. Consumers cannot tell from the manifest that the HOF files are from a previous run.

### A10. `8_words_chi` route-level assets collide
`_run_dpip_8word_family` (`generation.py:319-339`) writes the welcome record to `~<route>_<welcome_en>` = `~101_WELCOME ONBOARD`/`~606_WELCOME ONBOARD` — one file per route instead of per trip, and computed with `normalize_output_name`, which strips `~`. Present on disk as `101 WELCOME ONBOARD.png`, `606 WELCOME ONBOARD.png`, `WELCOME ONBOARD.png`.

### A11. 8-word/LED page counts ignore multi-page Chinese text
`_run_led8_family` / `_run_led6_family` pass `chi_text=stop.name_tc` and no marker prefix, so `_parse_marker_encoding` (`textures/led.py:38`) always returns `(1, False)` and only the first page of any `@`-separated Chinese name is rendered. The reference emits `_2`/`_3` pages (`DPIPv2/texGen_8word.py:_build_8w_pages`).

### A12. `stopreporter.name` is `clean_en`-shaped, not `nameentostopreporter`-shaped

**Reported by the operator: "the HOF names aren't normalized clean_en either."** The defect is in **`stopreporter.name` only** — the runtime identity. **`EngDisplay` is already correct** and must not be changed: it is the `hof_display` form that maps `|`/`>` (and `~`/`!`) to `@` and keeps `@` markers, matching the reference display column.

Reference rule for the runtime key (`scratchpad.py:25-28`, used as `chinese_name_dict[key_plain]` / `key_under`):

```python
def nameentostopreporter(nameen: str) -> str:
    outstr = nameen.replace("|", "@").replace(">", "@")
    if outstr.count("@") == 2:
        outstr += "@"
    return outstr
```

Verified against the current builder (`build_hof_from_route`, 101/堅尼地城):

| `name_en` | Reference `name` (`nameentostopreporter`) | Current `name` | Current `EngDisplay` (correct) |
|---|---|---|---|
| `NGAU TAU KOK\|STATION` | `NGAU TAU KOK@STATION` | `NGAU TAU KOK STATION` ✗ | `NGAU TAU KOK@STATION` ✓ |
| `CHI KIANG ST.\|PLAYGROUND` | `CHI KIANG ST.@PLAYGROUND` | `CHI KIANG ST. PLAYGROUND` ✗ | `CHI KIANG ST.@PLAYGROUND` ✓ |
| `SHEK TONG TSUI\|UC COMPLEX` | `SHEK TONG TSUI@UC COMPLEX` | `SHEK TONG TSUI UC COMPLEX` ✗ | `SHEK TONG TSUI@UC COMPLEX` ✓ |
| `LOWER\|NGAU TAU KOK EST>PARK` | `LOWER@NGAU TAU KOK EST@PARK@` (2 `@` → append one) | `LOWER NGAU TAU KOK EST PARK` ✗ | `LOWER@NGAU TAU KOK EST@PARK` ✓ |
| `KWUN TONG GOV'T\|PRIMARY SCHOOL` | `KWUN TONG GOV'T@PRIMARY SCHOOL` | `KWUN TONG GOV'T PRIMARY SCHOOL` ✗ | `KWUN TONG GOV'T@PRIMARY SCHOOL` ✓ |

So only the `@`-count-2 padding (the reference's "→ 3 markers" trick) plus the flattening of the key happen today: `naming.runtime_name` (`naming.py:133-168`) documents the right semantics in its docstring but performs step 3 (`@` → space). The autoskip variant derives from the same value (`f"_{runtime_name}"`), so it is affected identically: `_NGAU TAU KOK@STATION` is the expected key, `_NGAU TAU KOK STATION` is emitted.

**Out of scope, do not change:** `EngDisplay` (already `hof_display`-correct), `display_value`/`hof_display`, the DPIP/LED textual rendering, and the `Line2String`/fare slots.

Impact: `stopreporter.name` is the exact string OMSI resolves per bus stop — it must equal `[infosystem_busstop_list]` entry, which in turn drives `nowhoilun_busstop` lookups for `Sound/`, `mon/`, `6mon/`, `8_words_chi/` and `Paper_Sign/`. While the key is space-flattened, no generated asset can match it. 2 942 of the 6 235 served stops in this workbook contain `|`, so fixing `name` (not `EngDisplay`) is the single widest-reaching naming change, and the asset stem must be derived from it rather than from `clean_en`.

### A13. `DPIP_stop_name` / terminal bound must be the last non-announcement stop

Per operator: the bound/terminal is found by **traversing the sequence to the last stop that is not the thank-you (or welcome) announcement**, not by taking the literal last row.

`export_plan.py:289-304` (`get_route_dpip_name`) and `:257-274` (`get_welcome_stop`) do reverse-scan for `…G`/`…W`, which is the right idea, but `get_dpip_stop_name` (`:180-212`) does not: it takes the welcome record's base stop, which is the *departure* stop (`WELCOME ONBOARD`, or `CHOI WAN ESTATE`/`CHEERFUL GARDEN` when a variant starts elsewhere). That is the 5c/5d collision. The correct definition, matching `GPShoilun.osc:1240-1246` (`GetRouteBusstopIdent(route_index, 1)` after stripping `~`/`!`), is the trip identity string of bus-stop-list entry 1 — i.e. the trip identifier that Finding 4 says is missing, meaning `DPIP_stop_name` cannot be correct until the terminus/identity records exist.


## 4. Suggested order of work

Each step unblocks the next; the HOF cannot be validated before 1-3.

1. **Terminus/trip records** (Finding 4, A13). Replace the `route_data.py:193-201` reverse scan with "last row that is not a `…W`/`…G` announcement" (the convention: `seq 999` follows its stop, `seq 998` precedes it, so neither is a terminal candidate), and build `code`/`display` from that stop. This simultaneously fixes Finding 4, Finding 6, the "WELCOME ONBOARD" directory key (5c/5d), `DPIP_stop_name` (A13), and the missing `~`/`#` stopreporter records.
2. **Pairing + identity** (Finding 1). Pass `opposite_view` from `run_generation`/`_run_hof_family`, make the UUID salt include the direction, and make synthetic UUIDs bound-specific. Add a guard in `save_to_db` callers or a pre-export duplicate check with a clear error.
3. **Fares** (Findings 2, 3, A1, A2, A4, A6, A7). Bound→direction normalization (Chinese bounds), a single shared fare description helper, section fares sourced from `routeFareList.json` keyed by stop sequence, and per-route reviewed values.
4. **Audio resilience** (Finding 8). Catch `AudioValidationError` per field, record `UnresolvedField`, continue the route. Keep generating audio for control/blank rows (`BLANK*`, `ATTEN*`, `NOTE*`) and keep their records in the HOF, as `Project76K.hof` does. Give the shared PHTH record the fixed defaults `ChiSeconds=3, EngSeconds=4` and drop the `comment="PHTH"` fare substitution; do not otherwise touch `Line2String`.
5. **Classification** (Findings 7, 10, A10). Classify by record shape and sequence position (`SECT*` @ 998 = section boundary *preceding* its stop; `ATTEN*`/`NOTE*`/`BLANK*` @ 999 = control *following* its stop; `…W`/`…G` = announcements); keep control rows in the HOF and in audio, exclude them from display-stop textures, and give blank stops `handrail.png` for DPIP and nothing for LED.
6. **Names** (Finding 5, 9, A3, A10, A11, **A12**). Change `stopreporter.name` only to the `nameentostopreporter` `@`-key form (with the 2-`@` → 3-`@` padding) and leave `EngDisplay`/`hof_display` untouched; derive the asset stem from that same key while preserving the `_`/`~`/`!` prefix computed from `name_tc` as in `scratchpad.py:143-157`; use the trip identity as `DPIP_stop_name`; stop double-writing LONG pages. Name and asset stem must come from one function so they cannot drift again.
7. **Regression coverage.** A single end-to-end test over a small fixture workbook that asserts: unique `busstopID`s on reload, non-empty `full_fare` for a route with known fare, `~`/`#` records present, one asset file per HOF identity, and no `$-1.0` in the exported HOF.

---

## 5. Applied change

**File:** `app/kmb_hof/export_plan.py`

`_route_code_from_name` no longer carries a `/`-specific special case, and now strips trailing terminus wording **before** applying the standard rule (operator-confirmed rule: ≥3 words → initials; 2 words → 2 letters of word 1 + 1 letter of word 2; 1 word → first 3 letters).

Removed suffixes (longest first, applied repeatedly): `BUS TERMINUS`, `BUS TERM`, `BUS`, `B T`, `B/T`, `BT`, `TERMINUS`.

| Name | Before | After |
|---|---|---|
| `KWUN TONG\|YUE MAN SQ. B/T` | `KWT` (via the `/` branch) | `KTYMS` |
| `KENNEDY TOWN\|BUS TERMINUS` | `KTBT` | `KET` |
| `FUNG SHING ST.\|BUS TERMINUS` | `FSSBT` | `FSS` |
| `ISLAND RESORT\|BUS TERMINUS` | `IRBT` | `ISR` |
| `FU TIP B/T` | `FUT` (`/` branch) | `FUT` |
| `BUS TERMINUS` | `BUS` | `STOP` |

Tests added in `tests/test_dpip_stop_name.py` (`test_route_code_ignores_terminus_wording`, `test_route_code_falls_back_when_name_is_only_terminus_wording`).

Verification: `669 passed, 8 skipped` (baseline was `662 passed, 8 skipped`).

**Side effect to be aware of:** LONG_* asset filenames change, so files already published under the old codes in `NF/GX7767Electronics/` are now stale.

---

## 6. Status of the reported symptom list

| Manifest symptom | Fully explained by | Fixed in this pass |
|---|---|---|
| `hof project` — `UNIQUE constraint failed` | Finding 1 | no |
| `full_fare: ""` on all routes | Finding 2, A1, A2 | no |
| `dpip_long_route 101/606` — destination empty | Finding 6 ← Finding 4 | no |
| `dpip_5stop BLANK00001` — Chinese text empty | Finding 7 (+ 10) | no |
| `audio HI04N09500` — 404 | external data + Finding 8 | no |
| `hof 606_*_all` — accumulation failed | Finding 8 | no |
| HOF `$-1.0`, `_SANDS` in fare slots | Finding 3 | no |
| Missing trip identifier at stop 1 | Finding 4 | no |
| OMSI cannot find DPIP textures | Findings 5, 9, **A12** | route-code part only |

---

## 7. Second verification pass (2026-10-29, later the same day)

Every §1–§6 claim above was re-verified against the current working tree and the cached workbook; baseline `669 passed, 8 skipped`. Results: all findings **confirmed as written**, with one stale claim corrected (§7.1) and **four new defects found** (§7.2). No code was changed in this pass.

### 7.1 Correction to Finding 1, cause 1

The claim that production "never passes `opposite_view`" is **stale for the multi-route path**: `run_generation_multi` now passes `opposite_view=opposite_view` (`generation.py:1606-1617`). Only the single-route path (`_run_hof_family`, `generation.py:1003`) still omits it (A5 stands for that path).

The UNIQUE-constraint failure itself still reproduces exactly as reported when views are chained without pairing (as `_run_hof_family` does per route): all 10 manifest selections → 797 stopreporter rows, 164 duplicate names, `sqlite3.IntegrityError: UNIQUE constraint failed: stopreporter.busstopID`. Cause 2/3 of Finding 1 and A5 remain valid; the repro in Finding 1 is unaffected.

However, the pairing now in place introduces a new defect — see A15 below.

### 7.2 New findings

### A14. `generate_dpip_8word_item` now requires `eng_text`, but no production call site passes it

The uncommitted change to `textures/dpip_basic.py:91-101` added a **required** `eng_text` parameter to `generate_dpip_8word_item`, while both production call sites in `generation.py` still omit it:

- `generation.py:324-332` (welcome record) — the `eng_text=welcome_en` line is commented out.
- `generation.py:346-352` (per-stop records) — never updated.

Reproduced with the exact call kwargs production uses:

```
TypeError: generate_dpip_8word_item() missing 1 required positional argument: 'eng_text'
```

`_run_dpip_8word_family`'s `except Exception` converts this into `status="failed"` items, so **every `dpip_8word` item fails at runtime while the suite stays green**: `tests/test_generation.py:328` monkeypatches the function, and `tests/test_dpip_basic.py` calls it with `eng_text`. No test exercises the production call signature.

Minor related inconsistency in the same change: the welcome call strips `~` from `chi_text` (`welcome_tc.replace("~","")`, `generation.py:327`) but the per-stop call passes `chi_text=stop.name_tc` unstripped (`generation.py:348`), so `~` markers will reach the texture renderer for stops whose Chinese names carry them.

**Fix direction:** pass `eng_text` at both call sites (welcome: terminal `name_en`; per-stop: `stop.name_en`), add a regression test that calls `_run_dpip_8word_family` against a real `RouteView` without monkeypatching, and decide one `~` policy for `chi_text`.

### A15. Paired-mode infosystem IDs reference busstopIDs that do not exist in `stopreporter`

`build_hof_from_route` salts stopreporter UUIDs with the **combined** occurrence suffix `_seq{dir1_seq or 0}_{dir2_seq or 0}` (`hof_builder.py:658`, 665, 684), but `build_stop_names_for_view` salts the infosystem entries **per direction**: `_seq{seq}_0` for direction 1 and `_seq0_{seq}` for direction 2 (`hof_builder.py:794-797`).

For any stop served in **both directions** of a paired build, the two salts differ, so the `busstopID` written into `busstoplist1_ids`/`busstoplist2_ids` matches no stopreporter row — OMSI resolves those list entries to nothing (no audio, no display identity).

Verified on real data:

- 101/堅尼地城 paired with 101/觀塘裕民坊: 0 shared stops → 0 mismatches (accidentally clean; this is why the shipped run looked consistent).
- 178R 聯和墟 paired with 178R 落馬洲總站 (20 shared stops): **80 of 135 infosystem IDs are not present in `stopreporter`**.
- Workbook-wide scan: **141 opposite-bound pairs of the same route share stops** (e.g. 107, 178R, 19, 205M, 252S, 261X, 87D, 98D), so this affects any paired build of those routes.

Also reproduced synthetically with a two-stop two-direction fixture: *all* infosystem IDs unresolved for paired views.

**Fix direction:** make the two salt schemes identical — e.g. always salt per direction (`_seq{seq}_0` / `_seq0_{seq}`) in stopreporter creation too, or pass the combined suffix into `build_stop_names_for_view`. One function should own the suffix so the two sites cannot drift. Add a consistency test asserting every infosystem `busstopID` exists in `stopreporter` for a paired fixture with shared stops.

### A16 (minor). `name_stopid_to_busstopid` is dead code

`hof_builder.py:774` keys the map on `getattr(stop, '_source_stop_id', None)`, but `_source_stop_id` is never set anywhere in the codebase, so every key is `(name, None)`. The "occurrence matching" the comment describes cannot work, and with the 164 duplicate names observed in this run, the plain `name_to_busstopid` map (line 773) resolves duplicates last-wins — the exact wrong-UUID risk Finding 1 flagged. Either implement the source-stop-id tagging or delete the dead map.

### A17 (minor). `_get_full_fare` drops the bound argument

`hof_builder.py:119` calls `find_route_fare(fare_dataset, route_id)` without `bound`. It currently returns `None` by accident (multi-record prefix disambiguation fails). Any fix implementing Finding 2's bound normalization must thread the bound through `_get_full_fare` as well, or the DDU full fare stays `-1.0` even after the section-fare work lands.

### 7.3 Updated work order

The §4 order of work stands, with two amendments:

- Step 2 (pairing + identity) must now also include **A15**: unify the occurrence-suffix scheme between stopreporter creation and infosystem list building, with the cross-consistency test.
- Add to step 7's regression list: every infosystem `busstopID` resolves to a `stopreporter` row; `_run_dpip_8word_family` runs unmocked against a fixture view (A14).
