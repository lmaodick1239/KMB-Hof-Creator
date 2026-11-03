"""Public route, full-fare, and section-fare data retrieval and resolution."""

import hashlib
import json
import re
from difflib import SequenceMatcher
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal, Mapping, Sequence
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

from .models import FareDataset, FareRecord, RouteFareList, RouteFareListEntry, RouteFareRecord, RouteView, TerminusRecord, SequenceRecord, StopRecord


DEFAULT_JSON_BUS_URL = "https://static.data.gov.hk/td/routes-fares-geojson/JSON_BUS.json"
DEFAULT_ROUTE_FARE_LIST_URL = "https://github.com/hkbus/hk-bus-crawling/raw/refs/heads/gh-pages/routeFareList.json"
FETCH_TIMEOUT_SECONDS = 30


def bound_class(bound: str) -> Literal["outbound", "inbound", "unknown"]:
    if bound in ("Y", "O", "1"):
        return "outbound"
    if bound in ("Z", "I", "2"):
        return "inbound"
    return "unknown"


def terminus_bound(terminus: TerminusRecord) -> str:
    """The bound a terminus belongs to: its ``bound`` field, else the legacy code suffix."""
    return terminus.bound or terminus.code.rpartition("-")[2]


def terminus_owned_by(terminus: TerminusRecord, view: RouteView) -> bool:
    """True when the terminus bound (else its code suffix) is the view's bound or an alias of it."""
    view_bound = view.selection.bound
    if terminus.bound:
        if terminus.bound == view_bound:
            return True
    elif terminus.code.endswith(f"-{view_bound}"):
        return True
    known = bound_class(view_bound)
    return known != "unknown" and bound_class(terminus_bound(terminus)) == known


@dataclass(frozen=True)
class CacheEntry:
    """Cached raw bytes with metadata."""
    url: str
    timestamp: str
    sha256: str
    raw_bytes: bytes


class FareDataError(Exception):
    """Raised when fare data cannot be fetched or validated."""
    pass


def _clean_tc(text: str) -> str:
    """Strip parenthesis and whitespace for normalized Chinese name matching."""
    return text.replace("(", "").replace(")", "").replace("（", "").replace("）", "").replace(" ", "").strip()


DEFAULT_KMB_STOP_URL = "https://data.etabus.gov.hk/v1/transport/kmb/stop"


def _normalize_stop_metadata(raw_bytes: bytes) -> dict[str, StopRecord]:
    data = json.loads(raw_bytes)
    rows = data.get("data") if isinstance(data, dict) else None
    if not isinstance(rows, list) or not rows:
        raise FareDataError("Official stop metadata must contain a nonempty data array")
    stops = {}
    for row in rows:
        if (not isinstance(row, dict) or not isinstance(row.get("stop"), str)
                or not row["stop"] or not isinstance(row.get("name_en"), str)
                or not isinstance(row.get("name_tc"), str)
                or not (row["name_en"].strip() or row["name_tc"].strip())):
            raise FareDataError("Malformed official stop metadata")
        stop = StopRecord(row["stop"], name_tc=row["name_tc"], name_en=row["name_en"])
        if stop.stop_id in stops and stops[stop.stop_id] != stop:
            raise FareDataError("Conflicting official stop metadata")
        stops[stop.stop_id] = stop
    return stops


def fetch_stop_metadata(
    url: str = DEFAULT_KMB_STOP_URL,
    timeout: int = FETCH_TIMEOUT_SECONDS,
    cache_dir: Path | None = None,
) -> dict[str, StopRecord]:
    """Fetch official bilingual stop names, falling back to validated cached bytes."""
    cache_dir = cache_dir if cache_dir is not None else Path.home() / ".cache" / "kmb-hof-creator"
    cache_path = _get_cache_path(cache_dir, url)
    try:
        raw_bytes = _fetch_url(url, timeout)
        result = _normalize_stop_metadata(raw_bytes)
        try:
            _write_cache(cache_path, url, hashlib.sha256(raw_bytes).hexdigest(), raw_bytes)
        except OSError:
            pass  # Read-only cache must not discard successfully validated public data.
        return result
    except (OSError, ValueError, FareDataError) as error:
        try:
            return _normalize_stop_metadata(_read_cache(cache_path, url).raw_bytes)
        except (OSError, ValueError, FareDataError):
            raise FareDataError(f"Unable to fetch official stop metadata: {error}") from error


