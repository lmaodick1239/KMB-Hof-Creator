# HOF Reference Conformance Findings and Specification

## 1. Purpose

This document records the comparison between the HOF/runtime conventions demonstrated by the repository references and the current route-based HOF builder. It distinguishes confirmed requirements from implementation choices that are acceptable for this project's current scope. It is a findings/specification document, not a claim that every detail in the KTKW example must be copied literally.

The principal references examined are:

- `.gitignorefolder/KTKW.hof`, a 7,700-line aggregate Hanover HOF.
- `.gitignorefolder/hof_Double.txt`, an additional multi-route HOF terminus reference.
- `HOF.py`, including its Hanover stopreporter, terminus, infosystem, and map-building behavior.
- `.gitignorefolder/8/GPShoilun.osc` and `.gitignorefolder/6/GPShoilun.osc`, which consume route busstop names and stopreporter records.
- `.gitignorefolder/ddu_pos.osc`, which reads route stop fare fields and interprets section boundaries.
- `app/kmb_hof/hof_builder.py`, `models.py`, `stop_names.py`, and `export_plan.py`.
- The legacy generator at `/mnt/the_dick_disk/users/user/Documents/New folder/GX_hof_creator/`, particularly its `HOF.py`, `HOF_Base.py`, `mapParser.py`, and `mainwindow.py`.

## 2. Executive Summary

The current builder emits a valid route-oriented HOF using the repository's `HOF.py` object model. Several aspects that initially looked different from KTKW are intentional and should not be treated as defects:

- English stop text comes from workbook `name_en`; KTKW's stop identifiers were sourced from an official API and need not be reproduced if workbook English names are suitable runtime identifiers.
- `|` and `>` are normalized to HOF's `@` display separator by `_hof_display()`.
- Section-fare fallback through `-1.0` is an intentional HOF convention; it is not a missing numeric fare to be fabricated.
- Infosystem ERIC codes can be arbitrary for this workflow and are not a conformance blocker.
- The route-code helper `_route_code_from_name()` already exists in `export_plan.py` and derives runtime route codes from `name_en` for DPIP output.

The clearest implementation gaps found are:

1. HOF generation does not apply the HOF object model's autoskip/page flags (`pass_autoskip`, `add_chi_page`) to route stop records, so route stops remain plain names unless markers were already supplied by some other path.
2. The builder's infosystem list does not reproduce the GPShoilun stop expansion pattern: autoskip stop with sound, PHTH, then normal no-autoskip/no-audio stop. It currently emits only normalized regular names, plus synthetic welcome/thank-you entries.
3. The builder's DDU section-time count is a single total boundary count copied to both directions. The DDU reference reads fare values per stop and direction, so outbound and inbound section behavior must be represented independently or intentionally documented as unsupported.
4. The builder obtains infosystem direction labels from `TerminusRecord.destination`; the user clarified that `name_en` should be allowed to supply the direction text. Current code does not derive those labels from terminal `name_en`.
5. Terminus model/builder data can carry BusFull and flip-page values, but no all-exit flag is represented, and the builder always emits `allexit=False`. This is a genuine limitation if all-exit entries such as KTKW's `Private` record are in scope.

The 14-route aggregate size of KTKW is not by itself a defect in `build_hof_from_route()`: the builder's input is one `RouteView`. Aggregate multi-route HOF assembly is a higher-level scope decision.

## 3. HOF Record Model and Reference Shape

### 3.1 KTKW aggregate file

The KTKW file contains a header, 26 terminus entries (25 ordinary and one all-exit), 546 `[addbusstop]` records, 28 infosystem trip blocks, and 28 infosystem busstop lists. It includes 14 route families, typically with two directional trips per family. It is therefore an aggregate project HOF and shared runtime catalog, not a one-route fixture.

The stop catalog contains multiple runtime records for related concepts: plain stop names, prefixed autoskip variants, fare-specific name variants, page-specific announcement names, handrail records, blank records, welcome/thank-you entries, and special runtime controls such as `_DINGDONG`. The route lists refer to these names in a deliberately ordered sequence.

### 3.2 `hof_Double.txt` terminus pattern

The file demonstrates the ordinary terminus layout:

```text
[addterminus]
1810
1V Jordan
KMBVC\BusFull\1V.bmp



KMBVC\1V.bmp
00001V+Jordan
.........................
```

The record carries an ERIC value, a route-and-destination display string, optional bus-full image, four ordered flip-page slots, and RTID text. The number of populated flip slots varies by terminus; records in KTKW similarly demonstrate two- and three-page assets. Empty slots are positional and should remain empty rather than compacting asset positions.

