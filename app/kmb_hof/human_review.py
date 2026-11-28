"""Validated project-local fare decisions, independent of generation consumers."""
from dataclasses import asdict, dataclass, field, replace
from decimal import Decimal, InvalidOperation
import hashlib
import json
import math
import os
from pathlib import Path
import re
import tempfile
from typing import Mapping, Sequence

from .models import (FareDataset, RouteFareList, RouteFareListEntry, RouteSelection,
                     RouteView)
from .fare_data import (_normalized_stop_name, _stop_similarity, bound_class,
                        find_route_fare, resolve_view_fares)


class ReviewError(ValueError):
    """A review file, value or occurrence mapping is invalid."""


@dataclass(frozen=True)
class RouteReview:
    selection: RouteSelection
    fares: Mapping[str, str | None] = field(default_factory=dict)
    source_key: str | None = None
    stop_indices: Mapping[str, int] = field(default_factory=dict)
    note: str = ""
    reference: str = ""
    valid_from: str = ""
    valid_to: str = ""
    workbook_sha256: str | None = None


@dataclass(frozen=True)
class ReviewDocument:
    workbook_sha256: str = ""
    routes: tuple[RouteReview, ...] = ()


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def selection_key(selection: RouteSelection) -> str:
    """Exact route, exported bound and variant; no aliasing/normalization."""
    return _json([selection.route, selection.bound, selection.route_type])


def stop_key(view: RouteView, ordinary_index: int) -> str:
    """Zero-based ordinary occurrence plus original sequence and stop ID."""
    served = [seq for seq in view.sequences if seq.record_kind == "stop"]
    if type(ordinary_index) is not int or not 0 <= ordinary_index < len(served):
        raise ReviewError("Ordinary stop index does not exist")
    seq = served[ordinary_index]
    return "stop:" + _json([ordinary_index, seq.sequence, seq.stop_id])


def entry_key(entry: RouteFareListEntry) -> str:
    """Fingerprint the exact service, ordered stops and original fare strings."""
    return "entry:" + hashlib.sha256(_json(asdict(entry)).encode("utf-8")).hexdigest()


def _text(value: object, label: str) -> None:
    if not isinstance(value, str):
        raise ReviewError(f"{label} must be text")


