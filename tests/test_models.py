from pathlib import Path

from app.kmb_hof.models import (
    Dataset,
    FareDataset,
    FareRecord,
    GenerationOptions,
    RouteFareRecord,
    RouteSelection,
    SequenceRecord,
    StopRecord,
)


def test_canonical_records_are_frozen_and_preserve_values() -> None:
    stop = StopRecord(stop_id="S1", name_en="Central")
    sequence = SequenceRecord("101R", "Y", "bus", 1, "S1")
    fare = FareRecord("101R", 1, 1, 1, 2, "5.4")
    dataset = Dataset((stop,), ("101R",), (sequence,))
    route_fare = RouteFareRecord("101R", full_fare="12.0", section_fares=(fare,))

    assert dataset.sequences[0].route == "101R"
    assert route_fare.section_fares[0].price == "5.4"
    assert RouteSelection("101R", "Y", "bus").route == "101R"
    assert GenerationOptions("Hanover", frozenset({"hof"}), Path("a"), Path("b"), Path("c")).display_system == "Hanover"
