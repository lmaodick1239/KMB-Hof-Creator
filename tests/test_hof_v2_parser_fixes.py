"""Regression tests for confirmed HOF.py v2 parser defects."""

import tempfile
from pathlib import Path

import pytest

from HOF import HOF_Hanover


def test_v2_parser_handles_end_tag_before_active_parsing():
    """
    Test that v2 parser handles [end] tag before attempting to parse
    lines as tls_v2 or bsl_v2 data.
    
    Regression test for: v2 parser must handle [end] before active 
    tls_v2/bsl_v2 parsing.
    """
    v2_content = """------------------------------------------
Created with Hof Creator for GX7767 Hoilun
https://github.com/FreeHK-Lunity/GX_hof_creator/
------------------------------------------
[name]
Test Route

[servicetrip]
Regular Service

[global_strings]
0

stringcount_terminus
6

stringcount_busstop
4
[addterminus_list]
\t101\tTest Dest\tBus Full\t\t\t\t\t000101+Test Dest
[end]
[addbusstop_list]
Test Stop\t03 03 NS\t$5.0\t$5.0\tTest Stop\t
[end]
"""
    
    with tempfile.TemporaryDirectory() as tmpdir:
        hof_path = Path(tmpdir) / "test_v2.hof"
        hof_path.write_text(v2_content, encoding="utf-8")
        
        hof = HOF_Hanover()
        result = hof.load_from_hof(str(hof_path))
        
        # Should parse successfully without treating [end] as data
        assert hof.name == "Test Route"
        assert hof.servicetrip == "Regular Service"
        assert len(hof.termini) == 1
        assert len(hof.stopreporter) == 1
        
        # Verify terminus parsed correctly
        # Format: allexit\teric\tdestination\tbusfull\t...\tRTID
        # So conversion[1] is eric (which is "101")
        # But add_terminus gets called with conversion[1] for both eric and destination args
        # Looking at line 1121-1127, it's: add_terminus(conversion[0], conversion[1], eric1, conversion[2], ...)
        # So the second param is eric, and eric1 is calculated from RTID split
        assert hof.termini[0].eric == "101"
        assert hof.termini[0].busfull == "Bus Full"
        
        # Verify stopreporter parsed correctly
        assert hof.stopreporter[0].name == "Test Stop"


def test_v2_section_fares_round_trip_correctly():
    """
    Test that v2 section fares round-trip correctly through
    export_hof_v2 and load_from_hof.
    
    Regression test for: v2 section fares must round-trip correctly
    despite serializer/parser $ prefix behavior.
    """
    hof = HOF_Hanover(name="Fare Test", servicetrip="Test Service")
    
    # Add stopreporter with specific fares
    hof.add_stopreporter(
        name="Stop A",
        EngDisplay="Stop A",
        ChiSeconds=3,
        EngSeconds=3,
        ManSeconds=0,
        Outbound_sectionfare=8.2,
        Inbound_sectionfare=5.4,
        comment=""
    )
    
    hof.add_stopreporter(
        name="Stop B",
        EngDisplay="Stop B",
        ChiSeconds=2,
        EngSeconds=2,
        ManSeconds=0,
        Outbound_sectionfare=12.5,
        Inbound_sectionfare=9.8,
        comment=""
    )
    
    with tempfile.TemporaryDirectory() as tmpdir:
        v2_path = Path(tmpdir) / "fare_test.hof"
        
        # Export to v2 format
        hof.export_hof_v2(str(v2_path))
        
        # Load back from v2 format
        hof_reloaded = HOF_Hanover()
        hof_reloaded.load_from_hof(str(v2_path))
        
        # Verify fares round-tripped correctly
        assert len(hof_reloaded.stopreporter) == 2
        
        stop_a = [s for s in hof_reloaded.stopreporter if s.name == "Stop A"][0]
        assert stop_a.Outbound_sectionfare == 8.2
        assert stop_a.Inbound_sectionfare == 5.4
        
        stop_b = [s for s in hof_reloaded.stopreporter if s.name == "Stop B"][0]
        assert stop_b.Outbound_sectionfare == 12.5
        assert stop_b.Inbound_sectionfare == 9.8


def test_safe_ddu_section_parses_multi_digit_values():
    """
    Test that _safe_ddu_section correctly parses multi-digit numeric
    values from direction strings.
    
    Regression test for: _safe_ddu_section must parse multi-digit 
    numeric values.
    """
    v2_content = """------------------------------------------
Created with Hof Creator for GX7767 Hoilun
https://github.com/FreeHK-Lunity/GX_hof_creator/
------------------------------------------
[name]
DDU Test

[servicetrip]
Regular Service

[global_strings]
0

stringcount_terminus
6

stringcount_busstop
4
[addterminus_list]
[end]
[addbusstop_list]
101R\tOutbound Direction10\tInbound Direction12\t$8.5\t$8.5
[end]
"""
    
    with tempfile.TemporaryDirectory() as tmpdir:
        hof_path = Path(tmpdir) / "ddu_test.hof"
        hof_path.write_text(v2_content, encoding="utf-8")
        
        hof = HOF_Hanover()
        result = hof.load_from_hof(str(hof_path))
        
        # Should parse DDU successfully
        assert len(hof.ddu) == 1
        
        ddu = hof.ddu[0]
        assert ddu.RTNO == "101R"
        
        # Verify multi-digit section times parsed correctly
        assert ddu.sectiontimes_Y == 10, f"Expected 10 but got {ddu.sectiontimes_Y}"
        assert ddu.sectiontimes_Z == 12, f"Expected 12 but got {ddu.sectiontimes_Z}"
        
        # Verify prices parsed correctly
        assert ddu.Outbound_price == 8.5
        assert ddu.Inbound_price == 8.5


def test_v2_ddu_prices_round_trip_correctly():
    """
    Test that v2 DDU prices round-trip correctly through
    export_hof_v2 and load_from_hof with correct field order.
    
    Additional regression test for correct field ordering in DDU.
    """
    hof = HOF_Hanover(name="DDU Price Test", servicetrip="Test Service")
    
    # Add DDU with specific prices
    hof.add_ddu(
        RTNO="202R",
        Outbound_dir="To Destination",
        Inbound_dir="To Origin",
        Outbound_price=15.5,
        Inbound_price=12.3,
        sectiontimes_Y=5,
        sectiontimes_Z=7
    )
    
    with tempfile.TemporaryDirectory() as tmpdir:
        v2_path = Path(tmpdir) / "ddu_price_test.hof"
        
        # Export to v2 format
        hof.export_hof_v2(str(v2_path))
        
        # Load back from v2 format
        hof_reloaded = HOF_Hanover()
        hof_reloaded.load_from_hof(str(v2_path))
        
        # Verify DDU round-tripped correctly
        assert len(hof_reloaded.ddu) == 1
        
        ddu = hof_reloaded.ddu[0]
        assert ddu.RTNO == "202R"
        assert ddu.Outbound_price == 15.5, f"Expected Outbound 15.5 but got {ddu.Outbound_price}"
        assert ddu.Inbound_price == 12.3, f"Expected Inbound 12.3 but got {ddu.Inbound_price}"
        assert ddu.sectiontimes_Y == 5
        assert ddu.sectiontimes_Z == 7