### 3.3 Serialization

`HOF.py` owns the low-level Hanover text templates and serialization. Its ordinary stopreporter template serializes name, English display, audio timing string, outbound/inbound fares, and optional comment. The builder should populate the object model correctly and use the serializer rather than duplicate its output format.

## 4. Confirmed Existing Behaviors to Preserve

### 4.1 English text and runtime names

KTKW uses official-API-derived names, but this project can use workbook `name_en` for runtime HOF stop names and route direction labels where those values are adequate. This is an accepted source difference. `safe_normalize_output_name()` may remain appropriate for runtime asset filenames, but HOF names and display values are separate concerns: normalization used for asset paths must not silently erase HOF control markers or meaningful `@` separators.

### 4.2 Display separator conversion

`_hof_display()` converts both `|` and `>` to `@`. This is the intended transformation from the current source display encoding to HOF scrolling/page segmentation. Do not introduce a second competing separator policy. Preserve existing `@` characters.

### 4.3 Fare fallback

`HOF.py` treats raw `-1.0` section fares as a sentinel and formats a fallback string rather than inventing a price. This behavior is used by the project and is compatible with the DDU's interpretation of fare fields. Missing fare records should remain unresolved/fallback according to this convention, not be changed to zero merely to make output numeric.

### 4.4 ERIC codes

The builder and serializer accept route identifiers and terminus codes, and the legacy implementation derives or assigns ERIC values. For the present application, infosystem ERIC numbers are not operationally significant per user direction. Do not block otherwise-correct HOF generation on exact reproduction of KTKW's values such as `3391`/`3392`.

### 4.5 One-route builder versus aggregate HOF

`build_hof_from_route()` accepts one `RouteView` and can append to a provided HOF object. KTKW is a multi-route aggregate. Treat aggregate assembly as a separate orchestration concern; do not turn a correct one-route builder into a catalog importer solely to match KTKW's 7,700-line size.

## 5. Stop Name Flags: Autoskip and Pages

### 5.1 Runtime naming convention

The serialized HOF/GPShoilun convention uses name prefixes to signal stop behavior. An autoskip stop with two pages is represented by `_!` before the base name. The `_` marks autoskip and `!` marks two-page behavior. Three-page patterns also exist, including `!!` and `_!!`; `~` participates in special route/welcome and alternate page encodings. These are runtime protocol markers, not decoration.

The repository's `stop_names.py` parser uses a different input marker grammar (`#`, `*N`, `&`, `$`, `%`). It should not be confused with the serialized name grammar. If that parser is used as an upstream workbook/input compatibility layer, its parsed state must be translated into the HOF object model's flags or serialized names.

### 5.2 Existing object-model capability

`HOF_Hanover.Busstop_Stopreporter` has:

- `pass_autoskip`, which toggles autoskip state.
- `add_chi_page()`, which increments the page count up to the supported three-page limit.
- Name mutation logic intended to encode these properties in the stop name.

The page/autoskip name mutation path is present in `HOF.py`; the current `build_hof_from_route()` never calls these APIs. It passes a normalized `runtime_name` to `hof.add_stopreporter()` and leaves the defaults in place. Therefore, route stop output does not derive `_!` (or related forms) from any existing stop marker metadata.

### 5.3 Required conformance

- Preserve control markers in HOF record names. Do not feed a marker-bearing runtime name through filename normalization if that strips or alters the marker.
- Apply autoskip and page state through the `HOF.py` public properties/methods where possible, so serialization remains centralized.
- If upstream records carry parsed marker state, map it explicitly: autoskip to `pass_autoskip`; page count to the required number of `add_chi_page()` calls; multiline/word-difference flags to their corresponding supported object state if relevant.
- Confirm that one autoskip two-page record serializes with `_!` and that ordinary, autoskip-only, two-page-only, and three-page forms serialize with the conventions expected by GPShoilun.
- Do not reinterpret `!` as only “two pages” if the runtime convention makes it also control English scrolling; verify the actual prefix handling in GPShoilun before changing it.

## 6. GPShoilun Infosystem Stop Expansion

### 6.1 Reference behavior

The legacy map-based generator in `HOF.py` explicitly expands each normal route stop into this list sequence:

1. Autoskip version with sound: `_<name>`.
2. Handrail announcement: `_PleaseHoldTheHandrail_HKBTS_KMB`.
3. Normal version without autoskip/audio: `<name>`.