def fetch_route_fare_list(
    url: str = DEFAULT_ROUTE_FARE_LIST_URL,
    timeout: int = FETCH_TIMEOUT_SECONDS,
    cache_dir: Path | None = None,
) -> RouteFareList:
    """Load supplemental fares and optional official names; metadata outages are safe."""
    result = _fetch_route_fare_list(url, timeout, cache_dir)
    try:
        return replace(result, stop_metadata=fetch_stop_metadata(timeout=timeout, cache_dir=cache_dir))
    except FareDataError:
        return result


def _fetch_route_fare_list(
    url: str = DEFAULT_ROUTE_FARE_LIST_URL,
    timeout: int = FETCH_TIMEOUT_SECONDS,
    cache_dir: Path | None = None,
) -> RouteFareList:
    """Fetch and normalize the supplemental routeFareList feed."""
    cache_path = _get_cache_path(cache_dir, url) if cache_dir else None
    try:
        raw_bytes = _fetch_url(url, timeout)
        sha256_hash = hashlib.sha256(raw_bytes).hexdigest()
        data = json.loads(raw_bytes)
        result = _normalize_route_fare_list(data, url)
        if cache_path:
            _write_cache(cache_path, url, sha256_hash, raw_bytes)
        return result
    except (URLError, HTTPError, json.JSONDecodeError, UnicodeDecodeError, FareDataError) as error:
        if cache_path and cache_path.exists():
            try:
                cache_entry = _read_cache(cache_path, url)
                return _normalize_route_fare_list(json.loads(cache_entry.raw_bytes), url)
            except Exception:
                pass
        raise FareDataError(f"Unable to fetch route fare list: {error}") from error


def _normalize_route_fare_list(data: Any, source_url: str) -> RouteFareList:
    if not isinstance(data, dict):
        raise FareDataError("Top-level routeFareList JSON must be an object")
    route_list = data.get("routeList")
    if not isinstance(route_list, dict):
        raise FareDataError("'routeList' must be an object")

    entries = []
    for label, entry in route_list.items():
        if not isinstance(entry, dict):
            raise FareDataError(f"Route entry {label!r} must be an object")
        companies = entry.get("co")
        if isinstance(companies, list) and "kmb" not in companies:
            continue
        try:
            route = entry["route"]
            bounds = entry["bound"]
            origins = entry["orig"]
            destinations = entry["dest"]
            stops = entry["stops"]
            fares = entry.get("fares")
            if fares is None:
                fares = []
            if not isinstance(route, (str, int)) or not isinstance(bounds, dict):
                raise TypeError("invalid route or bound")
            if not all(isinstance(value, dict) for value in (origins, destinations, stops)):
                raise TypeError("orig, dest, and stops must be objects")

            operator = "kmb" if ("kmb" in bounds and "kmb" in stops) else None
            if not operator and isinstance(companies, list):
                for co in companies:
                    if co in bounds and co in stops:
                        operator = co
                        break
            if not operator:
                continue

            bound = bounds[operator]
            stop_ids = stops[operator]
            origin = origins.get("en", "")
            destination = destinations.get("en", "")
            origin_tc = origins.get("zh", "")
            destination_tc = destinations.get("zh", "")
            if not isinstance(bound, str) or not isinstance(origin, str) or not isinstance(destination, str):
                raise TypeError("bound and English termini must be strings")
            if not isinstance(stop_ids, list) or not all(isinstance(stop, (str, int)) for stop in stop_ids):
                raise TypeError("operator stops must be a list")
            if not isinstance(fares, list) or not all(isinstance(fare, (str, int, float)) and not isinstance(fare, bool) for fare in fares):
                raise TypeError("fares must be a list of strings or numbers")
            entries.append(RouteFareListEntry(
                route=str(route), bound=bound, origin=origin, destination=destination,
                operator=operator, stop_ids=tuple(map(str, stop_ids)),
                fares=tuple(map(str, fares)),
                origin_tc=str(origin_tc),
                destination_tc=str(destination_tc),
            ))
        except (KeyError, TypeError) as error:
            raise FareDataError(f"Malformed route entry {label!r}: {error}") from error
    return RouteFareList(tuple(entries), source_url)