def _amount(value: object, label: str) -> None:
    if value is None:
        return
    if not isinstance(value, str) or not re.fullmatch(
            r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?", value):
        raise ReviewError(f"{label} must be a finite nonnegative decimal string or null")
    try:
        number = Decimal(value)
    except InvalidOperation as exc:
        raise ReviewError(f"Invalid fare for {label}") from exc
    if not number.is_finite() or number < 0:
        raise ReviewError(f"{label} must be finite and nonnegative")
    native = float(number)
    if not math.isfinite(native) or Decimal(str(native)) != number:
        raise ReviewError(f"{label} cannot be represented exactly by HOF's numeric format")


def _stop_identity(key: object) -> None:
    if not isinstance(key, str) or not key.startswith("stop:"):
        raise ReviewError("Fare target must be full_fare or a canonical stop key")
    try:
        parts = json.loads(key[5:])
    except (ValueError, TypeError) as exc:
        raise ReviewError("Invalid stop occurrence key") from exc
    if (not isinstance(parts, list) or len(parts) != 3
            or type(parts[0]) is not int or parts[0] < 0
            or type(parts[1]) is not int or not isinstance(parts[2], str)
            or not parts[2].strip() or key != "stop:" + _json(parts)):
        raise ReviewError("Invalid canonical stop occurrence key")


def _validate(document: ReviewDocument) -> None:
    if not isinstance(document, ReviewDocument):
        raise ReviewError("Expected ReviewDocument")
    _text(document.workbook_sha256, "workbook_sha256")
    if not isinstance(document.routes, (tuple, list)):
        raise ReviewError("routes must be a sequence")
    seen = set()
    for record in document.routes:
        if not isinstance(record, RouteReview) or not isinstance(record.selection, RouteSelection):
            raise ReviewError("Each route review needs a RouteSelection")
        for name in ("route", "bound", "route_type"):
            _text(getattr(record.selection, name), f"selection.{name}")
        if not record.selection.route.strip():
            raise ReviewError("selection.route must not be blank")
        key = selection_key(record.selection)
        if key in seen:
            raise ReviewError("Duplicate route selection")
        seen.add(key)
        if record.workbook_sha256 is not None:
            _text(record.workbook_sha256, "record.workbook_sha256")
        for name in ("note", "reference", "valid_from", "valid_to"):
            _text(getattr(record, name), name)
        if not isinstance(record.fares, Mapping) or not isinstance(record.stop_indices, Mapping):
            raise ReviewError("fares and stop_indices must be objects")
        for target, value in record.fares.items():
            if target != "full_fare":
                _stop_identity(target)
            _amount(value, str(target))
        if record.source_key is not None and (not isinstance(record.source_key, str)
                or not re.fullmatch(r"entry:[0-9a-f]{64}", record.source_key)):
            raise ReviewError("Invalid source entry fingerprint")
        if record.stop_indices and record.source_key is None:
            raise ReviewError("Stop mappings require an exact source entry")
        for target, index in record.stop_indices.items():
            _stop_identity(target)
            if type(index) is not int or index < 0:
                raise ReviewError("Source indices must be nonnegative integers")
        ordered = sorted((json.loads(key[5:])[0], index)
                         for key, index in record.stop_indices.items())
        if any(left[0] >= right[0] or left[1] >= right[1]
               for left, right in zip(ordered, ordered[1:])):
            raise ReviewError("Source mappings must strictly increase in ordinary-stop order")


def _object(value: object, allowed: set[str], required: set[str], label: str) -> dict:
    if not isinstance(value, dict) or set(value) - allowed or required - set(value):
        raise ReviewError(f"Invalid {label} shape or unknown fields")
    return value


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ReviewError(f"Duplicate JSON field: {key}")
        result[key] = value
    return result


def load_reviews(path: str | Path) -> ReviewDocument:
    """Read schema 1; missing files are empty, corrupt files raise unchanged."""
    path = Path(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_object)
    except FileNotFoundError:
        return ReviewDocument()
    except (OSError, UnicodeError, ValueError) as exc:
        raise ReviewError(f"Cannot load review file {path}: {exc}") from exc
    raw = _object(raw, {"version", "workbook_sha256", "routes"}, {"version", "routes"}, "review document")
    if type(raw["version"]) is not int or raw["version"] != 1:
        raise ReviewError("Unsupported review schema version; expected 1")
    if not isinstance(raw["routes"], list):
        raise ReviewError("routes must be an array")
    records = []
    for item in raw["routes"]:
        item = _object(item, {"selection", "fares", "source_key", "stop_indices", "note", "reference", "valid_from", "valid_to", "workbook_sha256"}, {"selection"}, "route review")
        selection = _object(item["selection"], {"route", "bound", "route_type"}, {"route", "bound", "route_type"}, "selection")
        records.append(RouteReview(**{**item, "selection": RouteSelection(**selection)}))
    document = ReviewDocument(raw.get("workbook_sha256", ""), tuple(records))
    _validate(document)
    return document


def save_reviews(path: str | Path, document: ReviewDocument) -> None:
    """Validate completely, then fsync and atomically replace beside the target."""
    _validate(document)
    path = Path(path)
    if path.exists():
        load_reviews(path)  # Never destroy a corrupt/unsupported review file.
    payload = {"version": 1, "workbook_sha256": document.workbook_sha256,
               "routes": [asdict(record) for record in document.routes]}
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=f".{path.name}.", suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(payload, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except (OSError, TypeError, ValueError) as exc:
        raise ReviewError(f"Cannot save review file {path}: {exc}") from exc
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def review_for_selection(document: ReviewDocument, selection: RouteSelection) -> RouteReview | None:
    """Return only the exact exported selection's record."""
    _validate(document)
    return next((record for record in document.routes if record.selection == selection), None)


def replace_review(document: ReviewDocument, record: RouteReview, workbook_sha256: str) -> ReviewDocument:
    """Reconfirm one selection; retain every other record's prior workbook identity."""
    _validate(document)
    _text(workbook_sha256, "workbook_sha256")
    bound_record = replace(record, workbook_sha256=workbook_sha256)
    records = tuple(bound_record if old.selection == record.selection else replace(
        old, workbook_sha256=(document.workbook_sha256 if old.workbook_sha256 is None else old.workbook_sha256))
        for old in document.routes)
    if not any(old.selection == record.selection for old in document.routes):
        records += (bound_record,)
    result = ReviewDocument(workbook_sha256, records)
    _validate(result)
    return result


@dataclass(frozen=True)
class EffectiveFares:
    """One reviewed result; consumers must check ``applied`` before using it.

    A present ``None`` fare is explicitly unknown and suppresses fallback.
    Omitted terminal keys also suppress fallback, without inventing a fare.
    Occurrence maps are authoritative; pair-key maps include only unambiguous
    ordinary pairs plus legacy control aliases. Provenance uses ``full_fare``
    and canonical ordinary stop keys. ``original_view`` retains pristine context.
    """
    full_fare: str | None
    boarding_fares: Mapping[tuple[str, int], str | None]
    bound: str
    automatic_full_fare: str | None
    automatic_boarding_fares: Mapping[tuple[str, int], str | None]
    automatic_bound: str
    provenance: Mapping[str, str]
    source_key: str | None
    omitted_terminal_keys: frozenset[tuple[str, int]]
    applied: bool
    stale: bool
    warnings: tuple[str, ...]
    review: RouteReview
    workbook_sha256: str
    automatic_source_key: str | None = None
    source_stop_indices: Mapping[str, int] = field(default_factory=dict)
    source_full_fare: str | None = None
    source_boarding_fares: Mapping[tuple[str, int], str | None] = field(default_factory=dict)
    occurrence_fares: Mapping[str, str | None] = field(default_factory=dict)
    automatic_occurrence_fares: Mapping[str, str | None] = field(default_factory=dict)
    source_occurrence_fares: Mapping[str, str | None] = field(default_factory=dict)
    omitted_terminal_occurrences: frozenset[str] = frozenset()
    original_view: RouteView | None = None


def _valid_amount(value: str) -> str | None:
    try:
        _amount(value, "source fare")
    except ReviewError:
        return None
    return value


def _entry_fares(view: RouteView, entry: RouteFareListEntry, indices: Mapping[str, int]
                 ) -> tuple[dict[str, str | None], frozenset[str]]:
    boarding = {}
    omitted = set()
    for ordinal, seq in enumerate(s for s in view.sequences if s.record_kind == "stop"):
        key = stop_key(view, ordinal)
        index = indices.get(key)
        if index is None:
            continue
        if index < len(entry.fares):
            price = _valid_amount(entry.fares[index])
            if price is not None:
                boarding[key] = price
        elif index == len(entry.stop_ids) - 1 and len(entry.fares) == len(entry.stop_ids) - 1:
            omitted.add(key)
    return boarding, frozenset(omitted)


def _projection(view: RouteView, fares, entry=None, indices=None):
    """Legacy pair keys are a projection only when the ordinary identity is unique."""
    served = [s for s in view.sequences if s.record_kind == "stop"]
    pairs = [(s.stop_id, s.sequence) for s in served]
    result = {pair: fares[stop_key(view, i)] for i, pair in enumerate(pairs)
              if pairs.count(pair) == 1 and stop_key(view, i) in fares}
    if served and entry is not None and (indices or {}).get(stop_key(view, 0), 0) > 0 and entry.fares:
        welcome = next((seq for seq in view.sequences if seq.sequence == 0), None)
        price = _valid_amount(entry.fares[0])
        if welcome is not None and price is not None:
            result[(welcome.stop_id, 0)] = price
            if welcome.start:
                result[(welcome.start, 0)] = price
    return result


def _automatic(view: RouteView, government: FareDataset | None, dataset: RouteFareList | None):
    resolution = resolve_view_fares(dataset, view) if dataset is not None else None
    entry = resolution.entry if resolution else None
    bound = view.selection.bound
    if bound_class(bound) == "unknown" and entry is not None:
        bound = entry.bound
    indices = ({stop_key(view, i): index for i, index in enumerate(resolution.stop_indices)}
               if resolution and resolution.stop_indices is not None else {})
    boarding, omitted = _entry_fares(view, entry, indices) if entry else ({}, frozenset())
    route_fare = find_route_fare(government, view.selection.route, bound)
    full = None
    if route_fare is not None and bound_class(bound) != "unknown":
        full = _valid_amount(route_fare.full_fare)
    if full is None and entry is not None and entry.fares:
        full = _valid_amount(entry.fares[0])
    route_seq = {"outbound": 1, "inbound": 2}.get(bound_class(bound))
    served = [seq for seq in view.sequences if seq.record_kind == "stop"]
    terminal = max((seq.sequence for seq in served), default=1)
    if route_fare is not None and route_seq is not None:
        for ordinal, seq in enumerate(served):
            key = stop_key(view, ordinal)
            if key in boarding or key in omitted:
                continue
            fare = next((fare for fare in route_fare.section_fares
                         if (fare.route_seq, fare.on_seq, fare.off_seq) ==
                         (route_seq, seq.sequence, terminal)), None)
            price = _valid_amount(fare.price) if fare is not None else None
            if price is not None:
                boarding[key] = price
    return full, boarding, bound, entry, indices, omitted


def _partial_source_indices(view: RouteView, entry: RouteFareListEntry,
                            dataset: RouteFareList, indices: Mapping[str, int]) -> dict[str, int]:
    """Fill confident ordered matches within a human-selected service only."""
    served = [seq for seq in view.sequences if seq.record_kind == "stop"]
    keys = [stop_key(view, i) for i in range(len(served))]
    result = {i: indices[key] for i, key in enumerate(keys) if key in indices}
    stops = {stop.stop_id: stop for stop in view.stops}
    workbook_ids = {seq.stop_id for seq in served}
    shared = workbook_ids & set(entry.stop_ids)
    # Mirror automatic alignment's adjacent-platform rule: the later equivalent
    # platform owns the fare, unless the workbook identifies an exact platform.
    platforms = []
    for index, sid in enumerate(entry.stop_ids):
        stop = dataset.stop_metadata.get(sid)
        name = ((_normalized_stop_name(stop.name_tc, True), _normalized_stop_name(stop.name_en))
                if stop else None)
        if (platforms and name and any(name) and name == platforms[-1][1]
                and sid not in workbook_ids and entry.stop_ids[platforms[-1][0]] not in workbook_ids):
            platforms.pop()
        platforms.append((index, name))
    scores = {}
    for ordinal, seq in enumerate(served):
        if ordinal in result:
            continue
        left = stops.get(seq.stop_id)
        candidates = []
        for index, _ in platforms:
            sid = entry.stop_ids[index]
            right = dataset.stop_metadata.get(sid)
            score = ((1.0 if seq.stop_id == sid else 0.0) if seq.stop_id in shared else
                     _stop_similarity(left, right) if left and right else 0.0)
            if score >= 0.74:
                candidates.append((score, index))
        scores[ordinal] = candidates
    while scores:
        proposals = []
        for ordinal, candidates in scores.items():
            lower = max((index for pos, index in result.items() if pos < ordinal), default=-1)
            upper = min((index for pos, index in result.items() if pos > ordinal), default=len(entry.stop_ids))
            choices = sorted((score, index) for score, index in candidates if lower < index < upper)
            if choices and (len(choices) == 1 or choices[-1][0] - choices[-2][0] >= 0.08 - 1e-9):
                proposals.append((*choices[-1], ordinal))
        # Accept only anchors required by the best ordered chain. Comparing it
        # with each anchor excluded retains ties without letting one unmatched
        # loop endpoint block an otherwise well-supported run of stops.
        best_scores = {}
        for excluded in (None, *range(len(proposals))):
            totals = []
            for pos, (score, index, _) in enumerate(proposals):
                totals.append(0.0 if pos == excluded else score + max(
                    (totals[prior] for prior in range(pos) if proposals[prior][1] < index), default=0.0))
            best_scores[excluded] = max(totals, default=0.0)
        confident = [proposal for pos, proposal in enumerate(proposals)
                     if best_scores[None] - best_scores[pos] >= 0.08 - 1e-9]
        if not confident:
            break
        for _, index, ordinal in confident:
            result[ordinal] = index
            del scores[ordinal]
    return {keys[ordinal]: index for ordinal, index in result.items()}


def _source_indices(view: RouteView, entry: RouteFareListEntry, dataset: RouteFareList,
                    record: RouteReview) -> dict[str, int]:
    if len(entry.fares) not in (len(entry.stop_ids), len(entry.stop_ids) - 1):
        raise ReviewError("Selected source fare array must contain N or N-1 amounts")
    for price in entry.fares:
        _amount(price, "Selected source fare")
    served = [seq for seq in view.sequences if seq.record_kind == "stop"]
    targets = {stop_key(view, i): i for i in range(len(served))}
    explicit = sorted((targets[key], index) for key, index in record.stop_indices.items())
    if any(index >= len(entry.stop_ids) for _, index in explicit):
        raise ReviewError("Selected source occurrence does not exist")
    if any(left[1] >= right[1] for left, right in zip(explicit, explicit[1:])):
        raise ReviewError("Selected source indices must strictly increase in route order")
    # A selected service is authoritative. Resolve only its ordered stop alignment;
    # do not make it compete with sibling services or require a match for full fare.
    selected_view = replace(view, selection=replace(view.selection, route=entry.route, bound=entry.bound))
    resolution = resolve_view_fares(replace(dataset, entries=(entry,)), selected_view)
    inferred = resolution.stop_indices if resolution else None
    result = dict(record.stop_indices)
    for ordinal, index in enumerate(inferred or ()):
        key = stop_key(view, ordinal)
        if key in result:
            continue
        lower = max((value for pos, value in explicit if pos < ordinal), default=-1)
        upper = min((value for pos, value in explicit if pos > ordinal), default=len(entry.stop_ids))
        # Human anchors override conflicting inferred choices, never the reverse.
        if lower < index < upper:
            result[key] = index
    return _partial_source_indices(view, entry, dataset, result) if len(result) < len(served) else result


def _boundary_index(view: RouteView, boundary) -> int | None:
    served = [seq for seq in view.sequences if seq.record_kind == "stop"]
    if boundary.next_stop_index is not None:
        if type(boundary.next_stop_index) is not int or not 0 <= boundary.next_stop_index < len(served):
            raise ReviewError("Section boundary ordinary-stop target does not exist")
        return boundary.next_stop_index
    matches = [i for i, seq in enumerate(served) if seq.sequence == boundary.next_stop_seq]
    if len(matches) > 1:
        raise ReviewError("Ambiguous section boundary ordinary-stop target")
    return matches[0] if matches else None


def _refresh_boundaries(view: RouteView, fares: Mapping[str, str | None]):
    result = []
    for boundary in view.section_boundaries:
        ordinal = _boundary_index(view, boundary)
        price = fares.get(stop_key(view, ordinal)) if ordinal is not None else None
        result.append(replace(boundary, fare_amount=f"${price}" if price is not None else "N/A"))
    return tuple(result)


def apply_reviews(views: Sequence[RouteView], document: ReviewDocument, workbook_sha256: str,
                  fare_dataset: FareDataset | None, route_fare_list: RouteFareList | None
                  ) -> tuple[RouteView, ...]:
    """Decorate exact selections, applying source decisions then manual amounts.

    Reapplication first restores ``original_view`` and its pristine boundaries.
    No record returns that pristine view; notes and stale records only decorate
    it and never authorize consumers to replace its automatic fares.
    """
    _validate(document)
    _text(workbook_sha256, "workbook_sha256")
    records = {selection_key(record.selection): record for record in document.routes}
    results = []
    for view in views:
        if view.fare_review is not None:
            view = view.fare_review.original_view or replace(view, fare_review=None)
        record = records.get(selection_key(view.selection))
        if record is None:
            results.append(view)
            continue
        warnings = []
        record_hash = document.workbook_sha256 if record.workbook_sha256 is None else record.workbook_sha256
        stale = record_hash != workbook_sha256
        if stale:
            warnings.append("Workbook identity changed; reselect or reconfirm this review")
        entry = None
        if record.source_key is not None:
            entry = next((item for item in route_fare_list.entries if entry_key(item) == record.source_key), None) if route_fare_list else None
            if entry is None:
                stale = True
                warnings.append("Source entry changed or is unavailable; reselect or reconfirm this review")
        applied = not stale and bool(record.fares or record.source_key or record.stop_indices)
        served = [seq for seq in view.sequences if seq.record_kind == "stop"]
        targets = {stop_key(view, i): (seq.stop_id, seq.sequence) for i, seq in enumerate(served)}
        if not stale:
            unknown = ((set(record.fares) - {"full_fare"}) | set(record.stop_indices)) - targets.keys()
            if unknown:
                raise ReviewError("Review targets an ordinary occurrence outside this selection")
        (automatic_full, automatic_boarding, automatic_bound, automatic_entry,
         automatic_indices, automatic_omitted) = _automatic(view, fare_dataset, route_fare_list)
        automatic_source = entry_key(automatic_entry) if automatic_entry is not None else None
        full, boarding, bound = automatic_full, dict(automatic_boarding), automatic_bound
        selected_key = automatic_source
        indices = automatic_indices
        omitted = set(automatic_omitted)
        source_full = (_valid_amount(automatic_entry.fares[0])
                       if automatic_entry is not None and automatic_entry.fares else None)
        source_boarding = (_entry_fares(view, automatic_entry, automatic_indices)[0]
                           if automatic_entry is not None else {})
        origin = "automatic"
        if applied and entry is not None:
            indices = _source_indices(view, entry, route_fare_list, record)
            full = _valid_amount(entry.fares[0]) if entry.fares else None
            boarding, missing = _entry_fares(view, entry, indices)
            omitted = set(missing)
            bound, selected_key = entry.bound, record.source_key
            source_full, source_boarding = full, dict(boarding)
            origin = "source"
        provenance = {"full_fare": origin}
        provenance.update({key: origin for key in targets if key in boarding})
        if applied:
            for key, value in record.fares.items():
                if key == "full_fare":
                    full = value
                else:
                    boarding[key] = value
                    omitted.discard(key)
                provenance[key] = "manual"
        selected_entry = entry if applied and entry is not None else automatic_entry
        effective = EffectiveFares(full, _projection(view, boarding, selected_entry, indices), bound,
            automatic_full, _projection(view, automatic_boarding, automatic_entry, automatic_indices),
            automatic_bound, provenance, selected_key, frozenset(_projection(view, dict.fromkeys(omitted))), applied, stale,
            tuple(warnings), record, record_hash, automatic_source, indices,
            source_full, _projection(view, source_boarding, selected_entry, indices),
            dict(boarding), dict(automatic_boarding), dict(source_boarding), frozenset(omitted), view)
        boundaries = _refresh_boundaries(view, boarding) if applied else view.section_boundaries
        results.append(replace(view, fare_review=effective, section_boundaries=boundaries))
    return tuple(results)


def review_manifest(view: RouteView) -> dict:
    """Return JSON-safe original/effective amounts, decision provenance and context."""
    effective = view.fare_review
    if effective is None:
        return {}
    served = [seq for seq in view.sequences if seq.record_kind == "stop"]
    keys = {(seq.stop_id, seq.sequence): stop_key(view, i) for i, seq in enumerate(served)}
    def encoded(occurrences, fares):
        controls = {"control:" + _json(list(key)): value for key, value in fares.items() if key not in keys}
        return {**controls, **occurrences}
    return {
        "workbook_sha256": effective.workbook_sha256,
        "selection": asdict(view.selection),
        "automatic": {"full_fare": effective.automatic_full_fare,
                      "boarding_fares": encoded(effective.automatic_occurrence_fares, effective.automatic_boarding_fares),
                      "bound": effective.automatic_bound, "source_key": effective.automatic_source_key},
        "source": {"full_fare": effective.source_full_fare,
                   "boarding_fares": encoded(effective.source_occurrence_fares, effective.source_boarding_fares),
                   "source_key": effective.source_key, "stop_indices": dict(effective.source_stop_indices)},
        "effective": {"full_fare": effective.full_fare,
                      "boarding_fares": encoded(effective.occurrence_fares, effective.boarding_fares), "bound": effective.bound},
        "provenance": dict(effective.provenance),
        "omitted_terminal_keys": sorted(effective.omitted_terminal_occurrences),
        "applied": effective.applied, "stale": effective.stale,
        "warnings": list(effective.warnings), "review": asdict(effective.review),
    }
