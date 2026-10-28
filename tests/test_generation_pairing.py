"""Tests for paired direction input and HOF generation pairing."""

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from app.kmb_hof.generation import run_generation_multi
from app.kmb_hof.models import (
    FareDataset,
    GenerationOptions,
    RouteSelection,
    RouteView,
    SequenceRecord,
    StopRecord,
    TerminusRecord,
)


@pytest.fixture
def outbound_view():
    """Sample outbound route view."""
    return RouteView(
        selection=RouteSelection(route="101", bound="O", route_type="1"),
        stops=(
            StopRecord(
                stop_id="S001",
                name_tc="中環碼頭",
                name_en="Central Ferry Pier",
            ),
            StopRecord(
                stop_id="S002",
                name_tc="金鐘站",
                name_en="Admiralty Station",
            ),
            StopRecord(
                stop_id="S003",
                name_tc="灣仔",
                name_en="Wan Chai",
            ),
        ),
        sequences=(
            SequenceRecord(
                route="101",
                bound="O",
                route_type="1",
                sequence=1,
                stop_id="S001",
                record_kind="stop",
            ),
            SequenceRecord(
                route="101",
                bound="O",
                route_type="1",
                sequence=2,
                stop_id="S002",
                record_kind="stop",
            ),
            SequenceRecord(
                route="101",
                bound="O",
                route_type="1",
                sequence=3,
                stop_id="S003",
                record_kind="stop",
            ),
        ),
        termini=(
            TerminusRecord(
                code="101-O",
                route="101",
                destination="Wan Chai",
                busfull="Bus Full",
            ),
        ),
    )


@pytest.fixture
def inbound_view():
    """Sample inbound route view with DIFFERENT stop order."""
    return RouteView(
        selection=RouteSelection(route="101", bound="I", route_type="1"),
        stops=(
            StopRecord(
                stop_id="S003",
                name_tc="灣仔",
                name_en="Wan Chai",
            ),
            StopRecord(
                stop_id="S004",
                name_tc="銅鑼灣",
                name_en="Causeway Bay",
            ),
            StopRecord(
                stop_id="S001",
                name_tc="中環碼頭",
                name_en="Central Ferry Pier",
            ),
        ),
        sequences=(
            SequenceRecord(
                route="101",
                bound="I",
                route_type="1",
                sequence=1,
                stop_id="S003",
                record_kind="stop",
            ),
            SequenceRecord(
                route="101",
                bound="I",
                route_type="1",
                sequence=2,
                stop_id="S004",
                record_kind="stop",
            ),
            SequenceRecord(
                route="101",
                bound="I",
                route_type="1",
                sequence=3,
                stop_id="S001",
                record_kind="stop",
            ),
        ),
        termini=(
            TerminusRecord(
                code="101-I",
                route="101",
                destination="Central",
                busfull="Bus Full",
            ),
        ),
    )


@pytest.fixture
def fare_dataset():
    """Empty fare dataset."""
    return FareDataset(
        routes=(),
        source_url="https://example.com/fares.json",
        source_sha256="abc123",
        cache_status="fresh",
    )


@pytest.fixture
def workbook_metadata():
    """Sample workbook metadata."""
    return {
        "source_id": "test_workbook",
        "sha256": "def456",
        "cache_status": "fresh",
    }