It also supplies parallel stop IDs for the three list entries. The PHTH record is a shared stopreporter record with display `PLEASE HOLD THE@HANDRAIL` and its own ID. Route lists contain route welcome/thank-you entries and blank sentinels as appropriate.

The `.osc` references confirm that leading `_` is runtime-significant: GPShoilun tests whether the current/previous stop identifier begins with `_` when controlling autoplay behavior. It also reads the current route stop's additional busstop strings for PHTH and fare behavior. Thus names and list order are part of a runtime protocol, not simply a display list.

### 6.2 Current builder behavior

The builder currently:

- Adds one ordinary stopreporter for each served stop.
- Adds welcome and thank-you records per supplied terminus.
- Builds infosystem direction one from normalized regular names and wraps the list with synthetic route entries.
- Reverses this list for direction two.
- Supplies ID arrays from raw `SequenceRecord.stop_id` values, which do not necessarily correspond index-for-index to the emitted name array after terminus entries are inserted.
- Does not add the autoskip stop variant or PHTH between stops.

This does not match the GPShoilun expansion pattern in the legacy generator. Also, a simple reverse is only correct when the two directions are exact reversals of one route; real route data may have different served stops, order, termini, fare stops, or terminal handling per bound.

### 6.3 Required conformance

- Build each direction's list from that direction's own ordered `RouteView`/sequence data. Do not use reversal as a substitute for directional route data unless equality/reversal is established by the data contract.
- For each eligible regular stop, emit the runtime sequence required by GPShoilun: autoskip-with-sound, PHTH, then normal no-autoskip/no-audio. Any exceptions (e.g. terminal, announcement, transfer, configured no-PHTH) must be represented explicitly and documented.
- Add required stopreporter records for every name referenced by infosystem lists, including autoskip variants and PHTH, with matching runtime names and IDs.
- Keep names and ID arrays parallel: same length and each index identifies the same semantic record.
- Ensure welcome/thank-you and blank records are placed according to the intended runtime contract, rather than deriving their placement by reversal.
- Validate list references against stopreporter names/IDs before export.
- Use `name_en` as the base runtime name where appropriate. Use the existing name-to-route-code helper for synthetic codes where that convention is required, rather than duplicating code generation.

## 7. Direction Names and Route Codes

The current builder obtains `dir1` and `dir2` from the `destination` values in `TerminusRecord`. The user clarified that `name_en` can be used to set direction names. This should be made an explicit source-selection rule. For a route direction, derive the displayed destination from the appropriate terminal stop's `name_en` when that is the desired canonical source; retain a documented fallback to terminus destination when terminal stop metadata is unavailable.

`export_plan.py` already contains `_route_code_from_name()` and uses it in `get_route_dpip_name()` to create a stable code from a terminal name. That helper handles slash forms, multiword names, and short names. Reuse it for route marker generation when the same semantic code is needed. Do not assume an arbitrary ERIC number is a substitute for this route-name code: they serve different roles.

The terminus identification logic in the builder currently infers direction by checking `-Y`/`-Z` or suffix `1`/`2`. If the source model uses other bounds or route types, direction assignment must be resolved from the actual `RouteView` selection or explicit metadata rather than silently defaulting to generic “Outbound”/“Inbound”.

## 8. Terminus Records

### 8.1 Current model and output

`TerminusRecord` includes `code`, `route`, `destination`, `busfull`, `flip_pages`, `welcome_display`, and `thank_you_display`. The builder passes busfull and flip pages to `HOF.py`. `HOF.py` serializes up to four ordered flip fields and normalizes `/` to `\\` in the exposed flip property.

The builder always uses `allexit=False`. The model has no `allexit` field. Empty flip pages are reported unresolved, which is useful but does not populate required assets.

### 8.2 Reference requirements

Both `hof_Double.txt` and KTKW show:

- Route-and-destination text (e.g. `1V Jordan`, `33 Yau Tong`).
- Optional `KMBVC\\BusFull\\...` assets.
- Positional flip-page entries (up to four), including one-, two-, and three-page configurations.
- RTID text such as `00001V+Jordan`.
- An all-exit record in KTKW, serialized with `[addterminus_allexit]`.

### 8.3 Required conformance

- Preserve exact flip-page order and empty slots.
- Normalize flip path separators through the existing serializer; do not independently reorder or collapse them.
- Decide whether all-exit records are in scope. If yes, add explicit all-exit metadata to the input model and pass it to `add_terminus`; if no, document this as an intentionally unsupported aggregate-catalog feature.
- Ensure terminus `eric`, destination, RTID, and code are not conflated. They are separately serialized values even where a simple route uses related strings.
- BusFull and flip-page asset discovery is not implemented by the builder; treat missing values as unresolved input, not as evidence that the serializer is incorrect.

