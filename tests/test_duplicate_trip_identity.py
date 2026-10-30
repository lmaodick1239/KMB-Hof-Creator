"""Terminus pairs that produce the same trip identity (NAMING_DESIGN_SPEC section 5)."""

from pathlib import Path

import pytest

from app.kmb_hof import naming
from app.kmb_hof.export_plan import build_project_export_plan, get_dpip_stop_name, get_trip_key
from app.kmb_hof.generation import _disambiguated_views, _welcome_stem
from app.kmb_hof.hof_builder import HOFBuilderError, build_hof_from_route
from app.kmb_hof.models import RouteSelection, RouteView, SequenceRecord, StopRecord, TerminusRecord
from app.kmb_hof.route_data import TerminusIdentityError, disambiguate_termini

ROUTE = "31M"


def _terminus(name_en: str, bound: str) -> TerminusRecord:
    return TerminusRecord(
        code=naming.terminus_code(ROUTE, name_en),
        route=ROUTE,
        destination=name_en,
        welcome_display=name_en,
        thank_you_display=name_en,
        bound=bound,
    )


def _view(bound: str, terminal_en: str, first_id: str) -> RouteView:
    stops = (
        StopRecord(first_id, name_tc="起", name_en=f"START {bound}"),
        StopRecord(f"T{bound}", name_tc="終", name_en=terminal_en),
    )
    return RouteView(
        selection=RouteSelection(ROUTE, bound, "bus"),
        stops=stops,
        sequences=(
            SequenceRecord(ROUTE, bound, "bus", 1, first_id, record_kind="stop"),
            SequenceRecord(ROUTE, bound, "bus", 2, f"T{bound}", record_kind="stop"),
        ),
        termini=(_terminus(terminal_en, bound),),
    )


def _pair(terminal_o: str, terminal_i: str) -> tuple[RouteView, RouteView]:
    return _view("O", terminal_o, "A1"), _view("I", terminal_i, "B1")


def _lists(result):
    infosys = result.hof.infosystem[0]
    return infosys.busstop_list1_class._busstops, infosys.busstop_list2_class._busstops


def _reporter_names(result):
    return [record.name for record in result.hof.stopreporter]


def test_identical_display_circular_route_is_deduped_silently():
    out, back = _pair("KING FUNG STREET", "KING FUNG STREET")
    result = build_hof_from_route(out, opposite_view=back, termini=out.termini + back.termini)

    names = _reporter_names(result)
    assert names.count("~31M_KFS") == 1
    assert names.count("#31M_KFS") == 1
    list1, list2 = _lists(result)
    assert list1[0] == list2[0] == "~31M_KFS"
    assert list1[-1] == list2[-1] == "#31M_KFS"
    assert not [w for w in result.warnings if "31M" in w]


def test_identical_display_leaves_codes_unsuffixed():
    out, back = _pair("KING FUNG STREET", "KING FUNG STREET")
    codes = [t.code for t in disambiguate_termini(out.termini + back.termini)]
    assert codes == ["31M-KFS", "31M-KFS"]


def test_differing_display_gets_numeric_suffix_on_both_records():
    out, back = _pair("KING FUNG STREET", "KWAI FONG STATION")
    assert out.termini[0].code == back.termini[0].code == "31M-KFS"

    result = build_hof_from_route(out, opposite_view=back, termini=out.termini + back.termini)

    names = _reporter_names(result)
    for name in ("~31M_KFS1", "#31M_KFS1", "~31M_KFS2", "#31M_KFS2"):
        assert names.count(name) == 1
    assert "~31M_KFS" not in names
    list1, list2 = _lists(result)
    assert (list1[0], list1[-1]) == ("~31M_KFS1", "#31M_KFS1")
    assert (list2[0], list2[-1]) == ("~31M_KFS2", "#31M_KFS2")
    displays = {r.name: r.EngDisplay for r in result.hof.stopreporter}
    assert displays["~31M_KFS1"] == "KING FUNG STREET"
    assert displays["~31M_KFS2"] == "KWAI FONG STATION"