def find_route_fare_list_entry(
    dataset: RouteFareList,
    route: str,
    bound: str,
    origin: str = "",
    destination: str = "",
    operator: str = "kmb",
    stop_ids: tuple[str, ...] = (),
) -> RouteFareListEntry | None:
    direction = bound_class(bound)
    clean_b = _clean_tc(bound)

    # 1. Exact match (matches test fixtures where stop_ids are in the same namespace)
    matches = [entry for entry in dataset.entries if (
        entry.route == route and (not operator or entry.operator == operator)
        and (
            entry.bound == bound
            or (direction != "unknown" and bound_class(entry.bound) == direction)
            or (direction == "unknown" and stop_ids and entry.stop_ids == stop_ids)
            or (clean_b and entry.destination_tc and _clean_tc(entry.destination_tc) == clean_b)
        )
        and (not origin or entry.origin == origin)
        and (not destination or entry.destination == destination)
        and (not stop_ids or entry.stop_ids == stop_ids)
    )]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        return None

    # 2. If no match and stop_ids are provided, check if stop_ids are in a different namespace
    # (e.g. workbook 10-char IDs vs crawler 16-hex IDs where no stop_id ever matches)
    if not matches:
        all_entry_stops = {s for e in dataset.entries if e.route == route for s in e.stop_ids}
        same_id_space = bool(stop_ids and all_entry_stops and (set(stop_ids) & all_entry_stops))
        if not same_id_space:
            matches = [entry for entry in dataset.entries if (
                entry.route == route and (not operator or entry.operator == operator)
                and (
                    entry.bound == bound
                    or (direction != "unknown" and bound_class(entry.bound) == direction)
                    or (clean_b and entry.destination_tc and _clean_tc(entry.destination_tc) == clean_b)
                )
                and (not origin or entry.origin == origin or (clean_b and entry.destination_tc and _clean_tc(entry.destination_tc) == clean_b))
                and (not destination or entry.destination == destination or (clean_b and entry.destination_tc and _clean_tc(entry.destination_tc) == clean_b))
            )]
            if len(matches) == 1:
                return matches[0]
            if len(matches) > 1 and stop_ids:
                count_matches = [m for m in matches if len(m.fares) in (len(stop_ids), len(stop_ids) - 1)]
                if len(count_matches) == 1:
                    return count_matches[0]
                return None

    return matches[0] if len(matches) == 1 else None


def fetch_json_bus(
    url: str = DEFAULT_JSON_BUS_URL,
    timeout: int = FETCH_TIMEOUT_SECONDS,
    cache_dir: Path | None = None,
) -> FareDataset:
    """
    Fetch JSON_BUS GeoJSON over HTTPS, validate, normalize, and cache.

    Args:
        url: The JSON_BUS.json URL (default: approved gov.hk URL)
        timeout: Bounded timeout in seconds
        cache_dir: Optional cache directory for last-known-good bytes

    Returns:
        FareDataset with route/full-fare records and cache metadata

    Raises:
        FareDataError: On fetch failure, validation failure, or corrupt cache
    """
    cache_path = _get_cache_path(cache_dir, url) if cache_dir else None

    # Attempt fresh fetch
    try:
        raw_bytes = _fetch_url(url, timeout)
        sha256_hash = hashlib.sha256(raw_bytes).hexdigest()

        # Validate and parse
        data = _validate_geojson(raw_bytes)
        routes = _normalize_geojson_features(data)

        # Cache successful fetch
        if cache_path:
            _write_cache(cache_path, url, sha256_hash, raw_bytes)

        from datetime import datetime, timezone
        timestamp = datetime.now(timezone.utc).isoformat()

        return FareDataset(
            routes=routes,
            source_url=url,
            source_sha256=sha256_hash,
            cache_status="fresh"
        )

    except (URLError, HTTPError, FareDataError) as fetch_error:
        # Try cache fallback
        if cache_path and cache_path.exists():
            try:
                cache_entry = _read_cache(cache_path, url)
                data = _validate_geojson(cache_entry.raw_bytes)
                routes = _normalize_geojson_features(data)

                return FareDataset(
                    routes=routes,
                    source_url=cache_entry.url,
                    source_sha256=cache_entry.sha256,
                    cache_status="fallback"
                )
            except FareDataError as cache_error:
                raise FareDataError(
                    f"Fetch failed and cache invalid: {fetch_error}; {cache_error}"
                ) from cache_error

        # No cache available
        raise FareDataError(f"Fetch failed and no cache available: {fetch_error}") from fetch_error


