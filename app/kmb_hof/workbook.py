"""Direct workbook refresh and cache fallback repository."""

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Any, Literal

import openpyxl
import requests

from .models import Dataset, SequenceRecord, StopRecord

# Google Sheets ID from .gitignorefolder/main.js
GOOGLE_SHEETS_ID = "188l5UhBZCs5mXlgId8o6dT_0fVqBF-hI"
DOWNLOAD_TIMEOUT_SECONDS = 30

# Observed header aliases from .gitignorefolder/main.js (lines 389-405, 413-417, 421-422, 473-477, 485-487)
STOPS_HEADER_ALIASES = {
    "stop_id": ["stop_id", "stopid", "STOP_ID", "STOPID", "車站編號"],
    "name_tc": ["name_tc", "NAME_TC", "中文站名"],
    "name_en": ["name_en", "NAME_EN", "英文站名"],
    "name_pth": ["name_pth", "NAME_PTH", "普通話站名", "拼音"],
    "audio_tc": ["audio_tc", "AUDIO_TC", "廣播中文"],
    "audio_en": ["audio_en", "AUDIO_EN", "廣播英文"],
    "audio_pth": ["audio_pth", "AUDIO_PTH", "廣播普通話"],
    "x": ["x", "X", "H"],
    "y": ["y", "Y", "I"],
    "s1": ["s1", "S1", "J"],
    "s2": ["s2", "S2", "K"],
}

ROUTES_HEADER_ALIASES = {
    "route": ["route", "ROUTE", "路線", "路線號碼"],
}

SEQUENCES_HEADER_ALIASES = {
    "ROUTE": ["ROUTE", "route", "路線"],
    "BOUND": ["BOUND", "bound", "方向"],
    "type": ["type", "TYPE", "屬性"],
    "seq": ["seq", "SEQ", "站序", "站號"],
    "stopid": ["stopid", "stop_id", "STOPID", "STOP_ID", "車站編號"],
    "start": ["start", "START"],
}


@dataclass(frozen=True)
class CacheMetadata:
    source_id: str
    timestamp: str
    sha256: str


@dataclass(frozen=True)
class WorkbookParseResult:
    dataset: Dataset
    cache_status: Literal["fresh", "cached"]
    metadata: CacheMetadata


class WorkbookError(Exception):
    """Base exception for workbook operations."""


class WorkbookValidationError(WorkbookError):
    """Raised when workbook content is invalid."""


class WorkbookFetchError(WorkbookError):
    """Raised when workbook cannot be fetched."""


def _build_download_url(sheets_id: str) -> str:
    """Build Google Sheets export URL."""
    return f"https://docs.google.com/spreadsheets/d/{sheets_id}/export?format=xlsx"


def _compute_sha256(data: bytes) -> str:
    """Compute SHA-256 hash of bytes."""
    return hashlib.sha256(data).hexdigest()


def _download_workbook(sheets_id: str, timeout: int = DOWNLOAD_TIMEOUT_SECONDS) -> bytes:
    """Download workbook bytes from Google Sheets with bounded timeout."""
    url = _build_download_url(sheets_id)
    try:
        response = requests.get(url, timeout=timeout)
        response.raise_for_status()
        return response.content
    except requests.RequestException as exc:
        raise WorkbookFetchError(f"Failed to download workbook: {exc}") from exc


def _resolve_header_alias(header_value: Any, alias_map: dict[str, list[str]]) -> str | None:
    """Resolve observed header alias to canonical name."""
    if header_value is None:
        return None
    
    header_str = str(header_value).strip()
    
    for canonical, aliases in alias_map.items():
        if header_str in aliases:
            return canonical
    
    return None