def test_suffix_numbering_does_not_depend_on_selection_order():
    out, back = _pair("KING FUNG STREET", "KWAI FONG STATION")
    forward = [t.code for t in disambiguate_termini(out.termini + back.termini)]
    reverse = [t.code for t in disambiguate_termini(back.termini + out.termini)]
    assert forward == ["31M-KFS1", "31M-KFS2"]
    assert reverse == ["31M-KFS2", "31M-KFS1"]


def test_suffixing_is_idempotent_and_keeps_bound_ownership():
    out, back = _pair("KING FUNG STREET", "KWAI FONG STATION")
    once = disambiguate_termini(out.termini + back.termini)
    assert disambiguate_termini(once) == once
    assert [t.bound for t in once] == ["O", "I"]


def test_trip_directory_keys_and_asset_keys_follow_the_suffix():
    views = _disambiguated_views(_pair("KING FUNG STREET", "KWAI FONG STATION"))
    out, back = views

    assert [get_trip_key(v) for v in views] == ["31M_KFS1", "31M_KFS2"]
    assert [get_dpip_stop_name(v) for v in views] == ["31M_KFS1", "31M_KFS2"]
    assert [_welcome_stem(v) for v in views] == ["~31M_KFS1", "~31M_KFS2"]

    plan = build_project_export_plan(views, frozenset(["audio"]), Path("/p"))
    trip_assets = {
        a.runtime_name for route_plan in plan.route_plans for a in route_plan.assets if a.stop_id is None
    }
    assert trip_assets == {"~31M_KFS1", "#31M_KFS1", "~31M_KFS2", "#31M_KFS2"}


def test_unsuffixed_views_keep_the_plain_key():
    views = _disambiguated_views(_pair("KING FUNG STREET", "KING FUNG STREET"))
    assert [get_trip_key(v) for v in views] == ["31M_KFS", "31M_KFS"]


def test_still_ambiguous_identity_raises_naming_both_stops():
    clash = _terminus("K F S 1", "O")  # natural code 31M-KFS1
    kfs_a = _terminus("KING FUNG STREET", "O")
    kfs_b = _terminus("KWAI FONG STATION", "I")
    assert clash.code == "31M-KFS1"

    with pytest.raises(TerminusIdentityError) as info:
        disambiguate_termini((kfs_a, kfs_b, clash))
    assert "KING FUNG STREET" in str(info.value) or "KWAI FONG STATION" in str(info.value)
    assert "K F S 1" in str(info.value)

    out, back = _pair("KING FUNG STREET", "KWAI FONG STATION")
    with pytest.raises(HOFBuilderError, match="31M_KFS1"):
        build_hof_from_route(out, opposite_view=back, termini=(kfs_a, kfs_b, clash))


def test_multiple_route_types_ending_at_same_terminus_are_disambiguated():
    def make_view(route_type, bound="O"):
        stops = (
            StopRecord("S001", name_tc="起", name_en="START"),
            StopRecord("S002", name_tc="終", name_en="ISLAND RESORT"),
        )
        return RouteView(
            selection=RouteSelection("606", bound, route_type),
            stops=stops,
            sequences=(
                SequenceRecord("606", bound, route_type, 1, "S001", record_kind="stop"),
                SequenceRecord("606", bound, route_type, 2, "S002", record_kind="stop"),
            ),
            termini=(TerminusRecord(code="606-ISR", route="606", destination="ISLAND RESORT"),),
        )

    v_normal = make_view("正常")
    v_spec1 = make_view("不上耀東")
    v_spec2 = make_view("不入環翠道")

    disambiguated = _disambiguated_views((v_normal, v_spec1, v_spec2))
    trip_keys = [get_trip_key(v) for v in disambiguated]

    assert trip_keys[0] == "606_ISR"
    assert trip_keys[1] == "606_ISR1"
    assert trip_keys[2] == "606_ISR2"
    assert len(set(trip_keys)) == 3

