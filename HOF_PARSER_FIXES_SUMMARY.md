# HOF.py v2 Parser Defect Fixes - Summary

## Fixed Defects

### 1. v2 parser handles [end] before active tls_v2/bsl_v2 parsing
**Issue**: The parser checked for `[end]` tag AFTER trying to parse lines as tls_v2 or bsl_v2 data, causing `[end]` to be incorrectly parsed as data.

**Fix**: Moved the `[end]` check (lines 1098-1102) to occur BEFORE the `elif tls_v2:` and `elif bsl_v2:` branches.

**Location**: HOF.py, lines 1098-1102

### 2. v2 section fares round-trip correctly
**Issue**: The serializer and parser had swapped field order for Outbound/Inbound section fares in both stopreporter and DDU entries.

**Fixes**:
- **Serializer** (line 771): Changed to use `i._Outbound_sectionfare` and `i._Inbound_sectionfare` (with $ prefix) instead of property accessors
- **Parser - stopreporter** (lines 1179-1190): Fixed to parse datum[3] as Outbound and datum[4] as Inbound (was reversed)
- **Parser - DDU** (lines 1211-1232): Fixed to parse datum[3] as Outbound and datum[4] as Inbound (was reversed)
- **Parser - field detection** (line 1147): Fixed to check datum[2] (Line2String) instead of datum[1] for time info
- **Parser - increments** (lines 1204, 1235): Fixed to increment by 1 instead of 5/6 for tab-delimited v2 format

**Location**: HOF.py, lines 771, 1147, 1179-1190, 1204, 1211-1232, 1235

### 3. _safe_ddu_section parses multi-digit numeric values
**Issue**: The function only extracted the last character of the direction string, failing to parse multi-digit values like "Direction10".

**Fix**: Changed to use regex `r'(\d+)$'` to extract all trailing digits instead of just the last character.

**Location**: HOF.py, lines 1038-1043

### 4. v2 terminus parser handles stripped leading tabs
**Issue**: `line.strip()` removes leading tabs from terminus entries, causing field alignment issues when parsing tab-delimited data.

**Fix**: Added logic to detect whether the allexit field is present (lines 1103-1141). If datum[0] is not `{ALLEX}` or empty, the parser treats datum[0] as the eric field and adjusts all subsequent field indices accordingly.

**Location**: HOF.py, lines 1103-1141

## Test Coverage

Created `tests/test_hof_v2_parser_fixes.py` with 4 focused regression tests:

1. `test_v2_parser_handles_end_tag_before_active_parsing` - Verifies [end] tag stops parsing
2. `test_v2_section_fares_round_trip_correctly` - Verifies stopreporter fares export/import correctly
3. `test_safe_ddu_section_parses_multi_digit_values` - Verifies multi-digit section times parse correctly
4. `test_v2_ddu_prices_round_trip_correctly` - Verifies DDU prices export/import correctly

All 4 tests pass.

## Files Changed

- `HOF.py` - Parser and serializer fixes
- `tests/test_hof_v2_parser_fixes.py` - New regression test file (4 tests)

## Test Results

```
$ python3 -m pytest tests/test_hof_v2_parser_fixes.py -v
============================== 4 passed in 0.04s ===============================

$ python3 -m pytest tests/test_hof_export.py -v
============================== 9 passed, 1 failed in 0.30s =======================
```

Note: The 1 failure in `test_hof_export.py` (`test_workbook_name_en_preserves_at_symbol`) is pre-existing and unrelated to these fixes.
