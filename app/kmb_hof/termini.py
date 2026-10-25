"""Load and validate maintained terminus data."""

import json
from pathlib import Path
from typing import Any

from .models import TerminusRecord


class TerminusError(Exception):
    """Raised when terminus data is invalid."""


def load_termini(
    data_path: Path | None = None,
    asset_root: Path | None = None,
    validate_assets: bool = True,
) -> tuple[TerminusRecord, ...]:
    """Load terminus records from tracked JSON.
    
    Args:
        data_path: Path to termini.json. Defaults to packaged asset.
        asset_root: Root path for validating flip-page assets. If None, skip asset checks.
        validate_assets: Whether to validate referenced flip-page assets exist.
    
    Returns:
        Tuple of validated TerminusRecord objects.
    
    Raises:
        TerminusError: On malformed JSON, duplicate codes, missing destination,
                      path traversal, or missing referenced assets.
    """
    if data_path is None:
        data_path = Path(__file__).parent / "assets" / "termini.json"
    
    # Load and parse JSON
    try:
        with open(data_path, "r", encoding="utf-8") as f:
            raw_data = json.load(f)
    except json.JSONDecodeError as e:
        raise TerminusError(f"Malformed JSON in {data_path}: {e}") from e
    except FileNotFoundError as e:
        raise TerminusError(f"Terminus data file not found: {data_path}") from e
    except Exception as e:
        raise TerminusError(f"Failed to load terminus data: {e}") from e
    
    if not isinstance(raw_data, list):
        raise TerminusError("Terminus data must be a JSON array")
    
    # Parse records and validate
    records: list[TerminusRecord] = []
    seen_codes: set[str] = set()
    
    for idx, item in enumerate(raw_data):
        if not isinstance(item, dict):
            raise TerminusError(f"Record {idx} must be a JSON object")
        
        # Extract required fields
        try:
            code = item["code"]
            route = item["route"]
            destination = item["destination"]
        except KeyError as e:
            raise TerminusError(f"Record {idx} missing required field: {e}") from e
        
        # Validate types
        if not isinstance(code, str) or not code.strip():
            raise TerminusError(f"Record {idx}: 'code' must be a non-empty string")
        if not isinstance(route, str) or not route.strip():
            raise TerminusError(f"Record {idx}: 'route' must be a non-empty string")
        if not isinstance(destination, str) or not destination.strip():
            raise TerminusError(f"Record {idx}: 'destination' must be a non-empty string")
        
        # Check for duplicates
        if code in seen_codes:
            raise TerminusError(f"Duplicate terminus code: {code}")
        seen_codes.add(code)
        
        # Extract optional fields
        busfull = item.get("busfull", "")
        if not isinstance(busfull, str):
            raise TerminusError(f"Record {idx} (code={code}): 'busfull' must be a string")
        
        flip_pages_raw = item.get("flip_pages", [])
        if not isinstance(flip_pages_raw, list):
            raise TerminusError(f"Record {idx} (code={code}): 'flip_pages' must be an array")
        
        # Validate flip page paths
        flip_pages: list[str] = []
        for page_idx, page in enumerate(flip_pages_raw):
            if not isinstance(page, str):
                raise TerminusError(
                    f"Record {idx} (code={code}): flip_pages[{page_idx}] must be a string"
                )
            
            # Check for path traversal
            normalized = Path(page).as_posix()
            if ".." in Path(page).parts:
                raise TerminusError(
                    f"Record {idx} (code={code}): flip_pages[{page_idx}] contains path traversal: {page}"
                )
            
            # Check for absolute paths (including Windows drive letters)
            if Path(page).is_absolute() or (len(page) >= 2 and page[1] == ':'):
                raise TerminusError(
                    f"Record {idx} (code={code}): flip_pages[{page_idx}] must be relative: {page}"
                )
            
            # Validate asset exists if requested
            if validate_assets and asset_root is not None:
                asset_path = asset_root / page
                if not asset_path.exists():
                    raise TerminusError(
                        f"Record {idx} (code={code}): flip_pages[{page_idx}] not found: {asset_path}"
                    )
                if not asset_path.is_file():
                    raise TerminusError(
                        f"Record {idx} (code={code}): flip_pages[{page_idx}] is not a file: {asset_path}"
                    )
            
            flip_pages.append(page)
        
        # Create record
        record = TerminusRecord(
            code=code,
            route=route,
            destination=destination,
            busfull=busfull,
            flip_pages=tuple(flip_pages),
        )
        records.append(record)
    
    return tuple(records)