def test_paired_directions_use_own_stop_orders(
    tmp_path,
    outbound_view,
    inbound_view,
    fare_dataset,
    workbook_metadata,
):
    """Test that paired directions each use their own stop order, not reversed lists."""
    
    # Track calls to build_hof_from_route
    hof_calls = []
    
    def track_hof_call(route_view, **kwargs):
        """Spy on HOF builder calls to verify stop order."""
        from types import SimpleNamespace
        
        # Record the stop order from this view
        stop_ids = [seq.stop_id for seq in route_view.sequences if seq.record_kind == "stop"]
        hof_calls.append({
            "route": route_view.selection.route,
            "bound": route_view.selection.bound,
            "stop_ids": stop_ids,
            "opposite_view": kwargs.get("opposite_view"),
        })
        
        # Return mock HOF result
        class MockHof:
            def export_hof(self, path): Path(path).write_text("")
            def export_hof_v2(self, path): Path(path).write_text("")
            def save_to_db(self, path): Path(path).write_text("")
        
        return SimpleNamespace(hof=MockHof(), unresolved=(), warnings=())
    
    with patch("app.kmb_hof.generation.build_hof_from_route", side_effect=track_hof_call):
        options = GenerationOptions(
            display_system="Hanover",
            families=frozenset({"hof"}),
            audio_root=tmp_path / "audio",
            asset_root=tmp_path / "assets",
            project_root=tmp_path / "project",
        )
        
        run_generation_multi(
            route_views=(outbound_view, inbound_view),
            fare_dataset=fare_dataset,
            options=options,
            workbook_metadata=workbook_metadata,
        )
    
    # Verify both directions were called with their own stop orders
    assert len(hof_calls) == 2
    
    outbound_call = next(c for c in hof_calls if c["bound"] == "O")
    inbound_call = next(c for c in hof_calls if c["bound"] == "I")
    
    # Outbound should have: S001, S002, S003
    assert outbound_call["stop_ids"] == ["S001", "S002", "S003"]
    
    # Inbound should have: S003, S004, S001 (NOT reversed outbound)
    assert inbound_call["stop_ids"] == ["S003", "S004", "S001"]
    
    # Each should have received the opposite view
    assert outbound_call["opposite_view"] is not None
    assert outbound_call["opposite_view"].selection.bound == "I"
    assert inbound_call["opposite_view"] is not None
    assert inbound_call["opposite_view"].selection.bound == "O"


def test_single_view_receives_no_opposite_and_unresolved_direction(
    tmp_path,
    outbound_view,
    fare_dataset,
    workbook_metadata,
):
    """Test that single view without opposite direction receives unresolved direction field."""
    
    # Track calls to build_hof_from_route
    hof_calls = []
    
    def track_hof_call(route_view, **kwargs):
        """Spy on HOF builder calls."""
        from types import SimpleNamespace
        
        hof_calls.append({
            "route": route_view.selection.route,
            "bound": route_view.selection.bound,
            "opposite_view": kwargs.get("opposite_view"),
        })
        
        # Return mock HOF result with unresolved direction field
        class MockHof:
            def export_hof(self, path): Path(path).write_text("")
            def export_hof_v2(self, path): Path(path).write_text("")
            def save_to_db(self, path): Path(path).write_text("")
        
        from app.kmb_hof.hof_builder import UnresolvedField
        
        unresolved = (
            UnresolvedField(
                field_name="opposite_direction",
                context=f"route {route_view.selection.route}-{route_view.selection.bound}",
                reason="No opposite direction view provided",
                suggested_value="",
            ),
        )
        
        return SimpleNamespace(hof=MockHof(), unresolved=unresolved, warnings=())
    
    with patch("app.kmb_hof.generation.build_hof_from_route", side_effect=track_hof_call):
        options = GenerationOptions(
            display_system="Hanover",
            families=frozenset({"hof"}),
            audio_root=tmp_path / "audio",
            asset_root=tmp_path / "assets",
            project_root=tmp_path / "project",
        )
        
        report = run_generation_multi(
            route_views=(outbound_view,),
            fare_dataset=fare_dataset,
            options=options,
            workbook_metadata=workbook_metadata,
        )
    
    # Verify single call with no opposite view
    assert len(hof_calls) == 1
    assert hof_calls[0]["bound"] == "O"
    assert hof_calls[0]["opposite_view"] is None
    
    # Verify unresolved direction field is reported
    hof_items = [item for item in report.items if item.family == "hof"]
    assert len(hof_items) == 1
    assert "opposite_direction" in str(hof_items[0].warnings)
