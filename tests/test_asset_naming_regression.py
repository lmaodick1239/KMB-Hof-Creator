"""Asset producers share HOF identities, trip keys, and collision handling."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from app.kmb_hof import generation
from app.kmb_hof.export_plan import build_project_export_plan
from app.kmb_hof.hof_builder import build_hof_from_route
from app.kmb_hof.models import RouteSelection, RouteView, SequenceRecord, StopRecord
from app.kmb_hof.textures.common import safe_normalize_output_name


@pytest.mark.parametrize(
    "text, expected",
    [("中環 Central 碼頭", "中環 Central 碼頭"), ("中" * 500, "中" * 500), ("@@@|||~~~", "@@@___~~~")],
)
def test_safe_normalizer_preserves_unicode_and_legal_markers(text, expected):
    assert safe_normalize_output_name(text, "S001") == expected


@pytest.mark.parametrize(
    "name_en, expected_name, expected_display",
    [
        ("Central Ferry Pier", "Central Ferry Pier", "Central Ferry Pier"),
        ("Admiralty@Line 2", "Admiralty Line 2", "Admiralty@Line 2"),
        ("中環碼頭", "中環碼頭", "中環碼頭"),
    ],
)
def test_hof_and_export_plan_use_the_same_names_without_losing_display_text(name_en, expected_name, expected_display):
    view = _stem_view([StopRecord("S001", name_tc="中環碼頭", name_en=name_en, autoskip=True)])
    hof = build_hof_from_route(view).hof
    assert [(r.name, r.EngDisplay) for r in hof.stopreporter] == [
        ("_" + expected_name, expected_display), (expected_name, expected_display),
    ]
    plan = build_project_export_plan((view,), frozenset({"audio", "led8"}), Path("/test"))
    assert [(a.stop_id, a.runtime_name, a.display_value) for a in plan.route_plans[0].assets] == [
        ("S001", expected_name, name_en),
    ]


def test_audio_and_8word_share_stems_but_select_their_own_identities(tmp_path, monkeypatch):
    audio_stems, dpip_stems = [], []

    def audio(**kwargs):
        audio_stems.append(kwargs["target_path"].stem)
        return SimpleNamespace(status="complete", output_path=kwargs["target_path"], warnings=())

    def dpip(**kwargs):
        dpip_stems.append(kwargs["output_stem"])
        return [generation.DPIPItemResult(output_path=kwargs["target_path"], status="complete")]

    monkeypatch.setattr(generation, "assemble_audio", audio)
    monkeypatch.setattr(generation, "generate_dpip_8word_item", dpip)
    view = _stem_view([
        StopRecord("S001", name_tc="一", name_en="Pier|Gate", autoskip=True),
        StopRecord("S002", name_tc="二", name_en="Pier|Gate", autoskip=True),
        StopRecord("S003", name_tc="三", name_en="Plain", autoskip=False),
    ])
    generation._run_audio_family(view, tmp_path, tmp_path)
    generation._run_dpip_8word_family(view, object(), object(), tmp_path)
    assert audio_stems == ["_Pier Gate"]
    assert dpip_stems == ["_Pier Gate", "Pier Gate", "Plain"]


def _stem_view(stops):
    return RouteView(
        selection=RouteSelection("31", "O", "bus"),
        stops=tuple(stops),
        sequences=tuple(
            SequenceRecord("31", "O", "bus", i + 1, s.stop_id, record_kind="stop")
            for i, s in enumerate(stops)
        ),
        termini=(),
    )


def _trip_view(origin_en):
    stops = (
        StopRecord("S001", name_tc="起", name_en=origin_en, autoskip=True),
        StopRecord("S002", name_tc="終", name_en="Tai Po Centre", autoskip=True),
    )
    return RouteView(
        selection=RouteSelection("101", "O", "1"),
        stops=stops,
        sequences=(
            SequenceRecord("101", "O", "1", 0, "S001101W", record_kind="announcement"),
            SequenceRecord("101", "O", "1", 1, "S001", record_kind="stop"),
            SequenceRecord("101", "O", "1", 2, "S002", record_kind="stop"),
            SequenceRecord("101", "O", "1", 3, "S002101G", record_kind="announcement"),
        ),
        termini=(),
    )


def test_welcome_stem_follows_trip_identity_not_welcome_text(tmp_path, monkeypatch):
    stems = []

    def spy(*args, **kwargs):
        stems.append(kwargs["output_stem"])
        return [generation.DPIPItemResult(output_path=kwargs["target_path"], status="complete")]

    monkeypatch.setattr(generation, "generate_dpip_8word_item", spy)
    welcomes = []
    for origin in ("Origin One", "Origin Two"):
        stems.clear()
        generation._run_dpip_8word_family(_trip_view(origin), object(), object(), tmp_path)
        welcomes.append(stems[0])
    assert welcomes == ["~101_TPC", "~101_TPC"]


def test_long_families_share_one_trip_key(tmp_path, monkeypatch):
    keys = {}
    destinations = []

    def spy(name):
        def _spy(**kwargs):
            keys[name] = kwargs["output_stem"]
            if name == "route":
                destinations.append((kwargs["destination_tc"], kwargs["destination_en"]))
            return [generation.DPIPLongItemResult(output_path=kwargs["output_dir"] / "x.png", status="complete")] \
                if name != "route" else generation.DPIPLongItemResult(output_path=tmp_path / "x.png", status="complete")
        return _spy

    monkeypatch.setattr(generation, "generate_dpip_long_route", spy("route"))
    monkeypatch.setattr(generation, "generate_dpip_long_color", spy("color"))
    monkeypatch.setattr(generation, "generate_dpip_long_dot", spy("dot"))
    monkeypatch.setattr(generation, "generate_dpip_long_stop_list", spy("stop_list"))
    view = _trip_view("Origin One")
    for runner in (
        generation._run_dpip_long_route_family,
        generation._run_dpip_long_color_family,
        generation._run_dpip_long_dot_family,
        generation._run_dpip_long_stop_list_family,
    ):
        runner(view, object(), object(), tmp_path)
    assert keys == {k: "101_TPC" for k in ("route", "color", "dot", "stop_list")}
    assert destinations == [("終", "Tai Po Centre")]


def test_blank_stop_uses_rail_asset_without_fonts(tmp_path):
    rail = Path(__file__).parent / "fixtures" / "test_assets" / "templates" / "rail.png"
    fonts = SimpleNamespace(ms_jhenghei_bold=tmp_path / "missing.ttf")
    templates = SimpleNamespace(dpip_rail=rail)
    view = _stem_view([StopRecord("S001", name_tc="", name_en="Pier", autoskip=True)])
    results = generation._run_dpip_8word_family(view, fonts, templates, tmp_path)
    assert [r.status for r in results] == ["complete", "complete"]
    assert all(r.output_paths[0].read_bytes() == rail.read_bytes() for r in results)


def test_distinct_identities_sharing_a_stem_are_reported():
    view = _stem_view([
        StopRecord("S001", name_tc="一", name_en="CON"),
        StopRecord("S002", name_tc="二", name_en="S001"),
    ])
    # CON falls back to S001, which is already another stop's identity.
    conflicts = generation._stem_conflicts(view)
    assert [(r.family, r.status, r.item_key) for r in conflicts] == [("asset_stem", "failed", "31_O_bus:S002:S001")]
    assert "S001" in conflicts[0].warnings[0] and "S002" in conflicts[0].warnings[0]


def test_circular_route_bounds_get_distinct_trip_keys():
    from app.kmb_hof.export_plan import get_dpip_stop_name

    def view(bound, terminal_en):
        stops = (
            StopRecord("S001", name_tc="起", name_en="Origin"),
            StopRecord("S002", name_tc="終", name_en=terminal_en),
        )
        return RouteView(
            selection=RouteSelection("285A", bound, "1"), stops=stops,
            sequences=(
                SequenceRecord("285A", bound, "1", 1, "S001", record_kind="stop"),
                SequenceRecord("285A", bound, "1", 2, "S002", record_kind="stop"),
            ),
        )

    assert get_dpip_stop_name(view("火炭駿洋", "FO TAN|CHUN YEUNG")) == "285A_FTCY"
    assert get_dpip_stop_name(view("駿洋火炭", "CHUN YEUNG|FO TAN")) == "285A_CYFT"


def test_shared_trip_key_across_views_is_reported():
    from app.kmb_hof import generation
    from app.kmb_hof.models import TerminusRecord

    def view(route_type):
        base = _trip_view("Origin")
        return RouteView(
            selection=RouteSelection("101", "O", route_type), stops=base.stops, sequences=base.sequences,
            termini=(TerminusRecord(code="101-O", route="101", destination="O"),),
        )

    first, second = view("1"), view("2")
    assert generation._trip_key_conflicts((first, second)) == {}
    from dataclasses import replace
    changed = replace(second, stops=(replace(second.stops[0], name_tc="不同起點"), *second.stops[1:]))
    conflicts = generation._trip_key_conflicts((first, changed))
    assert list(conflicts) == [id(changed)]
    assert (conflicts[id(changed)].status, conflicts[id(changed)].item_key) == ("failed", "101_O_2")
    assert generation._trip_key_conflicts((first,)) == {}


def test_terminus_ownership_follows_bound_alias_not_code():
    from app.kmb_hof.fare_data import terminus_owned_by
    from app.kmb_hof.models import TerminusRecord

    base = _trip_view("Origin")
    view = RouteView(
        selection=RouteSelection("101", "I", "1"), stops=base.stops, sequences=base.sequences,
    )
    # legacy records (no bound): the code suffix decides, aliases included
    assert terminus_owned_by(TerminusRecord(code="101-2", route="101", destination="2"), view)
    assert not terminus_owned_by(TerminusRecord(code="101-O", route="101", destination="O"), view)
    # new records: the explicit bound decides, whatever the code looks like
    assert terminus_owned_by(TerminusRecord(code="101-TPC", route="101", destination="", bound="2"), view)
    assert terminus_owned_by(TerminusRecord(code="101-TPC", route="101", destination="", bound="I"), view)
    assert not terminus_owned_by(TerminusRecord(code="101-TPC", route="101", destination="", bound="O"), view)


def test_unowned_termini_do_not_collide():
    from app.kmb_hof.export_plan import get_trip_key
    from app.kmb_hof.models import TerminusRecord

    def view(bound, terminal_en):
        stops = (
            StopRecord("S001", name_tc="起", name_en="Origin"),
            StopRecord("S002", name_tc="終", name_en=terminal_en),
        )
        return RouteView(
            selection=RouteSelection("101", bound, "1"), stops=stops,
            sequences=(
                SequenceRecord("101", bound, "1", 1, "S001", record_kind="stop"),
                SequenceRecord("101", bound, "1", 2, "S002", record_kind="stop"),
                SequenceRecord("101", bound, "1", 3, "S002101G", record_kind="announcement"),
            ),
            termini=(TerminusRecord(code="101-O", route="101", destination="O"),),
        )

    inbound, alias = view("I", "Tai Po Centre"), view("2", "Kwun Tong Ferry")
    assert get_trip_key(inbound) == "101_TPC"
    assert get_trip_key(alias) == "101_KTF"
    assert generation._trip_key_conflicts((inbound, alias)) == {}


def test_conflicting_trip_is_skipped_before_generating_assets(tmp_path, monkeypatch):

    from PIL import Image

    from app.kmb_hof import generation
    from app.kmb_hof.models import GenerationOptions, TerminusRecord
    from app.kmb_hof.textures.common import check_template_assets

    fixtures = Path(__file__).parent / "fixtures" / "test_assets"
    templates = check_template_assets(fixtures)
    monkeypatch.setattr(generation, "check_font_assets", lambda _: SimpleNamespace())
    monkeypatch.setattr(generation, "check_template_assets", lambda _: templates)
    calls = {"8word": [], "3stop": [], "route": []}

    def write(path):
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (2598, 1088), "white").save(path)
        return path

    def fake_8word(**kw):
        calls["8word"].append(kw["output_stem"])
        return [generation.DPIPItemResult(output_path=write(kw["target_path"]), status="complete")]

    def fake_3stop(**kw):
        calls["3stop"].append(kw["target_dir"])
        return generation.DPIPItemResult(output_path=write(kw["target_dir"] / f"{kw['page_index']:02d}.png"), status="complete")

    def fake_route(**kw):
        calls["route"].append(kw["target_path"])
        return generation.DPIPLongItemResult(output_path=write(kw["target_path"]), status="complete")

    monkeypatch.setattr(generation, "generate_dpip_8word_item", fake_8word)
    monkeypatch.setattr(generation, "generate_dpip_3stop_item", fake_3stop)
    monkeypatch.setattr(generation, "generate_dpip_long_route", fake_route)

    def view(route_type):
        base = _trip_view("Origin")
        return RouteView(
            selection=RouteSelection("101", "O", route_type), stops=base.stops, sequences=base.sequences,
            termini=(TerminusRecord(code="101-O", route="101", destination="O"),),
        )

    options = GenerationOptions(
        display_system="Hanover",
        families=frozenset({"dpip_8word", "dpip_3stop", "dpip_long_route"}),
        audio_root=tmp_path, asset_root=tmp_path, project_root=tmp_path / "out", reviewed_hof_values={},
    )
    from app.kmb_hof.models import FareDataset
    report = generation.run_generation_multi(
        route_views=(view("1"), view("2")),
        fare_dataset=FareDataset(routes=(), source_url="u", source_sha256="a", cache_status="fresh"),
        options=options,
        workbook_metadata={"source_id": "t", "sha256": "d", "cache_status": "fresh"},
    )
    assert [(i.family, i.status, i.item_key) for i in report.items if i.family == "dpip_trip_key"] == [
        ("dpip_trip_key", "failed", "101_O_2")
    ]
    assert calls["8word"].count("~101_TPC") == 1
    assert len(calls["route"]) == 1
    assert len(calls["3stop"]) == 2