def parse_section_fares(fare_records: list[dict[str, Any]]) -> tuple[FareRecord, ...]:
    """
    Parse explicit section-fare records using the FARE contract.

    Args:
        fare_records: List of dicts with ROUTE_ID, ROUTE_SEQ, DAY_CODE,
                     ON_SEQ, OFF_SEQ, PRICE, LAST_UPDATE_DATE keys

    Returns:
        Tuple of validated FareRecord instances

    Raises:
        FareDataError: On missing required keys or invalid types
    """
    required_keys = {"ROUTE_ID", "ROUTE_SEQ", "DAY_CODE", "ON_SEQ", "OFF_SEQ", "PRICE"}
    results: list[FareRecord] = []

    for idx, record in enumerate(fare_records):
        missing = required_keys - set(record.keys())
        if missing:
            raise FareDataError(
                f"Section fare record {idx} missing required keys: {missing}"
            )

        try:
            # Normalize ROUTE_ID to string
            route_id = str(record["ROUTE_ID"])
            if isinstance(record["ROUTE_ID"], float) and record["ROUTE_ID"] == int(record["ROUTE_ID"]):
                route_id = str(int(record["ROUTE_ID"]))

            # Normalize PRICE to string
            price = str(record["PRICE"])
            if isinstance(record["PRICE"], (int, float)):
                price = str(record["PRICE"])

            fare = FareRecord(
                route_id=route_id,
                route_seq=int(record["ROUTE_SEQ"]),
                day_code=int(record["DAY_CODE"]),
                on_seq=int(record["ON_SEQ"]),
                off_seq=int(record["OFF_SEQ"]),
                price=price,
                last_update_date=record.get("LAST_UPDATE_DATE", "")
            )
            results.append(fare)

        except (ValueError, TypeError) as e:
            raise FareDataError(
                f"Section fare record {idx} has invalid types: {e}"
            ) from e

    return tuple(results)


@dataclass(frozen=True)
class SectionFareConflict:
    """Represents a section fare conflict with multiple candidate records."""
    route_id: str
    route_seq: int
    on_seq: int
    off_seq: int
    candidates: tuple[FareRecord, ...]

    def describe(self) -> str:
        """Describe the conflict with candidate details."""
        prices = ", ".join(f"{fare.price} (DAY_CODE={fare.day_code})" for fare in self.candidates)
        return (
            f"Route {self.route_id} seq {self.route_seq}, "
            f"section ({self.on_seq}, {self.off_seq}): "
            f"{len(self.candidates)} conflicting prices: {prices}"
        )


def validate_section_fares(
    section_fares: tuple[FareRecord, ...]
) -> tuple[SectionFareConflict, ...]:
    """
    Validate section fare records and detect conflicts.

    Groups FARE records by (route_id, route_seq, on_seq, off_seq) and detects
    conflicts where multiple records with different prices or day_codes exist
    for the same exact section.

    Args:
        section_fares: Tuple of section fare records to validate

    Returns:
        Tuple of SectionFareConflict for each conflicting group

    Note:
        Returns empty tuple if no conflicts found. Conflicts occur when
        multiple records exist for the same exact key with different
        day_code or price values.
    """
    # Group by exact section key
    groups: dict[tuple[str, int, int, int], list[FareRecord]] = {}
    for fare in section_fares:
        key = (fare.route_id, fare.route_seq, fare.on_seq, fare.off_seq)
        groups.setdefault(key, []).append(fare)

    # Find conflicts (multiple records with different day_code/price)
    conflicts: list[SectionFareConflict] = []
    for (route_id, route_seq, on_seq, off_seq), fare_list in groups.items():
        if len(fare_list) > 1:
            # Check if they're truly conflicting (different day_code or price)
            unique_pairs = {(fare.day_code, fare.price) for fare in fare_list}
            if len(unique_pairs) > 1:
                conflicts.append(SectionFareConflict(
                    route_id=route_id,
                    route_seq=route_seq,
                    on_seq=on_seq,
                    off_seq=off_seq,
                    candidates=tuple(fare_list)
                ))

    return tuple(conflicts)


