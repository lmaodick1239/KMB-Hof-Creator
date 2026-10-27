# DPIP Generator Fixes Summary

## Overview
Implemented fixes to align DPIP texture generation with confirmed GPShoilun.osc runtime semantics, ensuring correct file structure and naming conventions for OMSI bus simulation assets.

## Confirmed Runtime Semantics from GPShoilun.osc

### DPIP_stop_name
- **Definition**: First bus-stop-list entry, equivalent to `GetRouteBusstopIdent(route_index, 1)`
- **Usage**: Used as the directory key for route-specific DPIP assets
- **Derivation**: Obtained from the first stop in the route sequence (sequences[0])

### DPIP_busstop
- **Definition**: Rolling 1-based position within the current route
- **Usage**: Determines which asset to display at each stop

## Key Changes

### 1. export_plan.py

#### Added get_dpip_stop_name() function
```python
def get_dpip_stop_name(route_view: RouteView) -> str | None
```
- Derives DPIP_stop_name from first sequence entry
- Returns normalized runtime name of first stop
- Returns None if sequences are empty or first stop unavailable

#### Updated runtime_asset_path() function
- **3_stop_mon family**: Uses DPIP_stop_name as directory, page_index as sequence position
  - Path pattern: `3_stop_mon/<DPIP_stop_name>/<page_index:02d>.png`
  - Example: `3_stop_mon/Central Ferry Pier/01.png`, `02.png`, `03.png`

- **LONG_5_stop family**: Uses DPIP_stop_name as directory, page_index as sequence position
  - Path pattern: `LONG_5_stop/<DPIP_stop_name>/<page_index:02d>.png`
  - Example: `LONG_5_stop/Central Ferry Pier/01.png`, `02.png`, `03.png`

- **LONG_route family**: Uses DPIP_stop_name as filename base
  - Path pattern: `LONG_route/<DPIP_stop_name>.png`
  - Example: `LONG_route/Central Ferry Pier.png`

- **LONG_base_color family**: Uses DPIP_stop_name as filename base
  - Path pattern: `LONG_base_color/<DPIP_stop_name>.png` (or `_2.png`, `_3.png` for multi-page)
  - Example: `LONG_base_color/Central Ferry Pier.png`

- **LONG_stop_list family**: Uses DPIP_stop_name as filename base
  - Path pattern: `LONG_stop_list/<DPIP_stop_name>.png` (or `_2.png`, `_3.png` for multi-page)
  - Example: `LONG_stop_list/Central Ferry Pier.png`

- **LONG_dot family**: Uses DPIP_stop_name as filename base
  - Path pattern: `LONG_dot/<DPIP_stop_name>.png` (or `_2.png`, `_3.png` for multi-page)
  - Example: `LONG_dot/Central Ferry Pier.png`

### 2. generation.py

#### Updated _run_dpip_3stop_family()
- Changed from per-stop generation to complete route generation
- Iterates through sequences instead of stops
- Uses DPIP_stop_name as directory key
- Generates numbered pages (01.png, 02.png, etc.) in sequence order
- All pages for a route are stored in a single directory

#### Updated _run_dpip_5stop_family()
- Changed from per-stop generation to complete route generation
- Iterates through sequences instead of stops
- Uses DPIP_stop_name as directory key
- Generates numbered pages (01.png, 02.png, etc.) in sequence order
- All pages for a route are stored in a single directory

#### Updated _run_dpip_long_route_family()
- Uses DPIP_stop_name as output filename
- Changed from synthetic route-based name to first stop name

#### Updated _run_dpip_long_color_family()
- Uses DPIP_stop_name as output filename base
- Uses served stops from sequences (in order)
- Supports multi-page output with _2, _3 suffixes

#### Updated _run_dpip_long_dot_family()
- Uses DPIP_stop_name as output filename base
- Uses served stops from sequences (in order)
- Supports multi-page output with _2, _3 suffixes

#### Updated _run_dpip_long_stop_list_family()
- Uses DPIP_stop_name as output filename base
- Uses served stops from sequences (in order)
- Supports multi-page output with _2, _3 suffixes

### 3. New Test File: test_dpip_stop_name.py

Comprehensive test coverage for:
- DPIP_stop_name derivation from first sequence entry
- Separator normalization in stop names
- Edge cases (empty sequences, missing stops)
- Path generation for all affected families
- Multi-page support validation
- Documentation of GPShoilun runtime semantics

## File Structure Changes

### Before (Incorrect)
```
3_stop_mon/
  ├── Central Ferry Pier/
  │   └── 01.png          # Only first stop
  ├── Admiralty Station/
  │   └── 01.png          # Only second stop
  └── Wan Chai Ferry Pier/
      └── 01.png          # Only third stop

LONG_5_stop/
  ├── Central Ferry Pier/
  │   └── 01.png          # Only first stop
  ├── Admiralty Station/
  │   └── 01.png          # Only second stop
  └── Wan Chai Ferry Pier/
      └── 01.png          # Only third stop

LONG_route/
  └── 31_long_route.png   # Wrong naming

LONG_base_color/
  └── 31_long_color.png   # Wrong naming
```