## 9. Fares and DDU

### 9.1 Stop section fares

The builder looks up exact route fare records and uses `-1.0` when a value is unavailable. `HOF.py` intentionally turns this sentinel into fallback output (comment/name/special no-PHTH behavior) instead of an invented numeric fare. Supplemental directional route fare data may override one side according to route bound. Preserve this behavior.

`ddu_pos.osc` obtains the selected stop's fare text from route busstop strings (indexes 2 and 3), checks whether a fare starts with `$`, and uses that to decide whether the current stop ends a fare section. It chooses outbound or return fare based on the DDU direction. This supports the interpretation that per-stop fare values and their placement drive section progression.

### 9.2 Section-count discrepancy

The builder sets both DDU section counts to `len(route_view.section_boundaries)`. This is a total count and does not distinguish direction. The DDU logic maintains separate `ddu_totalsectionout` and `ddu_totalsectionret`, derived from route direction metadata. A shared count is incorrect whenever directional section counts differ.

The builder also assigns generic direction labels (`<route> → Outbound`, `<route> ← Inbound`) and route-wide full fare to both DDU prices. User clarification indicates `name_en` can provide direction names; KTKW demonstrates concrete destination labels and prices. Determine the intended canonical source for DDU direction text and price. The displayed full fare may be valid as route fare data, but it does not by itself prove directional section counts or section-price behavior are correct.

### 9.3 Required conformance

- Preserve the `-1.0` fallback behavior for unknown section fares.
- For a selected directional route, ensure each stop's outbound/inbound fare fields line up with the DDU's stop-string field indexes and the selected direction.
- Compute outbound and inbound section counts independently from the actual directional fare-boundary data. If only a one-direction `RouteView` is available, do not claim that its count describes both directions; use the available bound and leave the other unresolved or obtain its paired route data.
- Use actual route direction destination names for DDU labels when available, with `name_en` as the agreed source where appropriate.
- Tests should assert output semantics and DDU progression inputs, not merely that both counts equal the number of section markers.

## 10. Audio Timing

The builder can calculate stop audio durations from configured audio files via `_load_audio_segment()`, defaults to zero without an audio root, and reports missing configured files unresolved. Reference HOF files include curated timing values and `NS` fields; the GPShoilun script uses timing fields and sound-presence state in stop reporting.

No direct evidence from the examined comparison establishes that every KTKW timing must be copied into this route-based builder. Keep audio duration derivation as an accepted generation strategy unless the project requires exact curated timings. Verify that the resulting serializer fields follow the runtime format and that missing audio is distinguishable from a deliberately silent stop where that distinction affects PHTH/autoplay behavior.

## 11. HOF IDs and Runtime Names

The builder generates deterministic UUIDs for stopreporter `busstopID` values. These IDs are useful for database-backed infosystem relationships but are not serialized in the plain text HOF format. GPShoilun consumes stop names/route list records, and the legacy generator maps names to stop IDs in parallel arrays.

Requirements:

- Keep UUID generation if used by persistence/database/UI workflows.
- Do not treat generated UUIDs as a replacement for the textual names or HOF control markers consumed by GPShoilun.
- Ensure every infosystem ID index matches its emitted list name, especially after adding synthetic autoskip/PHTH entries.
- Do not normalize one HOF record's identity differently from the corresponding infosystem name.

## 12. Scope and Aggregation

KTKW aggregates many routes and a shared stop dictionary. The builder's public function accepts one `RouteView`, an optional existing HOF object for accumulation, and the current route's supporting data. This architecture can support accumulation by repeated calls, but current per-call behavior creates a DDU and infosystem each time and adds per-route stops/announcements.

If project generation is expected to produce a multi-route HOF, orchestration must ensure:

- Shared stop records are deduplicated by runtime identity while retaining required variants (normal/autoskip/fare/page records are distinct identities).
- Each route contributes one correct DDU and infosystem pair/list.
- Terminus entries are accumulated without accidental duplicates.
- Route-specific list order is preserved.
- A later route does not overwrite or make ambiguous an existing stop record with different timing/fare/display metadata.

This is an aggregate-generation requirement, not a reason to change the single-route builder's core input contract without confirming the generation layer's intended behavior.

## 13. Legacy Generator Comparison