def resolve_route_fares(
    fare_dataset: FareDataset,
    section_fares: tuple[FareRecord, ...] | None = None
) -> tuple[RouteFareRecord, ...]:
    """
    Resolve section fares for routes with explicit matching.

    Args:
        fare_dataset: Dataset with route/full-fare records from GeoJSON
        section_fares: Optional explicit section-fare records to match

    Returns:
        Tuple of RouteFareRecord with matched section_fares populated

    Note:
        Returns unresolved (empty section_fares) when no matching record exists.
        Never derives section fares from fullFare.
        Retains all section fare records including conflicts for downstream
        detection by generation code.
    """
    # Build section fare index by (route_id, route_seq)
    section_index: dict[tuple[str, int], list[FareRecord]] = {}
    if section_fares:
        for fare in section_fares:
            key = (fare.route_id, fare.route_seq)
            section_index.setdefault(key, []).append(fare)

    # Match section fares to routes
    results: list[RouteFareRecord] = []
    for route in fare_dataset.routes:
        key = (route.route_id, route.route_seq)
        matched_fares = tuple(section_index.get(key, []))

        # Return route with matched section fares (or empty tuple if unresolved)
        results.append(RouteFareRecord(
            route_id=route.route_id,
            company_code=route.company_code,
            route_name_en=route.route_name_en,
            full_fare=route.full_fare,
            route_seq=route.route_seq,
            last_update_date=route.last_update_date,
            section_fares=matched_fares
        ))

    return tuple(results)


def find_route_fare(
    fare_dataset: FareDataset | None,
    route_id: str,
    bound: str = "",
) -> RouteFareRecord | None:
    """
    Find a route fare using legacy or government identifiers.

    When bound is provided, attempts to match by:
    1. Composite key {route_id}-{bound}
    2. Unique route record with route_id and route_seq derived from bound (Y/O=1, Z/I=2)
    3. Legacy single-record fallback: only when entire dataset has exactly one record

    When NO bound provided:
    4. Exact route_id match when exactly one record exists for route_id
    5. Single match starting with {route_id}- (disambiguation)

    Returns None when:
    - Bound provided but requested route_seq not found in multi-record dataset
    - Multiple records exist for the same route_id and route_seq (ambiguous)
    """
    if fare_dataset is None:
        return None

    # Try composite key with bound
    composite = f"{route_id}-{bound}" if bound else route_id
    composite_matches = [route for route in fare_dataset.routes if route.route_id == composite]

    # Finding 5: Reject ambiguous duplicate composite matches
    if len(composite_matches) > 1:
        # Multiple records with the same composite route_id-bound key - ambiguous
        return None
    elif len(composite_matches) == 1:
        return composite_matches[0]

    # Count total records matching route_id
    route_id_matches = [route for route in fare_dataset.routes if route.route_id == route_id]

    # When bound provided, try route_seq matching
    if bound:
        # Map bound to expected route_seq: outbound 1, inbound 2
        expected_seq = {"outbound": 1, "inbound": 2}.get(bound_class(bound))
        if expected_seq is not None:
            # Find all matches with route_id and expected route_seq
            seq_matches = [route for route in route_id_matches if route.route_seq == expected_seq]

            # Return match only if exactly one (reject duplicates)
            if len(seq_matches) == 1:
                return seq_matches[0]
            elif len(seq_matches) > 1:
                # If all records have the same full_fare (like stop-level GeoJSON), they agree
                distinct_fares = {route.full_fare for route in seq_matches if route.full_fare}
                if len(distinct_fares) == 1:
                    return seq_matches[0]
                # Duplicate route_seq records with conflicting fares - ambiguous, return None
                return None

            # No match with expected route_seq
            # Legacy fallback: only if entire dataset has exactly one record
            if len(fare_dataset.routes) == 1 and len(route_id_matches) == 1 and route_id_matches[0].route_seq == 0:
                return route_id_matches[0]

            # Multi-record dataset but requested route_seq not found - return None
            return None

    # No bound provided - use exact route_id match when exactly one exists for this route_id
    if len(route_id_matches) == 1:
        return route_id_matches[0]

    # Try single match with route_id prefix (disambiguation)
    prefix_matches = [route for route in fare_dataset.routes if route.route_id.startswith(f"{route_id}-")]
    if len(prefix_matches) == 1:
        return prefix_matches[0]

    return None


def fare_route_matches(
    fare: FareRecord,
    route_id: str,
    route_seq: int,
    route_key: str | None = None,
) -> bool:
    """Match a FARE row to a route using the government key shape."""
    return fare.route_id in {
        route_id,
        f"{route_id}-{route_seq}",
        route_key,
    }


