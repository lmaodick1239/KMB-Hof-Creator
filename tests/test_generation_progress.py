"""Progress follows completed generation work through manifest publication."""

from dataclasses import replace

import pytest

from app.gui.workers import GenerationMultiWorker, GenerationWorker
from app.kmb_hof.generation import run_generation, run_generation_multi
from app.kmb_hof.models import (
    FareDataset, GenerationOptions, RouteSelection, RouteView, SequenceRecord, StopRecord,
)


@pytest.mark.parametrize("multi", [False, True])
@pytest.mark.parametrize("families", [frozenset(), frozenset({
    "audio", "led8", "led6", "dpip_8word", "dpip_3stop", "dpip_5stop",
    "dpip_long_route", "dpip_long_color", "dpip_long_dot", "dpip_long_stop_list", "hof",
})])
def test_generation_reports_completed_work(tmp_path, multi, families):
    view = RouteView(selection=RouteSelection(route="101", bound="O", route_type="1"), stops=())
    options = GenerationOptions(
        display_system="Hanover", families=families,
        audio_root=tmp_path / "audio", asset_root=tmp_path / "assets", project_root=tmp_path,
    )
    updates = []

    def progress(current, total, message):
        updates.append((current, total, message))
        if current == total:
            assert (tmp_path / "manifest.json").is_file()
        else:
            assert not (tmp_path / "manifest.json").exists()

    generate = run_generation_multi if multi else run_generation
    views = (view, replace(view, selection=replace(view.selection, bound="I")))
    report = generate(views if multi else view, FareDataset(), options, {}, progress_callback=progress)

    assert report.manifest_path.is_file()
    assert updates[0][0] == 0
    assert len(updates) >= len(families) + 5
    totals = {total for _, total, _ in updates}
    assert len(totals) == 1
    total = totals.pop()
    values = [current for current, _, _ in updates]
    assert values == sorted(values)
    assert len(set(values)) == len(values)
    assert updates[-1][0] == total
    if families:
        assert any("audio" in message.lower() for _, _, message in updates)
        assert any("led8" in message.lower() for _, _, message in updates)


@pytest.mark.parametrize("multi,build_hof", [(False, False), (False, True), (True, False)])
def test_worker_forwards_live_progress_and_finishes_at_maximum(tmp_path, multi, build_hof):
    view = RouteView(selection=RouteSelection(route="101", bound="O", route_type="1"), stops=())
    options = GenerationOptions(
        display_system="Hanover", families=frozenset({"audio"}),
        audio_root=tmp_path / "audio", asset_root=tmp_path / "assets", project_root=tmp_path,
    )
    if multi:
        worker = GenerationMultiWorker((view,), FareDataset(), options, {})
    else:
        worker = GenerationWorker(view, FareDataset(), options, {}, build_hof=build_hof)
    updates, results, errors = [], [], []
    worker.signals.progress.connect(lambda *args: updates.append(args))
    worker.signals.finished.connect(results.append)
    worker.signals.error.connect(errors.append)

    worker.run()

    assert not errors
    assert len(results) == 1
    assert len(updates) > 3
    assert any("audio" in message.lower() for _, _, message in updates)
    assert updates[-1][0] == updates[-1][1]
    fractions = [current / total for current, total, _ in updates if total]
    assert fractions == sorted(fractions)


@pytest.mark.parametrize("multi", [False, True])
def test_progress_advances_between_audio_items(tmp_path, monkeypatch, multi):
    from app.kmb_hof import generation
    from app.kmb_hof.audio import AudioAssemblyResult

    view = RouteView(
        selection=RouteSelection(route="101", bound="O", route_type="1"),
        stops=tuple(StopRecord(stop_id=f"S{i}", name_tc=f"Stop {i}", autoskip=True) for i in (1, 2)),
        sequences=tuple(SequenceRecord(route="101", bound="O", route_type="1", sequence=i,
                                       stop_id=f"S{i}", record_kind="stop") for i in (1, 2)),
    )
    options = GenerationOptions(
        display_system="Hanover", families=frozenset({"audio"}),
        audio_root=tmp_path / "audio", asset_root=tmp_path / "assets", project_root=tmp_path,
    )
    updates, before_items = [], []

    def assemble(**kwargs):
        before_items.append(updates[-1][0])
        target = kwargs["target_path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"audio")
        return AudioAssemblyResult(target, "complete", 0, 0, 0)

    monkeypatch.setattr(generation, "assemble_audio", assemble)
    generate = run_generation_multi if multi else run_generation
    generate((view,) if multi else view, FareDataset(), options, {},
             progress_callback=lambda *args: updates.append(args))

    assert len(before_items) == 2
    assert before_items[1] > before_items[0]
    assert before_items[1] < updates[-1][1]
    assert all(left[0] <= right[0] for left, right in zip(updates, updates[1:]))
