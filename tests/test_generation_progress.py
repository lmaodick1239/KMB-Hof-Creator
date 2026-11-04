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
        if total and current == total:
            assert (tmp_path / "manifest.json").is_file()
        else:
            assert not (tmp_path / "manifest.json").exists()

    generate = run_generation_multi if multi else run_generation
    views = (view, replace(view, selection=replace(view.selection, bound="I")))
    report = generate(views if multi else view, FareDataset(), options, {}, progress_callback=progress)

    assert report.manifest_path.is_file()
    assert updates[0][0] == 0
    assert len(updates) >= len(families) + 5
    totals = {total for _, total, _ in updates if total}
    assert len(totals) == 1
    total = totals.pop()
    assert all(current == 0 for current, total, _ in updates if not total)
    values = [current for current, total, _ in updates if total]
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
    assert len({total for _, total, _ in updates if total}) == 1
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

    # These jobs have identical audio inputs and share one rendered result.
    assert len(before_items) == 1
    assert before_items[0] < updates[-1][1]
    assert any("Generating assets" in message for _, _, message in updates)
    assert all(left[0] <= right[0] for left, right in zip(updates, updates[1:]))


@pytest.mark.parametrize("multi", [False, True])
def test_progress_counts_completed_unique_jobs_before_finalization(tmp_path, monkeypatch, multi):
    from app.kmb_hof import generation
    from app.kmb_hof.audio import AudioAssemblyResult

    stops = tuple(StopRecord(f"S{i}", name_en=f"STOP {i}", audio_tc=f"clip{i}.wav", autoskip=True) for i in range(6))
    view = RouteView(RouteSelection("101", "O", "1"), stops,
                     tuple(SequenceRecord("101", "O", "1", i, stop.stop_id) for i, stop in enumerate(stops, 1)))
    settings = GenerationOptions("Hanover", frozenset({"audio"}), tmp_path, tmp_path, tmp_path)
    updates, completed = [], []

    def render(**kwargs):
        # Queuing families must not advance the bar before any job completes.
        if not completed:
            assert not any(current > 0 for current, _, _ in updates)
        target = kwargs["target_path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"audio")
        completed.append(target)
        return AudioAssemblyResult(target, "complete", 0, 0, 0)

    def progress(current, total, message):
        updates.append((current, total, message))
        if total and current == total:
            assert (tmp_path / "manifest.json").is_file()

    monkeypatch.setattr(generation, "assemble_audio", render)
    if multi:
        other = replace(view, selection=replace(view.selection, route="102"))
        generation.run_generation_multi((view, other), FareDataset(), settings, {}, progress_callback=progress)
    else:
        generation.run_generation(view, FareDataset(), settings, {}, progress_callback=progress)

    assert len(completed) == 6
    rendering = [(current, total) for current, total, message in updates if "Generating assets" in message and current > 0]
    assert [current for current, _ in rendering] == [1, 2, 3, 4, 5, 6]
    expected_total = 11 if multi else 9
    assert {total for _, total in rendering} == {expected_total}
    assert updates[-1][:2] == (expected_total, expected_total)
    assert {total for _, total, _ in updates if total} == {expected_total}


def test_asset_queue_progress_counts_conflicts_and_zero_jobs(tmp_path):
    from app.kmb_hof.asset_jobs import AssetJob, AssetJobs

    empty_updates = []
    assert AssetJobs().run(lambda *args: empty_updates.append(args)) == []
    assert empty_updates == [(0, 0)]

    jobs = AssetJobs()
    for value in ("first", "second"):
        jobs.add(AssetJob("audio", value, value, (tmp_path / "same.wav",),
                          RouteSelection("101", "O", "1"), lambda: pytest.fail("Conflicting job rendered")))
    updates = []
    results = jobs.run(lambda *args: updates.append(args))
    assert [item.status for item in results] == ["failed", "failed"]
    assert updates == [(0, 2), (1, 2), (2, 2)]