def fare_stop_offset(entry: RouteFareListEntry, sequences: Sequence[SequenceRecord]) -> int | None:
    """Align ordinary stops with feed stops, including W/G endpoint rows."""
    served = [seq for seq in sequences if seq.record_kind == "stop"]
    if len(entry.fares) not in (len(entry.stop_ids), len(entry.stop_ids) - 1) or not served:
        return None
    difference = len(entry.stop_ids) - len(served)
    if difference in (0, 1):
        return difference
    if difference == 2:
        welcome = any(seq.record_kind == "announcement" and seq.sequence == 0
                      and seq.stop_id.endswith("W") for seq in sequences)
        thanks = any(seq.record_kind == "announcement" and seq.stop_id.endswith("G")
                     and seq.sequence > served[-1].sequence for seq in sequences)
        if welcome and thanks:
            return 1
    return None


@dataclass(frozen=True)
class ViewFareResolution:
    entry: RouteFareListEntry
    stop_indices: tuple[int, ...] | None


def _normalized_stop_name(text: str, chinese: bool = False) -> str:
    text = re.sub(r"\s*[(（][A-Z]+\d+[)）]\s*$", "", text.upper())
    text = re.sub(r"[|@>~]", " ", text)
    if chinese:
        return re.sub(r"[\s（）()\-]", "", text).replace("巴士總站", "").replace("總站", "")
    text = re.sub(r"[^A-Z0-9]+", " ", text).strip()
    return re.sub(r"(?: BUS TERMINUS| BUS TERMINAL| B T| B TERMINUS| TERMINUS)$", "", text)


def _stop_similarity(left: StopRecord, right: StopRecord) -> float:
    scores = []
    for a, b, chinese in ((left.name_en, right.name_en, False),
                          (left.name_tc, right.name_tc, True)):
        a, b = _normalized_stop_name(a, chinese), _normalized_stop_name(b, chinese)
        if a and b:
            scores.append(SequenceMatcher(None, a, b, autojunk=False).ratio())
    return max(scores, default=0.0)


def _ordered_fare_paths(entry: RouteFareListEntry, served: Sequence[SequenceRecord],
                        stops: dict[str, StopRecord], metadata: Mapping[str, StopRecord],
                        shared_ids: set[str]) -> list[tuple[float, tuple[int, ...]]]:
    # Collapse only adjacent equivalent platforms. Exact workbook IDs retain their
    # own platform; otherwise the later boarding platform owns the source fare.
    groups: list[list[int]] = []
    keys = []
    workbook_ids = {seq.stop_id for seq in served}
    for i, sid in enumerate(entry.stop_ids):
        stop = metadata.get(sid)
        key = ((_normalized_stop_name(stop.name_tc, True), _normalized_stop_name(stop.name_en))
               if stop else None)
        if (groups and key and any(key) and key == keys[-1]
                and sid not in workbook_ids
                and entry.stop_ids[groups[-1][-1]] not in workbook_ids):
            groups[-1].append(i)
        else:
            groups.append([i])
            keys.append(key)
    states: dict[int, list[tuple[float, tuple[int, ...]]]] = {0: [(0.0, ())]}
    for seq in served:
        next_states: dict[int, list[tuple[float, tuple[int, ...]]]] = {}
        for start, paths in states.items():
            for j in range(start, len(groups)):
                i = groups[j][-1]
                sid = entry.stop_ids[i]
                if seq.stop_id in shared_ids:
                    similarity = 1.0 if seq.stop_id == sid else 0.0
                else:
                    left, right = stops.get(seq.stop_id), metadata.get(sid)
                    similarity = _stop_similarity(left, right) if left and right else 0.0
                if similarity < 0.74:
                    continue
                bucket = next_states.setdefault(j + 1, [])
                bucket.extend((total + similarity - 0.12 * (j - start), path + (i,))
                              for total, path in paths)
        states = {end: sorted(set(paths), reverse=True)[:2] for end, paths in next_states.items()}
    return sorted(((total - 0.12 * (len(groups) - end), path)
                   for end, paths in states.items() for total, path in paths), reverse=True)[:2]


