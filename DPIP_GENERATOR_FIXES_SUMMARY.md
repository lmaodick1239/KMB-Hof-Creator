# DPIP Generator Fixes Summary

## Runtime Rules

The workbook uses synthetic announcement records in `Sequences`:

- `seq=0`, stop ID ending in `W`: welcome announcement.
- Final stop ID ending in `G`: thank-you announcement.
- Strip the announcement suffix and use the first 10 characters to look up the base stop in `Stops`.

Welcome and thank-you records are not ordinary route stops. They are ignored by the 3-stop, 5-stop, LONG route, LONG color, LONG dot, and LONG stop-list generators. The 8-word LCD/LED family may render the welcome and thank-you text.

## Naming

`3_stop_mon` and `LONG_5_stop` use the first actual stop's normalized English name as their directory key. Their pages are numbered `01.png`, `02.png`, and so on for valid stops only.

Route-level LONG assets need a route-specific filename. The name is derived from the terminal `...G` base stop's English name and the selected route:

- Three or more words: use the initial of every word.
- Two words: use letters 1 and 2 of the first word, then letter 1 of the second word.
- One word: use its first three letters.
- Prefix with `~<route>_`.

Example:

```text
FU07T10000 -> 富蝶總站 / FU TIP B/T
307P       -> ~307P_FUT
```

This prevents different routes or route variants from overwriting each other's assets. `LONG_route` therefore produces `LONG_route/~307P_FUT.png`, not `LONG_route/Central Ferry Pier.png`.

## Workbook Lookup

`get_welcome_stop()` resolves the `seq=0` `...W` ID and returns the base stop's `name_tc` and `name_en`. `get_route_dpip_name()` resolves the final `...G` ID and returns the route-specific filename stem.

The first ordinary stop helper remains available for 3-stop and 5-stop directory paths. It prefers the welcome record's base stop when present, then falls back to the first ordinary sequence stop.

## Generation Behavior

- 8-word generation includes route welcome/thank-you announcement display data where available.
- 3-stop and 5-stop generation excludes `seq=0` and terminal `...G` records.
- LONG route/color/dot/stop-list generation excludes `seq=0` and terminal `...G` records.
- LONG route/color/dot/stop-list output uses the route-specific stem, with `_2` and `_3` suffixes for additional pages.
- Section and annotation records remain excluded.

## Correct File Structure

```text
3_stop_mon/
  └── <first-stop-name>/
      ├── 01.png
      ├── 02.png
      └── 03.png

LONG_5_stop/
  └── <first-stop-name>/
      ├── 01.png
      ├── 02.png
      └── 03.png

LONG_route/
  └── ~307P_FUT.png

LONG_base_color/
  ├── ~307P_FUT.png
  ├── ~307P_FUT_2.png
  └── ~307P_FUT_3.png

LONG_stop_list/
  ├── ~307P_FUT.png
  ├── ~307P_FUT_2.png
  └── ~307P_FUT_3.png

LONG_dot/
  ├── ~307P_FUT.png
  ├── ~307P_FUT_2.png
  └── ~307P_FUT_3.png
```

The page thresholds are based on valid route stops, not announcement records.