The legacy `GX_hof_creator/HOF.py` map-building code is the strongest implementation precedent for the route-list behavior. It:

- Reads stops and trips from OMSI map data.
- Groups repeated short routes and assigns direction letters/ERIC values.
- Creates normal and underscore-prefixed stopreporter records for each map station.
- Adds the shared PHTH stopreporter record.
- Expands each route stop to autoskip, PHTH, normal records and constructs parallel IDs.
- Adds welcome/thank-you and blank list entries.
- Writes paired infosystem direction structures.

The current repository has equivalent low-level HOF object methods and a route-code normalizer, but its route builder does not reproduce the legacy expansion/parallel-ID algorithm. Do not copy legacy ERIC assignment mechanically, since exact ERIC values have been declared nonessential. Reuse the behavioral pattern for stop variants and list IDs.

## 14. Conformance Test Specification

Add or adapt focused tests to establish these observable contracts:

1. **Display normalization:** `|` and `>` become `@`; existing `@` remains unchanged.
2. **Stop flags:** autoskip plus two pages serializes to `_!<base-name>`; normal and other supported page/autoskip combinations serialize to the GPShoilun-compatible names.
3. **Infosystem expansion:** for a simple route, list entries follow autoskip-with-sound, PHTH, normal stop order, with required start/end records.
4. **Parallel identities:** each infosystem name has the corresponding same-index stopreporter ID; names and ID arrays have identical lengths.
5. **Directional route lists:** outbound and inbound lists are built from their own route order. A fixture with non-reversed/different directions must not be generated by blindly reversing one side.
6. **PHTH/no-PHTH behavior:** PHTH is included only where the runtime policy requires it; the appropriate HOF fare/comment value produces the expected `No_PHTH` state where applicable.
7. **Direction names:** terminal `name_en` is selected for direction labels when available; fallback behavior is explicit and tested.
8. **Terminus fields:** busfull and flip assets serialize in their exact slots and retain empty positions; all-exit behavior is tested if brought into scope.
9. **Fares:** unknown fares remain sentinel/fallback values; section amounts appear on the correct stops and correct direction fields.
10. **DDU counts:** outbound and return counts can differ and are not both populated from one total boundary count without evidence.
11. **Aggregate behavior:** repeated route builds preserve prior route records and produce no accidental duplicate infosystem/terminus entries, if multi-route output is an intended supported workflow.
12. **Reference parser/flags integration:** if source markers are accepted, marker parsing is translated into HOF record state rather than silently discarded.

## 15. Findings Classification

| Aspect | Assessment | Notes |
|---|---|---|
| Header and string counts | Conformant via `HOF.py` | Serializer owns this format. |
| English stop source | Accepted difference | Workbook `name_en` is adequate by project decision. |
| `|`/`>` to `@` | Conformant | `_hof_display()` already implements it. |
| Section-fare sentinel | Accepted/intended | Preserve `-1.0` fallback; do not fabricate zero. |
| Exact ERIC codes | Accepted difference | Not a blocker per user direction. |
| Terminus busfull/flip fields | Partially supported | Passed through when populated; data derivation absent. |
| All-exit terminus | Unsupported by current builder/model | Builder always sets false. Scope decision needed. |
| Autoskip/page flags | Gap in builder integration | `HOF.py` supports flags; builder does not apply them. |
| PHTH/autoskip/normal expansion | Gap in infosystem generation | Legacy map generator implements the target pattern. |
| Route code from `name_en` | Existing helper available | `export_plan._route_code_from_name()` is not used by HOF builder. |
| Direction labels from terminal `name_en` | Gap/choice mismatch | Current builder uses terminus destination values. |
| DDU directional section counts | Gap | Total count copied to both directions. |
| Audio timing derivation | Accepted strategy, exactness unverified | Reference has curated values; builder calculates from assets. |
| UUIDs | Complementary persistence detail | Plain HOF text/runtime names remain authoritative for GPShoilun. |
| Multi-route aggregate | Scope distinction | KTKW aggregate differs from single-RouteView builder. |

## 16. Out of Scope and Non-Goals

- Reproducing every KTKW record, name, route, fare, timing, texture path, or historic exception in a generic route builder.
- Replacing workbook `name_en` with official API stop names.
- Requiring exact KTKW ERIC identifiers.
- Replacing the project's fare sentinel behavior with invented numeric values.
- Treating a generated UUID as a textual HOF stop name.
- Assuming all routes have symmetric reversed direction lists.

## 17. Source Pointers