def resolve_view_fares(dataset: RouteFareList, view: RouteView) -> ViewFareResolution | None:
    """Resolve one entry and occurrence-index map for every production consumer.

    Every ordinary stop must align in order. A 0.74 bilingual pair floor and
    0.90 route score reject weak matches; the absolute 0.08 margin retains the
    validated one-extra-stop (0.12) distinction without authorizing tied variants.
    """
    served = [seq for seq in view.sequences if seq.record_kind == "stop"]
    if not served:
        return None
    direction = bound_class(view.selection.bound)
    candidates = [entry for entry in dataset.entries
                  if entry.route == view.selection.route and entry.operator == "kmb"
                  and (direction == "unknown" or bound_class(entry.bound) == direction)]
    ids = tuple(seq.stop_id for seq in served)
    exact = [entry for entry in candidates if entry.stop_ids == ids]
    if len(exact) == 1:
        indices = (tuple(range(len(served))) if len(exact[0].fares) in
                   (len(served), len(served) - 1) else None)
        return ViewFareResolution(exact[0], indices)
    if exact:
        return None
    feed_ids = {sid for entry in candidates for sid in entry.stop_ids}
    shared = set(ids) & feed_ids
    metadata = dataset.stop_metadata
    complete = bool(candidates) and all(sid in metadata for entry in candidates for sid in entry.stop_ids)
    if complete or shared:
        ranked = []
        stops = {stop.stop_id: stop for stop in view.stops}
        for entry in candidates:
            if len(entry.fares) not in (len(entry.stop_ids), len(entry.stop_ids) - 1):
                continue
            for score, indices in _ordered_fare_paths(entry, served, stops, metadata, shared):
                ranked.append((score, entry, indices))
        ranked.sort(key=lambda result: result[0], reverse=True)
        if ranked and ranked[0][0] / len(served) >= 0.90:
            best = ranked[0]
            if len(ranked) == 1 or best[0] - ranked[1][0] >= 0.08 - 1e-9:
                return ViewFareResolution(best[1], best[2])
        # Complete evidence or shared IDs must not fall through to count guesses.
        return None
    entry = _legacy_view_fare_entry(dataset, view)
    if entry is None:
        return None
    offset = fare_stop_offset(entry, view.sequences)
    indices = tuple(i + offset for i in range(len(served))) if offset is not None else None
    return ViewFareResolution(entry, indices)


def find_view_fare_entry(dataset: RouteFareList, view: RouteView) -> RouteFareListEntry | None:
    resolution = resolve_view_fares(dataset, view)
    return resolution.entry if resolution else None


def _legacy_view_fare_entry(dataset: RouteFareList, view: RouteView) -> RouteFareListEntry | None:
    """Metadata-free endpoint/count compatibility, never an arbitrary variant."""
    served = [seq for seq in view.sequences if seq.record_kind == "stop"]
    stop_ids = tuple(seq.stop_id for seq in served)
    entry = find_route_fare_list_entry(dataset, view.selection.route, view.selection.bound, stop_ids=stop_ids)
    if entry is not None or not served:
        return entry
    feed_ids = {stop_id for candidate in dataset.entries
                if candidate.route == view.selection.route for stop_id in candidate.stop_ids}
    if set(stop_ids) & feed_ids:
        return None
    stops = {stop.stop_id: stop for stop in view.stops}
    terminal = stops.get(served[-1].stop_id)
    if terminal is None:
        return None
    import re

    def endpoint(text: str) -> str:
        words = re.sub(r"[^A-Z0-9]+", " ", text.upper()).strip()
        return re.sub(r"(?: BUS TERMINUS| BUS TERMINAL| B T| B TERMINUS| TERMINUS)$", "", words)

    matches = [entry for entry in dataset.entries
               if entry.route == view.selection.route and entry.operator == "kmb"
               and bound_class(view.selection.bound) in ("unknown", bound_class(entry.bound))
               and endpoint(terminal.name_en) and endpoint(terminal.name_en) == endpoint(entry.destination)]
    if len(matches) == 1:
        return matches[0]
    return None


def _fetch_url(url: str, timeout: int) -> bytes:
    """Fetch URL over HTTPS with bounded timeout."""
    if not url.startswith("https://"):
        raise FareDataError(f"URL must use HTTPS: {url}")

    req = Request(url, headers={"User-Agent": "KMB-Hof-Creator"})
    with urlopen(req, timeout=timeout) as response:
        return response.read()


