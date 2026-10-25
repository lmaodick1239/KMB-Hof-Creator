#!/usr/bin/env python3
"""Generate test fixture XLSX files."""

import openpyxl
from pathlib import Path

fixtures_dir = Path(__file__).parent

# Create workbook_valid.xlsx with canonical lower-case headers
wb_valid = openpyxl.Workbook()
wb_valid.remove(wb_valid.active)  # Remove default sheet

# Stops sheet
stops = wb_valid.create_sheet("Stops")
stops.append(["stop_id", "name_tc", "name_en", "name_pth", "audio_tc", "audio_en", "audio_pth", "x", "y", "s1", "s2"])
stops.append(["S001", "中環", "Central", "中環", "audio_tc_001.mp3", "audio_en_001.mp3", "audio_pth_001.mp3", "1000.5", "2000.3", "10.0", "5.0"])
stops.append(["S002", "金鐘", "Admiralty", "", "", "", "", "", "", "", ""])  # Blank optional fields
stops.append(["S003", "灣仔", "Wan Chai", "灣仔", "", "", "", "1100.0", "2100.0", "", ""])
stops.append(["S001", "中環重複", "Central Dup", "", "", "", "", "", "", "", ""])  # Duplicate stop_id

# Routes sheet - with numeric and alphanumeric route IDs
routes = wb_valid.create_sheet("Routes")
routes.append(["route"])
routes.append([1.0])  # Will normalize to "1"
routes.append(["101R"])
routes.append([2.0])  # Will normalize to "2"
routes.append(["5X"])

# Sequences sheet
sequences = wb_valid.create_sheet("Sequences")
sequences.append(["route", "bound", "type", "seq", "stopid", "start"])
sequences.append([1.0, "往中環", "正常", 1.0, "S001", None])
sequences.append([1.0, "往中環", "正常", 2.0, "S002", None])
sequences.append(["101R", "Y", "bus", 1.0, "S001", "S001"])
sequences.append(["101R", "Y", "bus", 2.0, "S003", None])
sequences.append([2.0, "往金鐘", "正常", 1.0, "S999", None])  # Unknown stop

# Legacy Sheet1 to verify it's ignored
legacy = wb_valid.create_sheet("Sheet1")
legacy.append(["old_column", "deprecated"])
legacy.append(["data1", "data2"])

wb_valid.save(fixtures_dir / "workbook_valid.xlsx")
print(f"Created {fixtures_dir / 'workbook_valid.xlsx'}")

# Create workbook_missing_required_sheet.xlsx (missing Sequences sheet)
wb_missing = openpyxl.Workbook()
wb_missing.remove(wb_missing.active)

stops_missing = wb_missing.create_sheet("Stops")
stops_missing.append(["stop_id", "name_tc", "name_en"])
stops_missing.append(["S001", "中環", "Central"])

routes_missing = wb_missing.create_sheet("Routes")
routes_missing.append(["route"])
routes_missing.append([1.0])

# Missing Sequences sheet intentionally

wb_missing.save(fixtures_dir / "workbook_missing_required_sheet.xlsx")
print(f"Created {fixtures_dir / 'workbook_missing_required_sheet.xlsx'}")

# Create workbook with alias headers
wb_alias = openpyxl.Workbook()
wb_alias.remove(wb_alias.active)

# Using uppercase/alias headers
stops_alias = wb_alias.create_sheet("Stops")
stops_alias.append(["STOP_ID", "NAME_TC", "NAME_EN", "NAME_PTH", "AUDIO_TC", "AUDIO_EN", "AUDIO_PTH", "X", "Y", "S1", "S2"])
stops_alias.append(["S010", "測試站", "Test Stop", "", "", "", "", "1500.0", "2500.0", "", ""])

routes_alias = wb_alias.create_sheet("Routes")
routes_alias.append(["ROUTE"])
routes_alias.append(["10"])

sequences_alias = wb_alias.create_sheet("Sequences")
sequences_alias.append(["ROUTE", "BOUND", "TYPE", "SEQ", "STOPID", "START"])
sequences_alias.append(["10", "Test Bound", "bus", 1.0, "S010", None])

wb_alias.save(fixtures_dir / "workbook_alias_headers.xlsx")
print(f"Created {fixtures_dir / 'workbook_alias_headers.xlsx'}")

print("\nXLSX fixtures created successfully!")