- Builder: `app/kmb_hof/hof_builder.py`
- Models: `app/kmb_hof/models.py`
- HOF object model/serializer and legacy map builder: `HOF.py`
- Input stop marker parser: `app/kmb_hof/stop_names.py`
- Route name-code helper: `app/kmb_hof/export_plan.py`
- Aggregate KTKW reference: `.gitignorefolder/KTKW.hof`
- Terminus reference: `.gitignorefolder/hof_Double.txt`
- GPShoilun behavior: `.gitignorefolder/8/GPShoilun.osc`, `.gitignorefolder/6/GPShoilun.osc`
- DDU fare-section behavior: `.gitignorefolder/ddu_pos.osc`
- Legacy implementation: `/mnt/the_dick_disk/users/user/Documents/New folder/GX_hof_creator/HOF.py`

## 18. Deep-Dive Audit Addendum

The following findings were verified by tracing the current builder, the HOF object model, and both GPShoilun scripts after applying the project clarifications above. They supersede weaker or speculative interpretations from earlier comparison notes.

### 18.1 Corrected GPShoilun naming and list convention

The earlier wording "autoskip-with-sound, PHTH, normal no-autoskip/no-audio" was too imprecise. The reference and legacy generator establish this serialized naming convention:

1. autoskip stop with a **leading** underscore: `_<name>`,
2. shared PHTH record: `_PleaseHoldTheHandrail_HKBTS_KMB`,
3. ordinary stop identity: `<name>`.

The underscore is a prefix, not a suffix. GPShoilun tests the first character of the current route stop identity at `.gitignorefolder/8/GPShoilun.osc:1348-1354` and `1429-1432` (and `.gitignorefolder/6/GPShoilun.osc:1334-1340`, `1415-1417`) to control autoplay. The ordinary `<name>` entry is a separate runtime identity; its lack of `_` does not by itself prove that its audio timing is zero or that it is universally silent.

The KTKW list at `.gitignorefolder/KTKW.hof:4688-4748` demonstrates the pattern and its exceptions. Most stops use `_name`, PHTH, `name`; some insert extra `_DINGDONG` or fare-saver records; and route starts/ends use synthetic identities. The legacy generator constructs the base triple at `/mnt/the_dick_disk/users/user/Documents/New folder/GX_hof_creator/HOF.py:1623-1637`.

The builder currently emits neither the autoskip variant nor the shared PHTH stopreporter. This is the actual runtime gap. The implementation must add the referenced stopreporter variants and preserve the exact list/ID order, while retaining configured timing and fare semantics rather than assuming the ordinary record is silent.

### 18.2 Confirmed: infosystem IDs are not parallel with emitted names

The builder inserts synthetic welcome/thank-you names at `hof_builder.py:517-519`, but constructs `busstoplist1_ids` and `busstoplist2_ids` from raw sequence stop IDs at `hof_builder.py:542-543`. Those arrays therefore omit synthetic entries even before the required three-record expansion is added. `HOF.py` treats the arrays as index-parallel records (`fill_busttoplist_with_id()` at `HOF.py:851-892`); raw `SequenceRecord.stop_id` values are not the generated stopreporter UUIDs.

The conformance requirement is: every emitted infosystem name has one same-index ID, and each ID identifies the corresponding stopreporter record. This must be tested as a length and identity invariant, including welcome, thank-you, autoskip, PHTH, and normal entries.

The legacy IDs make this identity distinction explicit: autoskip uses `<stop_id>_SKIP`, PHTH uses `PHTH_KMB`, ordinary uses the base stop ID, while synthetic welcome/thank-you/blank entries use empty IDs (`HOF.py:1647-1668`).

### 18.3 Corrected prefix and suffix semantics for special identities

GPShoilun uses more than one naming signal. These signals must not be collapsed into a single “page count” abstraction:

| Form | Position | Runtime meaning/evidence |
|---|---|---|
| `_` | Leading | Autoskip/autoplay. Tested at `.gitignorefolder/8/GPShoilun.osc:1348-1354`, `1429-1432`, and `.gitignorefolder/6/GPShoilun.osc:1334-1340`, `1415-1417`. |
| `!` | Trailing | English scroll flag. Tested with `$SetLengthR` at `.gitignorefolder/8/GPShoilun.osc:1502-1505` and `.gitignorefolder/6/GPShoilun.osc:1502-1504`. |
| `!!` | Leading | Two-page Chinese/display scrolling form, checked at `.gitignorefolder/8/GPShoilun.osc:1471-1474` and `.gitignorefolder/6/GPShoilun.osc:1457-1460`. |
| `_!!` | Leading | Autoskip plus the `!!` two-page form, checked at `.gitignorefolder/8/GPShoilun.osc:1475-1477` and `.gitignorefolder/6/GPShoilun.osc:1461-1463`. |
| `!` | Leading | One-page Chinese/display scroll form, checked at `.gitignorefolder/8/GPShoilun.osc:1487-1490` and `.gitignorefolder/6/GPShoilun.osc:1475-1478`. |
| `_!` | Leading | Autoskip plus the leading-`!` scroll form, checked at `.gitignorefolder/8/GPShoilun.osc:1491-1494` and `.gitignorefolder/6/GPShoilun.osc:1479-1481`. |
| `!~` | Leading | Alternate one-page/6-word display form, checked at `.gitignorefolder/8/GPShoilun.osc:1479-1482` and `.gitignorefolder/6/GPShoilun.osc:1465-1468`. |
| `_!~` | Leading | Autoskip plus the `!~` alternate form, checked at `.gitignorefolder/8/GPShoilun.osc:1483-1486` and `.gitignorefolder/6/GPShoilun.osc:1470-1473`. |
| `~` | Leading | Alternate one-page display form in the version-6 branch, checked at `.gitignorefolder/6/GPShoilun.osc:1484-1486`. |
| `_~` | Leading | Autoskip plus the version-6 `~` form, checked at `.gitignorefolder/6/GPShoilun.osc:1488-1490`. |

The exact combined interpretation depends on which script branch consumes the name. In particular, `_!` is a leading two-character runtime form; it must not be described as a suffix. The HOF object model's page/autoskip API should be validated against these script checks rather than inferred solely from the commented setter code.

`~` and `#` are separate route-level identities, not page/autoskip markers. The KTKW reference uses welcome names such as `~33_YT` at `KTKW.hof:4691` and thank-you names such as `#33_YT` at `KTKW.hof:4748`; the legacy generator emits them unprefixed at `HOF.py:1648-1668`. They must not be rewritten as `_~` or `_##` merely to force autoplay.

### 18.4 Confirmed: direction metadata still uses the wrong canonical source

`route_data.py:205-210` creates `TerminusRecord.destination` from `selection.bound`, while `hof_builder.py:525-532` selects that field for infosystem direction labels. This bypasses the terminal stop's workbook `name_en`, despite `route_data.py:209-210` already using terminal names for welcome/thank-you displays.

Direction labels should be derived from the appropriate terminal stop `name_en` (or an already-derived terminal-name field) with an explicit fallback to `TerminusRecord.destination` when terminal metadata is unavailable. The DDU labels at `hof_builder.py:487-488` currently remain generic route-arrow strings and need the same canonical source decision.

### 18.5 Confirmed: HOF runtime identity is coupled to filename normalization

At `hof_builder.py:378-381` and `hof_builder.py:513-515`, the builder uses `safe_normalize_output_name()` for stopreporter names and infosystem names. `textures/common.py:163-166` intentionally removes `@`, `|`, `~`, and other non-alphanumeric characters for filesystem-safe names. That helper is appropriate for asset paths but is not a lossless HOF runtime-name function.

The builder must keep two values separate: a lossless runtime HOF identity/display source and a normalized asset filename. In particular, future autoskip/page/control markers must not be passed through filename normalization. The current workbook `name_en` source remains accepted; the discrepancy is the inappropriate reuse of the asset helper for HOF identity.

### 18.6 Confirmed: one-bound DDU count cannot describe both directions

`hof_builder.py:481-492` computes one `len(route_view.section_boundaries)` and writes it to both DDU direction fields. `ddu_pos.osc:517-559` independently derives outbound and return totals from route metadata, and navigation uses separate `ddu_totalsectionout` and `ddu_totalsectionret` values at `ddu_pos.osc:76-96`.

The builder may retain the current integer DDU fields as serializer data, but it must not claim that one selected-bound count represents both directions. Paired directional data is required for independent counts; otherwise the unavailable side must remain explicitly unresolved/documented.

### 18.7 Confirmed: supplemental fare merge discards the opposite side

When `route_fare_list` matches, `hof_builder.py:369-375` overwrites the selected direction and unconditionally resets the opposite fare to `-1.0`. This can discard an exact fare already derived from `FareDataset` for the other direction. Directional supplemental data should override only the side it owns, preserving the other side unless the input contract explicitly says the supplemental source is authoritative for both.