def _validate_geojson(raw_bytes: bytes) -> dict[str, Any]:
    """Validate GeoJSON structure and required types."""
    try:
        data = json.loads(raw_bytes.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        try:
            # Attempt to decode as UTF-8 with BOM
            data = json.loads(raw_bytes.decode("utf-8-sig"))
        except (json.JSONDecodeError, UnicodeDecodeError) as e2:
            raise FareDataError(f"Invalid JSON: {e}; {e2}") from e2

    if not isinstance(data, dict):
        raise FareDataError("Top-level JSON must be an object")

    if data.get("type") != "FeatureCollection":
        raise FareDataError(
            f"Expected type 'FeatureCollection', got '{data.get('type')}'"
        )

    if "features" not in data:
        raise FareDataError("Missing 'features' key in FeatureCollection")

    if not isinstance(data["features"], list):
        raise FareDataError("'features' must be a list")

    return data


def _normalize_geojson_features(data: dict[str, Any]) -> tuple[RouteFareRecord, ...]:
    """Normalize GeoJSON features into RouteFareRecord instances."""
    results: list[RouteFareRecord] = []

    for idx, feature in enumerate(data["features"]):
        if not isinstance(feature, dict):
            raise FareDataError(f"Feature {idx} is not an object")

        if feature.get("type") != "Feature":
            raise FareDataError(f"Feature {idx} type is not 'Feature'")

        props = feature.get("properties", {})
        if not isinstance(props, dict):
            raise FareDataError(f"Feature {idx} properties is not an object")

        # Extract and normalize required fields
        try:
            route_id_value = props.get("ROUTE_ID", props.get("routeNameE", props.get("routeId", "")))
            route_id = str(route_id_value)
            if isinstance(route_id_value, float):
                route_id_val = route_id_value
                if route_id_val == int(route_id_val):
                    route_id = str(int(route_id_val))

            route_seq = int(props.get("ROUTE_SEQ", props.get("routeSeq", 0)))

            full_fare_value = props.get("FULL_FARE", props.get("fullFare", ""))
            full_fare = str(full_fare_value)
            if isinstance(full_fare_value, (int, float)):
                full_fare = str(full_fare_value)

            record = RouteFareRecord(
                route_id=route_id,
                company_code=str(props.get("COMPANY_CODE", props.get("companyCode", ""))),
                route_name_en=str(props.get("ROUTE_NAMEE", props.get("routeNameE", ""))),
                full_fare=full_fare,
                route_seq=route_seq,
                last_update_date=str(props.get("LAST_UPDATE_DATE", props.get("lastUpdateDate", ""))),
                section_fares=()  # Unresolved until explicitly matched
            )
            results.append(record)

        except (ValueError, TypeError) as e:
            raise FareDataError(
                f"Feature {idx} has invalid property types: {e}"
            ) from e

    return tuple(results)


def _get_cache_path(cache_dir: Path, url: str) -> Path:
    """Generate cache file path from URL."""
    url_hash = hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]
    return cache_dir / f"json_bus_{url_hash}.cache"


def _write_cache(cache_path: Path, url: str, sha256: str, raw_bytes: bytes) -> None:
    """Write cache entry atomically with metadata."""
    cache_path.parent.mkdir(parents=True, exist_ok=True)

    from datetime import datetime, timezone
    timestamp = datetime.now(timezone.utc).isoformat()

    metadata = {
        "url": url,
        "timestamp": timestamp,
        "sha256": sha256
    }

    # Write atomically using temp + rename
    temp_path = cache_path.with_suffix(".tmp")
    try:
        with open(temp_path, "wb") as f:
            # Write metadata as JSON line
            f.write(json.dumps(metadata).encode("utf-8"))
            f.write(b"\n")
            # Write raw bytes
            f.write(raw_bytes)

        temp_path.replace(cache_path)
    finally:
        if temp_path.exists():
            temp_path.unlink()


def _read_cache(cache_path: Path, expected_url: str) -> CacheEntry:
    """Read and validate cache entry."""
    with open(cache_path, "rb") as f:
        # Read metadata line
        metadata_line = f.readline()
        try:
            metadata = json.loads(metadata_line.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            raise FareDataError(f"Corrupt cache metadata: {e}") from e

        # Read raw bytes
        raw_bytes = f.read()

    if not isinstance(metadata, dict) or not all(
        isinstance(metadata.get(key), str) for key in ("url", "timestamp", "sha256")
    ):
        raise FareDataError("Corrupt cache metadata fields")

    # Validate URL
    if metadata.get("url") != expected_url:
        raise FareDataError(
            f"Cache URL mismatch: expected {expected_url}, got {metadata.get('url')}"
        )

    # Validate SHA-256
    actual_sha256 = hashlib.sha256(raw_bytes).hexdigest()
    if metadata.get("sha256") != actual_sha256:
        raise FareDataError(
            f"Cache SHA-256 mismatch: expected {metadata.get('sha256')}, got {actual_sha256}"
        )

    return CacheEntry(
        url=metadata["url"],
        timestamp=metadata["timestamp"],
        sha256=metadata["sha256"],
        raw_bytes=raw_bytes
    )
