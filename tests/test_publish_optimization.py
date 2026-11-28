"""Publication avoids redundant writes while retaining atomic failure behavior."""

import errno
import os
import shutil
from pathlib import Path

import pytest

from app.kmb_hof.generation import _publish_valid_items
from app.kmb_hof.models import GenerationItemResult, RouteSelection


def staged(tmp_path):
    staging = tmp_path / "stage"
    source = staging / "sound" / "clip.wav"
    source.parent.mkdir(parents=True)
    source.write_bytes(b"new complete sound")
    project = tmp_path / "project"
    target = project / "sound" / "clip.wav"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"old sound")
    return staging, source, project, target


def test_same_filesystem_publication_moves_once_for_shared_results(tmp_path, monkeypatch):
    staging, source, project, target = staged(tmp_path)
    first = GenerationItemResult("audio", "S1", "complete", (source,), (), RouteSelection("30", "O", "1"))
    second = GenerationItemResult("audio", "S1", "complete", (source,), (), RouteSelection("30", "I", "1"))

    def no_copy(*args, **kwargs):
        raise AssertionError("same-filesystem publication must not copy file contents")

    monkeypatch.setattr(shutil, "copy2", no_copy)
    results = _publish_valid_items(staging, project, [first, second])
    assert target.read_bytes() == b"new complete sound"
    assert not source.exists()
    assert all(item.status == "complete" and item.output_paths == (target,) for item in results)
    assert [item.selection.bound for item in results] == ["O", "I"]


def test_cross_device_publication_copies_then_atomically_replaces(tmp_path, monkeypatch):
    staging, source, project, target = staged(tmp_path)
    original = os.replace
    destinations = []

    def replace(src, dst):
        destinations.append(Path(dst))
        if Path(src) == source:
            raise OSError(errno.EXDEV, "Cross-device link")
        assert target.read_bytes() == b"old sound"
        return original(src, dst)

    monkeypatch.setattr(os, "replace", replace)
    (result,) = _publish_valid_items(staging, project, [GenerationItemResult("audio", "S1", "complete", (source,), ())])
    assert result.status == "complete"
    assert result.output_paths == (target,)
    assert target.read_bytes() == b"new complete sound"
    assert destinations == [target, target]
    assert list(target.parent.glob("*.tmp")) == []


def test_cross_device_partial_copy_failure_preserves_previous_output(tmp_path, monkeypatch):
    staging, source, project, target = staged(tmp_path)

    def cross_device(src, dst):
        raise OSError(errno.EXDEV, "Cross-device link")

    def interrupted_copy(src, dst):
        Path(dst).write_bytes(b"partial")
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", cross_device)
    monkeypatch.setattr(shutil, "copy2", interrupted_copy)
    (result,) = _publish_valid_items(staging, project, [GenerationItemResult("audio", "S1", "complete", (source,), ())])
    assert result.status == "failed" and result.output_paths == ()
    assert "disk full" in result.warnings[0]
    assert target.read_bytes() == b"old sound"
    assert source.read_bytes() == b"new complete sound"
    assert list(target.parent.glob("*.tmp")) == []


@pytest.mark.parametrize("cross_device", [False, True])
def test_failed_publication_preserves_previous_target_and_cleans_temporary(tmp_path, monkeypatch, cross_device):
    staging, source, project, target = staged(tmp_path)

    def replace(src, dst):
        if cross_device and Path(src) == source:
            raise OSError(errno.EXDEV, "Cross-device link")
        raise PermissionError("destination is locked")

    monkeypatch.setattr(os, "replace", replace)
    first = GenerationItemResult("audio", "S1", "complete", (source,), ())
    results = _publish_valid_items(staging, project, [first, first])
    assert target.read_bytes() == b"old sound"
    assert source.read_bytes() == b"new complete sound"
    assert all(item.status == "failed" and item.output_paths == () for item in results)
    assert all("destination is locked" in item.warnings[0] for item in results)
    assert list(target.parent.glob("*.tmp")) == []