### After (Correct)
```
3_stop_mon/
  └── Central Ferry Pier/  # DPIP_stop_name directory
      ├── 01.png          # First stop in sequence
      ├── 02.png          # Second stop in sequence
      └── 03.png          # Third stop in sequence

LONG_5_stop/
  └── Central Ferry Pier/  # DPIP_stop_name directory
      ├── 01.png          # First stop in sequence
      ├── 02.png          # Second stop in sequence
      └── 03.png          # Third stop in sequence

LONG_route/
  └── Central Ferry Pier.png  # DPIP_stop_name filename

LONG_base_color/
  ├── Central Ferry Pier.png    # Base page
  ├── Central Ferry Pier_2.png  # Page 2 (if >41 stops)
  └── Central Ferry Pier_3.png  # Page 3 (if >82 stops)

LONG_stop_list/
  ├── Central Ferry Pier.png    # Base page
  ├── Central Ferry Pier_2.png  # Page 2 (if >41 stops)
  └── Central Ferry Pier_3.png  # Page 3 (if >82 stops)

LONG_dot/
  ├── Central Ferry Pier.png    # Base page
  ├── Central Ferry Pier_2.png  # Page 2 (if >41 stops)
  └── Central Ferry Pier_3.png  # Page 3 (if >82 stops)
```

## Verification

### Test Results
- **test_dpip_stop_name.py**: 16/16 tests passed
- **test_export_plan.py**: 26/26 tests passed
- **test_dpip_basic.py**: 10/13 tests passed (3 skipped - require licensed fonts)
- **test_dpip_long.py**: 15/17 tests passed (2 skipped - require licensed fonts)

### Compilation Check
- All Python modules compile without syntax errors
- No import errors detected

## Implementation Notes

### Assumptions Documented and Validated
1. **First sequence entry**: DPIP_stop_name is derived from `route_view.sequences[0].stop_id`
2. **Sequence order**: Page indices follow the order of sequences, not arbitrary stop order
3. **Normalization**: Stop names are normalized using `normalize_output_name()` to handle separators
4. **Multi-page naming**: Route-level assets use `_2`, `_3` suffixes (not `02`, `03`)
5. **Directory structure**: 3_stop_mon and LONG_5_stop use two-digit page numbers (`01.png`, not `1.png`)

### Edge Cases Handled
- Empty sequences: Returns None for DPIP_stop_name
- Missing first stop: Returns None for DPIP_stop_name
- Stop not in stops list: Logged as failed generation item
- Routes with >100 stops: Rejected with appropriate warning
- Multi-page routes: Automatic page suffix generation

## Files Modified

1. `app/kmb_hof/export_plan.py`
   - Added `get_dpip_stop_name()` function
   - Updated `runtime_asset_path()` for all LONG families
   - Enhanced documentation

2. `app/kmb_hof/generation.py`
   - Updated import to include `get_dpip_stop_name`
   - Rewrote `_run_dpip_3stop_family()` for route-level generation
   - Rewrote `_run_dpip_5stop_family()` for route-level generation
   - Updated `_run_dpip_long_route_family()` to use DPIP_stop_name
   - Updated `_run_dpip_long_color_family()` to use DPIP_stop_name
   - Updated `_run_dpip_long_dot_family()` to use DPIP_stop_name
   - Updated `_run_dpip_long_stop_list_family()` to use DPIP_stop_name
   - Fixed function signatures and call sites

3. `tests/test_dpip_stop_name.py` (new file)
   - Comprehensive test coverage for new functionality
   - Documentation of runtime semantics

## Preserved Behavior

- 8_words_chi: Still generates per-stop assets (unchanged)
- LED families (led6, led8): Still generates per-stop assets (unchanged)
- Paper_Sign, Sound, mon, 6mon: Still generates per-stop assets (unchanged)
- Template assets: No changes to existing templates
- Font handling: No changes to font loading or rendering

## Summary

The implementation successfully aligns DPIP generator behavior with GPShoilun.osc runtime semantics:

1. ✅ DPIP_stop_name correctly derived from first bus-stop-list entry
2. ✅ 3_stop_mon generates complete route under single DPIP_stop_name directory
3. ✅ LONG_5_stop generates complete route under single DPIP_stop_name directory
4. ✅ LONG_route uses DPIP_stop_name as filename
5. ✅ LONG_base_color uses DPIP_stop_name with optional _2, _3 suffixes
6. ✅ LONG_stop_list uses DPIP_stop_name with optional _2, _3 suffixes
7. ✅ LONG_dot uses DPIP_stop_name with optional _2, _3 suffixes
8. ✅ Two-digit page numbering (01.png, 02.png) for 3_stop_mon and LONG_5_stop
9. ✅ Existing APIs preserved where practical
10. ✅ Comprehensive test coverage added
11. ✅ All tests passing