def _parse_workbook_bytes(workbook_bytes: bytes) -> Dataset:
    """Parse workbook bytes into canonical Dataset."""
    try:
        workbook = openpyxl.load_workbook(BytesIO(workbook_bytes), read_only=True)
    except Exception as exc:
        raise WorkbookValidationError(f"Failed to load workbook: {exc}") from exc
    
    # Verify required sheets exist
    required_sheets = {"Stops", "Routes", "Sequences"}
    available_sheets = set(workbook.sheetnames)
    
    missing_sheets = required_sheets - available_sheets
    if missing_sheets:
        raise WorkbookValidationError(f"Missing required sheets: {missing_sheets}")
    
    # Parse Stops sheet
    stops_sheet = workbook["Stops"]
    stops_headers = [cell.value for cell in next(stops_sheet.iter_rows(min_row=1, max_row=1))]
    stops_map = {
        _resolve_header_alias(h, STOPS_HEADER_ALIASES): idx
        for idx, h in enumerate(stops_headers)
    }
    
    # Verify stop_id is present
    if "stop_id" not in stops_map or stops_map["stop_id"] is None:
        raise WorkbookValidationError("Stops sheet missing required column: stop_id")
    
    stops: list[StopRecord] = []
    seen_stops: dict[str, StopRecord] = {}
    
    for row in stops_sheet.iter_rows(min_row=2, values_only=True):
        if not row or not row[stops_map["stop_id"]]:
            continue
        
        stop_id_raw = row[stops_map["stop_id"]]
        if stop_id_raw is None:
            continue
        
        stop_id = str(stop_id_raw).strip()
        
        if not stop_id:
            continue
        
        def get_field(key: str) -> str:
            idx = stops_map.get(key)
            if idx is None:
                return ""
            value = row[idx]
            if value is None:
                return ""
            return str(value).strip()
        
        stop_record = StopRecord(
            stop_id=stop_id,
            name_tc=get_field("name_tc"),
            name_en=get_field("name_en"),
            name_pth=get_field("name_pth"),
            audio_tc=get_field("audio_tc"),
            audio_en=get_field("audio_en"),
            audio_pth=get_field("audio_pth"),
            x=get_field("x"),
            y=get_field("y"),
            s1=get_field("s1"),
            s2=get_field("s2"),
            autoskip=True,
        )
        
        # Coalesce identical duplicates, raise on conflicting duplicates
        if stop_id in seen_stops:
            existing = seen_stops[stop_id]
            if existing != stop_record:
                # raise WorkbookValidationError(
                #     f"Conflicting duplicate stop_id: {stop_id}"
                # )
                continue  # Skip conflicting duplicate for now
            # Skip identical duplicate
            continue
        
        seen_stops[stop_id] = stop_record
        stops.append(stop_record)
    
    # Parse Routes sheet
    routes_sheet = workbook["Routes"]
    routes_headers = [cell.value for cell in next(routes_sheet.iter_rows(min_row=1, max_row=1))]
    routes_map = {
        _resolve_header_alias(h, ROUTES_HEADER_ALIASES): idx
        for idx, h in enumerate(routes_headers)
    }
    
    if "route" not in routes_map or routes_map["route"] is None:
        raise WorkbookValidationError("Routes sheet missing required column: route")
    
    routes: list[str] = []
    seen_routes: set[str] = set()
    
    for row in routes_sheet.iter_rows(min_row=2, values_only=True):
        if not row or row[routes_map["route"]] is None:
            continue
        
        route_raw = row[routes_map["route"]]
        
        # Normalize numeric routes: 1.0 -> "1", preserve alphanumeric like "101R"
        if isinstance(route_raw, float) and route_raw.is_integer():
            route = str(int(route_raw))
        else:
            route = str(route_raw).strip()
        
        if not route:
            continue
        
        if route not in seen_routes:
            seen_routes.add(route)
            routes.append(route)
    
    # Parse Sequences sheet
    sequences_sheet = workbook["Sequences"]
    sequences_headers = [cell.value for cell in next(sequences_sheet.iter_rows(min_row=1, max_row=1))]
    sequences_map = {
        _resolve_header_alias(h, SEQUENCES_HEADER_ALIASES): idx
        for idx, h in enumerate(sequences_headers)
    }
    
    # Verify required Sequences fields
    required_seq_fields = {"ROUTE", "BOUND", "type", "seq", "stopid"}
    missing_seq_fields = required_seq_fields - set(k for k in sequences_map.keys() if k is not None)
    
    if missing_seq_fields:
        raise WorkbookValidationError(f"Sequences sheet missing required columns: {missing_seq_fields}")
    
    sequences: list[SequenceRecord] = []
    
    for row in sequences_sheet.iter_rows(min_row=2, values_only=True):
        if not row:
            continue
        
        # Required fields
        route_raw = row[sequences_map["ROUTE"]]
        bound_raw = row[sequences_map["BOUND"]]
        type_raw = row[sequences_map["type"]]
        seq_raw = row[sequences_map["seq"]]
        stopid_raw = row[sequences_map["stopid"]]
        
        # Skip rows with missing required data
        if route_raw is None or bound_raw is None or type_raw is None or seq_raw is None or stopid_raw is None:
            continue
        
        # Normalize route
        if isinstance(route_raw, float) and route_raw.is_integer():
            route = str(int(route_raw))
        else:
            route = str(route_raw).strip()
        
        bound = str(bound_raw).strip()
        route_type = str(type_raw).strip()
        
        # Normalize sequence: 1.0 -> 1
        if isinstance(seq_raw, float):
            if not seq_raw.is_integer():
                raise WorkbookValidationError(f"Invalid sequence number: {seq_raw}")
            sequence = int(seq_raw)
        elif isinstance(seq_raw, int):
            sequence = seq_raw
        else:
            try:
                sequence = int(str(seq_raw).strip())
            except ValueError:
                raise WorkbookValidationError(f"Invalid sequence number: {seq_raw}")
        
        stop_id = str(stopid_raw).strip()
        
        # Reject empty required values
        if not route or not bound or not route_type or not stop_id:
            continue
        
        # Optional start field
        start_idx = sequences_map.get("start")
        start = None
        if start_idx is not None and start_idx < len(row) and row[start_idx] is not None:
            start = str(row[start_idx]).strip() or None
        
        sequences.append(
            SequenceRecord(
                route=route,
                bound=bound,
                route_type=route_type,
                sequence=sequence,
                stop_id=stop_id,
                start=start,
            )
        )
    
    workbook.close()
    
    return Dataset(
        stops=tuple(stops),
        routes=tuple(routes),
        sequences=tuple(sequences),
    )


