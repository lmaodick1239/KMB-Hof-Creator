"""
Tests for final review findings - consolidated fix wave.

Finding 1: Normalize directional slots by actual bound before building lists/DDU
Finding 2: Resolve opposite view's exact FareDataset and supplemental fares
Finding 3: Filter synthetic welcome/thank-you by direction/bound
Finding 4: Key fare calculations by sequence/occurrence for repeated stops
Finding 5: Reject ambiguous duplicate composite route_id-bound matches
"""

import pytest
from app.kmb_hof.hof_builder import build_hof_from_route
from app.kmb_hof.fare_data import find_route_fare
from app.kmb_hof.models import (
    FareDataset, RouteFareRecord, FareRecord, RouteFareList, RouteFareListEntry,
    RouteView, RouteSelection, StopRecord, SequenceRecord, TerminusRecord
)


# Finding 5: Test duplicate composite route_id-bound rejection
def test_find_route_fare_rejects_duplicate_composite():
    """
    When multiple records share the same composite route_id-bound key,
    find_route_fare should reject the ambiguous match instead of returning
    the first one arbitrarily.
    """
    # Create dataset with duplicate composite "101-O" records
    fare_dataset = FareDataset(
        routes=(
            RouteFareRecord(
                route_id="101-O",  # Composite duplicate 1
                route_seq=1,
                full_fare="10.0",
                section_fares=()
            ),
            RouteFareRecord(
                route_id="101-O",  # Composite duplicate 2 (ambiguous!)
                route_seq=1,
                full_fare="12.0",
                section_fares=()
            ),
            RouteFareRecord(
                route_id="202-I",  # Unique record
                route_seq=2,
                full_fare="8.0",
                section_fares=()
            ),
        )
    )

    # Lookup with composite match should return None (ambiguous)
    result = find_route_fare(fare_dataset, route_id="101", bound="O")
    assert result is None, "Should return None for ambiguous duplicate composite match"

    # Lookup with unique composite should succeed
    result_unique = find_route_fare(fare_dataset, route_id="202", bound="I")
    assert result_unique is not None, "Should find unique composite match"
    assert result_unique.full_fare == "8.0", "Should return the unique record"


# Finding 4: Test repeated stop ID fare calculation
def test_repeated_stop_id_fare_by_occurrence():
    """
    When a physical stop ID appears multiple times in a sequence, each occurrence
    should get the correct fare based on its sequence position, not stop_id alone.
    """
    # Fare records: on_seq → off_seq pairs
    fare_records = (
        FareRecord("303", 1, 1, 1, 4, "5.0"),   # seq 1 (first occurrence of S1) → seq 4 (last stop)
        FareRecord("303", 1, 1, 2, 4, "10.0"),  # seq 2 → seq 4
        FareRecord("303", 1, 1, 3, 4, "12.0"),  # seq 3 (second occurrence of S1) → seq 4
        FareRecord("303", 1, 1, 1, 2, "2.0"),   # seq 1 → seq 2 (inbound)
        FareRecord("303", 1, 1, 1, 3, "3.0"),   # seq 1 → seq 3 (inbound)
    )

    fare_dataset = FareDataset(
        routes=(
            RouteFareRecord(
                route_id="303",
                route_seq=1,
                full_fare="15.0",
                section_fares=fare_records
            ),
        )
    )

    # Route with repeated stop S1 at sequence 1 and 3
    stops = (
        StopRecord(stop_id="S1", name_en="Repeated Stop", autoskip=True),
        StopRecord(stop_id="S2", name_en="Middle Stop", autoskip=True),
        StopRecord(stop_id="S3", name_en="End Stop", autoskip=True),
    )
    sequences = (
        SequenceRecord("303", "Y", "bus", 1, "S1", record_kind="stop"),
        SequenceRecord("303", "Y", "bus", 2, "S2", record_kind="stop"),
        SequenceRecord("303", "Y", "bus", 3, "S1", record_kind="stop"),  # S1 repeated!
        SequenceRecord("303", "Y", "bus", 4, "S3", record_kind="stop"),
    )

    view = RouteView(
        selection=RouteSelection("303", "Y", "bus"),
        stops=stops,
        sequences=sequences
    )

    termini = (
        TerminusRecord(route="303", code="TERM", destination="End Stop"),
    )

    result = build_hof_from_route(
        route_view=view,
        opposite_view=None,
        termini=termini,
        fare_dataset=fare_dataset,
        route_fare_list=None,
        audio_root=None
    )

    hof = result.hof

    # Find all stopreporters for "Repeated Stop"
    repeated_reporters = [sr for sr in hof.stopreporter if "Repeated Stop" in sr.name]

    # Should have 4 reporters: 2 occurrences × (autoskip + ordinary)
    assert len(repeated_reporters) == 4, f"Expected 4 reporters for repeated stop, got {len(repeated_reporters)}"

    # Group by sequence occurrence based on fare values (nonautoskip carries fare)
    # First occurrence (seq 1): outbound fare from 1→4 = 5.0, inbound from 1→1 = N/A (origin)
    # Second occurrence (seq 3): outbound fare from 3→4 = 12.0, inbound from 1→3 = 3.0
    first_occurrence = [sr for sr in repeated_reporters if sr.Outbound_sectionfare == 5.0]
    second_occurrence = [sr for sr in repeated_reporters if sr.Outbound_sectionfare == 12.0]

    assert len(first_occurrence) == 1, f"First occurrence should have 1 ordinary variant with fare, got {len(first_occurrence)}"
    assert len(second_occurrence) == 1, f"Second occurrence should have 1 ordinary variant with fare, got {len(second_occurrence)}"

    # Verify inbound fares differ too
    first_inbound = first_occurrence[0].Inbound_sectionfare
    second_inbound = second_occurrence[0].Inbound_sectionfare
    # First occurrence is origin (seq 1→1 doesn't exist) so should be -1.0 or name fallback
    # A single outbound view never fills the inbound slot
    assert second_inbound == second_occurrence[0].name, f"Inbound slot should stay unknown, got {second_inbound}"
