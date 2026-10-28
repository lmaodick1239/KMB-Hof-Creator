# Asset Naming and Runtime Path Fixes - Summary

## Issues Fixed

### 1. HOF Runtime Stop Name Mismatch
**Problem**: HOF stopreporter `name` field used raw workbook values (e.g., "Admiralty@Line 2"), while asset generation used normalized names (e.g., "Admiralty Line 2"). This caused runtime mismatches when OMSI scripts referenced assets using HOF names.

**Fix**: 
- `hof_builder.py`: Updated to use `safe_normalize_output_name()` for HOF stopreporter names
- Both HOF and asset filenames now use identical normalized stems
- HOF name: `"Admiralty Line 2"` → Asset: `Admiralty Line 2.bmp` ✓

### 2. Non-ASCII-Only Text Handling
**Problem**: `normalize_output_name()` raised `InvalidNameError` for Chinese-only text, causing generation failures.

**Fix**:
- Added `safe_normalize_output_name(text, fallback_id)` in `textures/common.py`
- Falls back to `stop_id` when normalization fails (non-ASCII-only, empty, reserved names)
- Example: Chinese-only "中環碼頭" → falls back to "S003" instead of failing

### 3. Audio/LED Routing Through runtime_asset_path
**Problem**: Audio, LED8, and LED6 families wrote to staging directories (`staging_dir / "audio"`, `staging_dir / "led8"`) instead of using `runtime_asset_path()` for proper OMSI structure.

**Fix**:
- `generation.py`: Updated `_run_audio_family()`, `_run_led8_family()`, `_run_led6_family()`
- Now route through `runtime_asset_path()` with correct family names:
  - Audio: `"Sound"` family → `GX7767_GPSHoilun/Sound/`
  - LED8: `"mon"` family → `GX7767_GPSHoilun/mon/`
  - LED6: `"6mon"` family → `GX7767_GPSHoilun/6mon/`

### 4. Export Plan Safe Normalization
**Problem**: `export_plan.py` used `normalize_output_name()` which could fail on edge cases.

**Fix**:
- Updated `build_project_export_plan()` to use `safe_normalize_output_name()`
- Updated `get_dpip_stop_name()` with fallback logic
- RuntimeAsset records now always have valid runtime names

## Files Changed

### Core Implementation
- `app/kmb_hof/textures/common.py`: Added `safe_normalize_output_name()` function
- `app/kmb_hof/hof_builder.py`: Use normalized names for HOF stopreporter records
- `app/kmb_hof/export_plan.py`: Use safe normalization with fallbacks
- `app/kmb_hof/generation.py`: Route audio/LED through `runtime_asset_path()` with correct families

### Tests
- `tests/test_asset_naming_regression.py`: **NEW** - 21 regression tests covering:
  - Safe normalization with various edge cases
  - HOF runtime name matching
  - Runtime asset path families
  - Non-ASCII text handling
- `tests/test_generation.py`: Updated to check OMSI runtime paths instead of staging paths

## Test Results

### New Regression Tests
```
tests/test_asset_naming_regression.py .......... 21/21 PASSED
```

### Existing Test Suites
```
tests/test_export_plan.py ................. 26/26 PASSED
tests/test_dpip_stop_name.py ............. 22/22 PASSED  
tests/test_generation.py ................. 23/23 PASSED
tests/test_dpip_basic.py ................. 29/29 PASSED
tests/test_hof_builder.py ................ 23/23 PASSED
tests/test_audio.py ...................... 96/96 PASSED
tests/test_led_textures.py ............... 24/24 PASSED (3 skipped)
```

**Total: 244 tests passed**

## Behavior Changes

### Before
- HOF name: `"Admiralty@Line 2"` vs Asset: `Admiralty Line 2.bmp` ✗ (mismatch)
- Chinese-only names: Raised `InvalidNameError` ✗ (generation failure)
- Audio files: Published to `project/audio/` ✗ (wrong structure)
- LED files: Published to `staging/led8/`, `staging/led6/` ✗ (wrong structure)

### After
- HOF name: `"Admiralty Line 2"` vs Asset: `Admiralty Line 2.bmp` ✓ (match)
- Chinese-only names: Falls back to stop_id (e.g., "S003") ✓ (no failure)
- Audio files: Published to `project/GX7767Electronics/GX7767_GPSHoilun/Sound/` ✓
- LED8 files: Published to `project/GX7767Electronics/GX7767_GPSHoilun/mon/` ✓
- LED6 files: Published to `project/GX7767Electronics/GX7767_GPSHoilun/6mon/` ✓

## Edge Cases Handled

1. **Non-ASCII-only text**: Falls back to stop_id
2. **Empty/whitespace text**: Falls back to stop_id
3. **Special characters only**: Falls back to stop_id
4. **Reserved Windows names**: Falls back to stop_id
5. **Path traversal attempts**: Falls back to stop_id
6. **Mixed Chinese/English**: Extracts ASCII portion if valid, else falls back

## Preserved Behavior

- Existing marker/display values unchanged
- Route-level DPIP names (`~307P_FUT`) logic unchanged
- Welcome/thank-you record naming unchanged
- LONG_* family routing unchanged
- All unrelated route_data.py, HOF.py changes preserved