### 18.8 Scope clarification: aggregation and UUIDs

The builder accepts an existing HOF for accumulation, but aggregate KTKW-style output is not yet a complete identity/deduplication contract. Sequence-salted UUIDs at `hof_builder.py:383-389` intentionally distinguish repeated occurrences within a route, but they do not provide shared physical-stop deduplication across routes. This is an aggregate orchestration concern and should not be changed to stop-ID-only identity without deciding whether repeated occurrences are distinct runtime records.

### 18.9 Rejected findings from the audit

- The HOF DDU record's `sectiontimes_Y/Z` fields must not be declared ignored solely because `ddu_pos.osc` reads route busstop strings for runtime section metadata. Those are separate runtime data paths; the repository needs an end-to-end fixture before changing the serializer contract.
- ERIC values are intentionally non-blocking per project direction.
- RTID auto-formatting through `HOF.py` is consistent with the reference's padded `ERIC+destination` shape; passing a terminus code as `RTID` does not override the serializer's property behavior and is not independently a defect.
- The HOF stopreporter parent is assigned by `HOF_Hanover.add_stopreporter()` (`HOF.py:732-733`), so the builder does not have a parent-propagation bug.
- `stop_names.py` is an input compatibility parser and is currently unused by production HOF generation. Its marker grammar must not be conflated with serialized `_!` runtime names.

### 18.10 HOF.py marker implementation status

The project clarification that HOF.py owns `_!` semantics is correct at the object-model/API level: `pass_autoskip` and `add_chi_page()` are the intended public controls. However, the current working-tree `Busstop_Stopreporter.name` setter has the actual prefix mutation lines commented out at `HOF.py:393-400`. Therefore, a conformance test must verify the serialized result in this checkout before relying on those APIs. If the commented state is intentional, the builder must encode the runtime markers explicitly or the serializer must restore its mutation implementation; otherwise autoskip/page flags remain inert.

### 18.11 Serializer/parser round-trip defects

These are separate from route-builder conformance, but affect any workflow that exports the legacy HOF format and reloads it through `HOF.py`:

- The v1 stopreporter parser reads the file's outbound fare line (`HOF.py:216`) into `inbound_price` and the inbound fare line into `outbound_price`, then passes them in that reversed order at `HOF.py:1326-1352`. Distinct outbound/inbound fixture values are required to expose the corruption.
- The v1 DDU parser has the same outbound/inbound reversal: the v1 template writes outbound then inbound at `HOF.py:224-225`, while the parser reads and passes `inbound_price` before `outbound_price` at `HOF.py:1366-1385`.
- The v2 DDU parser extracts multi-digit section counts correctly with `_safe_ddu_section()`, but removes only one trailing character from each direction string at `HOF.py:1240-1247`. A direction such as `Outbound Direction10` is stored as `Outbound Direction1`; the count property remains 10, but the direction label is corrupted on round-trip. The existing test at `tests/test_hof_v2_parser_fixes.py:126-179` checks the count but not the retained direction text.
- The v2 parser classifies records using stop-name length and time-field heuristics at `HOF.py:1162-1164`. A short stopreporter name with numeric-looking timing can be misclassified as DDU; a focused fixture should cover short runtime names if those are valid inputs.
- The v1 stopreporter loader (`HOF.py:1304`) treats a record with a name shorter than 5 characters and a non-numeric time token (for example a stop named `Beta`) as a DDU and drops it from `stopreporter`. This is known, out-of-scope parser behavior; end-to-end tests use names of 5 or more characters.

The v2 stopreporter price field order itself matches its template (`HOF.py:273`, `HOF.py:1190-1216`), and the conditional omission of the third `Line2String` timing token for `ManSeconds == 0` is parsed as zero rather than causing observed data loss. These should not be reported as confirmed defects without a failing fixture.

## 19. Implementation Status

Findings 18.1 to 18.7 are implemented: autoskip/PHTH/ordinary expansion with parallel IDs, terminal-`name_en` direction labels, lossless runtime names (asset stems derived from them, not the reverse), direction-local DDU counts, and supplemental fares that override only the direction they own. Unknown fares stay `-1.0`, including the DDU price of a missing direction, and an opposite direction is never synthesized by reversal. Reviewed `full_fare` values are scoped per route as `full_fare@<route>_<type>_<bounds>`. The HOF.py serializer/parser defects in 18.10 and 18.11 remain out of scope. End-to-end coverage is in `tests/test_task6_integration.py` and `tests/test_hof_export.py`.
