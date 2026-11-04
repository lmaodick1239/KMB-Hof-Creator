"""Collect asset ownership before executing a bounded set of independent jobs."""

import shutil
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable, Hashable

from .models import GenerationItemResult, RouteSelection


@dataclass(frozen=True)
class AssetJob:
    family: str
    item_key: str
    inputs: Hashable
    paths: tuple[Path, ...]
    selection: RouteSelection
    render: Callable[[], list[GenerationItemResult]]


class AssetJobs:
    def __init__(self):
        self.jobs: list[AssetJob] = []

    def add(self, job: AssetJob) -> None:
        self.jobs.append(job)

    def run(self, progress=None) -> list[GenerationItemResult]:
        owners = {}
        for index, job in enumerate(self.jobs):
            for path in job.paths:
                owners.setdefault(str(path).casefold(), []).append(index)
        blocked = set()
        for indices in owners.values():
            if len({(self.jobs[i].family, self.jobs[i].inputs, self.jobs[i].paths) for i in indices}) > 1:
                blocked.update(indices)

        groups = {}
        results = {}
        for index, job in enumerate(self.jobs):
            if index in blocked:
                results[index] = [GenerationItemResult(
                    job.family, job.item_key, "failed", job.paths,
                    ("Asset path conflict: different generation inputs claim the same output; nothing was rendered",),
                    job.selection,
                )]
            else:
                groups.setdefault((job.family, job.inputs, len(job.paths)), []).append(index)

        def render(indices):
            job = self.jobs[indices[0]]
            try:
                return job.render()
            except Exception as exc:
                key = job.item_key.split(":", 1)[0] if job.family in {"led8", "led6"} else job.item_key
                return [GenerationItemResult(job.family, key, "failed", job.paths, (f"Asset generation failed: {exc}",))]

        def collect(indices, generated):
            source = self.jobs[indices[0]]
            for index in indices:
                job = self.jobs[index]
                mapping = dict(zip(source.paths, job.paths))
                copies = {}
                for src, dst in mapping.items():
                    if src == dst or not src.is_file():
                        continue
                    try:
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(src, dst)
                    except OSError as exc:
                        copies[dst] = f"Shared asset copy failed: {exc}"
                outcomes = []
                for item in generated:
                    paths = tuple(mapping.get(path, path) for path in item.output_paths)
                    errors = tuple(copies[path] for path in paths if path in copies)
                    item_key = item.item_key
                    if item_key == source.item_key:
                        item_key = job.item_key
                    elif job.family in {"led8", "led6"} and item_key == source.item_key.split(":", 1)[0]:
                        item_key = job.item_key.split(":", 1)[0]
                    outcomes.append(replace(
                        item, selection=job.selection,
                        item_key=item_key,
                        output_paths=paths,
                        status="failed" if errors else item.status,
                        warnings=item.warnings + errors,
                    ))
                results[index] = outcomes

        pending_groups = iter(groups.values())
        completed = 0
        total = len(groups) + len(blocked)
        if progress is not None:
            progress(0, total)
        for _ in sorted(blocked):
            completed += 1
            if progress is not None:
                progress(completed, total)
        # Only active jobs hold images or decoded clips; never enqueue the whole project.
        with ThreadPoolExecutor(max_workers=2, thread_name_prefix="hof-assets") as pool:
            pending = {}
            for _ in range(2):
                indices = next(pending_groups, None)
                if indices is not None:
                    pending[pool.submit(render, indices)] = indices
            while pending:
                finished, _ = wait(pending, return_when=FIRST_COMPLETED)
                for future in finished:
                    indices = pending.pop(future)
                    collect(indices, future.result())
                    completed += 1
                    if progress is not None:
                        progress(completed, total)
                for _ in range(2 - len(pending)):
                    indices = next(pending_groups, None)
                    if indices is not None:
                        pending[pool.submit(render, indices)] = indices
        return [item for index in range(len(self.jobs)) for item in results.get(index, ())]