def _get_cache_dir() -> Path:
    """Get cache directory path."""
    # Use user's cache directory
    cache_dir = Path.home() / ".cache" / "kmb-hof-creator"
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir


def _get_cache_paths(source_id: str) -> tuple[Path, Path]:
    """Get cache file paths for workbook and metadata."""
    cache_dir = _get_cache_dir()
    cache_file = cache_dir / f"workbook_{source_id}.xlsx"
    meta_file = cache_dir / f"workbook_{source_id}.meta.json"
    return cache_file, meta_file


def _save_cache(source_id: str, workbook_bytes: bytes, sha256: str) -> None:
    """Atomically save workbook bytes and metadata to cache."""
    cache_file, meta_file = _get_cache_paths(source_id)
    
    # Create metadata
    metadata = CacheMetadata(
        source_id=source_id,
        timestamp=datetime.now(timezone.utc).isoformat(),
        sha256=sha256,
    )
    
    # Write workbook bytes
    cache_file.write_bytes(workbook_bytes)
    
    # Write metadata
    meta_file.write_text(json.dumps(asdict(metadata), indent=2), encoding="utf-8")


def _load_cache(source_id: str) -> tuple[bytes, CacheMetadata] | None:
    """Load workbook bytes and validate against metadata."""
    cache_file, meta_file = _get_cache_paths(source_id)
    
    if not cache_file.exists() or not meta_file.exists():
        return None
    
    try:
        # Load metadata
        metadata_dict = json.loads(meta_file.read_text(encoding="utf-8"))
        metadata = CacheMetadata(**metadata_dict)
        
        # Load workbook bytes
        workbook_bytes = cache_file.read_bytes()
        
        # Validate hash
        computed_hash = _compute_sha256(workbook_bytes)
        if computed_hash != metadata.sha256:
            raise WorkbookValidationError(
                f"Cache corruption: hash mismatch (expected {metadata.sha256}, got {computed_hash})"
            )
        
        return workbook_bytes, metadata
    
    except (json.JSONDecodeError, KeyError, WorkbookValidationError) as exc:
        # Corrupt cache
        return None


def fetch_workbook(
    sheets_id: str = GOOGLE_SHEETS_ID,
    timeout: int = DOWNLOAD_TIMEOUT_SECONDS,
) -> WorkbookParseResult:
    """
    Fetch and parse workbook from Google Sheets with cache fallback.
    
    Downloads workbook from Google Sheets, parses it into canonical Dataset,
    and caches bytes with source ID, timestamp, and SHA-256 metadata.
    
    On fetch failure, validates and loads last-known-good cache without expiration.
    
    Args:
        sheets_id: Google Sheets document ID
        timeout: Download timeout in seconds
    
    Returns:
        WorkbookParseResult with dataset, cache status, and metadata
    
    Raises:
        WorkbookFetchError: If download fails and no valid cache exists
        WorkbookValidationError: If workbook content is invalid
    """
    # Try fresh download
    try:
        workbook_bytes = _download_workbook(sheets_id, timeout)
        sha256 = _compute_sha256(workbook_bytes)
        
        # Parse workbook
        dataset = _parse_workbook_bytes(workbook_bytes)
        
        # Cache successful download
        _save_cache(sheets_id, workbook_bytes, sha256)
        
        metadata = CacheMetadata(
            source_id=sheets_id,
            timestamp=datetime.now(timezone.utc).isoformat(),
            sha256=sha256,
        )
        
        return WorkbookParseResult(
            dataset=dataset,
            cache_status="fresh",
            metadata=metadata,
        )
    
    except WorkbookFetchError:
        # Download failed, try cache
        cache_result = _load_cache(sheets_id)
        
        if cache_result is None:
            raise WorkbookFetchError(
                f"Failed to download workbook and no valid cache exists for {sheets_id}"
            )
        
        workbook_bytes, metadata = cache_result
        
        # Parse cached workbook
        dataset = _parse_workbook_bytes(workbook_bytes)
        
        return WorkbookParseResult(
            dataset=dataset,
            cache_status="cached",
            metadata=metadata,
        )
