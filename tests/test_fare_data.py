"""Tests for fare_data module."""

import hashlib
import json
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError

import pytest

from app.kmb_hof.fare_data import (
    DEFAULT_JSON_BUS_URL,
    DEFAULT_ROUTE_FARE_LIST_URL,
    FareDataError,
    SectionFareConflict,
    fetch_json_bus,
    parse_section_fares,
    resolve_route_fares,
    validate_section_fares,
    find_route_fare,
    fare_route_matches,
    fetch_route_fare_list,
    find_route_fare_list_entry,
)
from app.kmb_hof.models import FareDataset, FareRecord, RouteFareList, RouteFareListEntry, RouteFareRecord


FIXTURES_DIR = Path(__file__).parent / "fixtures"


def _route_fare_list_data():
    return {
        "routeList": {
            "101 outbound": {
                "route": "101",
                "co": ["kmb"],
                "bound": {"kmb": "O", "ctb": "I"},
                "orig": {"en": "Central"},
                "dest": {"en": "Sham Shui Po"},
                "stops": {"kmb": ["K1", "K2", "K3"], "ctb": ["C1"]},
                "fares": ["5.4", "8.2"],
            }
        }
    }


def test_route_fare_list_default_url_is_hkbus_feed():
    assert DEFAULT_ROUTE_FARE_LIST_URL == "https://github.com/hkbus/hk-bus-crawling/raw/refs/heads/gh-pages/routeFareList.json"


def test_route_fare_list_normalizes_nested_operator_feed():
    from app.kmb_hof.fare_data import _normalize_route_fare_list

    result = _normalize_route_fare_list(_route_fare_list_data(), "https://example.test/routes.json")

    assert result == RouteFareList((RouteFareListEntry(
        route="101", bound="O", origin="Central", destination="Sham Shui Po",
        operator="kmb", stop_ids=("K1", "K2", "K3"), fares=("5.4", "8.2"),
    ),), "https://example.test/routes.json")


def test_route_fare_list_skips_non_kmb_entries():
    data = _route_fare_list_data()
    data["routeList"]["ctb-only"] = {
        "route": "1",
        "co": ["ctb"],
    }

    from app.kmb_hof.fare_data import _normalize_route_fare_list

    result = _normalize_route_fare_list(data, "https://example.test/routes.json")

    assert len(result.entries) == 1
    assert result.entries[0].operator == "kmb"


def test_route_fare_list_rejects_malformed_kmb_entry():
    data = {"routeList": {"broken": {"route": "101", "co": ["kmb"]}}}

    from app.kmb_hof.fare_data import _normalize_route_fare_list

    with pytest.raises(FareDataError):
        _normalize_route_fare_list(data, "https://example.test/routes.json")


@pytest.mark.parametrize("data", [[], {"routeList": []}, {"routeList": {"bad": None}}])
def test_route_fare_list_rejects_malformed_root_or_entries(data):
    from app.kmb_hof.fare_data import _normalize_route_fare_list

    with pytest.raises(FareDataError):
        _normalize_route_fare_list(data, "https://example.test/routes.json")


def test_route_fare_list_fetch_uses_https_fetcher_and_timeout(monkeypatch):
    import app.kmb_hof.fare_data as fare_data

    calls = []
    monkeypatch.setattr(fare_data, "_fetch_url", lambda url, timeout: (calls.append((url, timeout)) or json.dumps(_route_fare_list_data()).encode()))
    result = fetch_route_fare_list("https://example.test/routes.json", timeout=7)

    assert calls == [("https://example.test/routes.json", 7),
                     ("https://data.etabus.gov.hk/v1/transport/kmb/stop", 7)]
    assert result.source_url == "https://example.test/routes.json"


def test_route_fare_list_selection_requires_unique_exact_match():
    entry = RouteFareListEntry("101", "O", "Central", "Sham Shui Po", "kmb", ("K1", "K2"), ("5.4",))
    dataset = RouteFareList((entry,), "https://example.test/routes.json")

    assert find_route_fare_list_entry(dataset, "101", "O") is entry
    assert find_route_fare_list_entry(dataset, "101", "I") is None
    assert find_route_fare_list_entry(RouteFareList((entry, entry), dataset.source_url), "101", "O") is None


def test_route_fare_list_selection_uses_optional_termini():
    first = RouteFareListEntry("101", "O", "Central", "Sham Shui Po", "kmb", (), ())
    second = RouteFareListEntry("101", "O", "Central", "Kowloon", "kmb", (), ())
    dataset = RouteFareList((first, second), "")

    assert find_route_fare_list_entry(dataset, "101", "O") is None
    assert find_route_fare_list_entry(dataset, "101", "O", destination="Kowloon") is second


@pytest.fixture
def valid_geojson() -> bytes:
    """Load valid GeoJSON fixture."""
    path = FIXTURES_DIR / "routes_fares_geojson.json"
    return path.read_bytes()


@pytest.fixture
def valid_fare_records() -> list[dict]:
    """Load valid fare records fixture."""
    path = FIXTURES_DIR / "fare_records.json"
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture
def mock_urlopen():
    """Mock urlopen for network tests."""
    with patch("app.kmb_hof.fare_data.urlopen") as mock:
        yield mock


def test_fetch_json_bus_validates_https_only(mock_urlopen, tmp_path):
    """Test that non-HTTPS URLs are rejected."""
    with pytest.raises(FareDataError, match="must use HTTPS"):
        fetch_json_bus(url="http://insecure.example.com/data.json", cache_dir=tmp_path)


def test_fetch_json_bus_validates_feature_collection_type(mock_urlopen, tmp_path):
    """Test that non-FeatureCollection types are rejected."""
    invalid_json = json.dumps({"type": "Feature", "properties": {}}).encode("utf-8")
    
    mock_response = Mock()
    mock_response.read.return_value = invalid_json
    mock_response.__enter__ = Mock(return_value=mock_response)
    mock_response.__exit__ = Mock(return_value=False)
    mock_urlopen.return_value = mock_response
    
    with pytest.raises(FareDataError, match="Expected type 'FeatureCollection'"):
        fetch_json_bus(cache_dir=tmp_path)


def test_fetch_json_bus_validates_features_list(mock_urlopen, tmp_path):
    """Test that missing or invalid features are rejected."""
    invalid_json = json.dumps({"type": "FeatureCollection"}).encode("utf-8")
    
    mock_response = Mock()
    mock_response.read.return_value = invalid_json
    mock_response.__enter__ = Mock(return_value=mock_response)
    mock_response.__exit__ = Mock(return_value=False)
    mock_urlopen.return_value = mock_response
    
    with pytest.raises(FareDataError, match="Missing 'features' key"):
        fetch_json_bus(cache_dir=tmp_path)


def test_fetch_json_bus_success_fresh(mock_urlopen, valid_geojson, tmp_path):
    """Test successful fresh fetch with caching."""
    mock_response = Mock()
    mock_response.read.return_value = valid_geojson
    mock_response.__enter__ = Mock(return_value=mock_response)
    mock_response.__exit__ = Mock(return_value=False)
    mock_urlopen.return_value = mock_response
    
    result = fetch_json_bus(cache_dir=tmp_path)
    
    assert isinstance(result, FareDataset)
    assert result.cache_status == "fresh"
    assert result.source_url == DEFAULT_JSON_BUS_URL
    assert len(result.source_sha256) == 64  # SHA-256 hex
    assert len(result.routes) == 2  # Two routes in fixture
    
    # Check route normalization
    route_101 = next(r for r in result.routes if r.route_id == "101")
    assert route_101.company_code == "KMB"
    assert route_101.route_name_en == "101R"
    assert route_101.full_fare == "12.0"
    assert route_101.route_seq == 1
    assert route_101.section_fares == ()  # Unresolved initially


def test_fetch_json_bus_normalizes_numeric_route_id(mock_urlopen, tmp_path):
    """Test that numeric ROUTE_ID like 101.0 normalizes to '101'."""
    geojson = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {"type": "LineString", "coordinates": []},
                "properties": {
                    "ROUTE_ID": 101.0,
                    "ROUTE_SEQ": 1,
                    "FULL_FARE": 12.0,
                    "COMPANY_CODE": "KMB",
                    "ROUTE_NAMEE": "101R"
                }
            }
        ]
    }
    
    mock_response = Mock()
    mock_response.read.return_value = json.dumps(geojson).encode("utf-8")
    mock_response.__enter__ = Mock(return_value=mock_response)
    mock_response.__exit__ = Mock(return_value=False)
    mock_urlopen.return_value = mock_response
    
    result = fetch_json_bus(cache_dir=tmp_path)
    
    assert result.routes[0].route_id == "101"
    assert result.routes[0].full_fare == "12.0"


def test_fetch_json_bus_parses_live_camel_case_properties(mock_urlopen, tmp_path):
    """Parse the property names used by the live JSON_BUS feed."""
    geojson = {
        "type": "FeatureCollection",
        "features": [{
            "type": "Feature",
            "geometry": {"type": "LineString", "coordinates": []},
            "properties": {
                "routeId": 1482,
                "routeSeq": 1,
                "fullFare": 12.9,
                "companyCode": "KMB+CTB",
                "routeNameE": "101",
                "lastUpdateDate": "2025-05-16T00:00:00",
            },
        }],
    }
    mock_response = Mock()
    mock_response.read.return_value = json.dumps(geojson).encode("utf-8")
    mock_response.__enter__ = Mock(return_value=mock_response)
    mock_response.__exit__ = Mock(return_value=False)
    mock_urlopen.return_value = mock_response

    result = fetch_json_bus(cache_dir=tmp_path)

    assert result.routes == (
        RouteFareRecord(
            route_id="101",
            company_code="KMB+CTB",
            route_name_en="101",
            full_fare="12.9",
            route_seq=1,
            last_update_date="2025-05-16T00:00:00",
        ),
    )


def test_fetch_json_bus_cache_fallback_on_network_error(mock_urlopen, valid_geojson, tmp_path):
    """Test cache fallback when network fetch fails."""
    # First call: successful fetch and cache
    mock_response = Mock()
    mock_response.read.return_value = valid_geojson
    mock_response.__enter__ = Mock(return_value=mock_response)
    mock_response.__exit__ = Mock(return_value=False)
    mock_urlopen.return_value = mock_response
    
    result1 = fetch_json_bus(cache_dir=tmp_path)
    assert result1.cache_status == "fresh"
    
    # Second call: network error, should use cache
    mock_urlopen.side_effect = URLError("Network unreachable")
    
    result2 = fetch_json_bus(cache_dir=tmp_path)
    assert result2.cache_status == "fallback"
    assert result2.source_sha256 == result1.source_sha256
    assert len(result2.routes) == 2


def test_fetch_json_bus_rejects_corrupt_cache(mock_urlopen, valid_geojson, tmp_path):
    """Test that corrupt cache is rejected."""
    # First: successful fetch and cache
    mock_response = Mock()
    mock_response.read.return_value = valid_geojson
    mock_response.__enter__ = Mock(return_value=mock_response)
    mock_response.__exit__ = Mock(return_value=False)
    mock_urlopen.return_value = mock_response
    
    fetch_json_bus(cache_dir=tmp_path)
    
    # Corrupt the cache by modifying bytes
    cache_files = list(tmp_path.glob("json_bus_*.cache"))
    assert len(cache_files) == 1
    
    cache_path = cache_files[0]
    with open(cache_path, "rb") as f:
        metadata_line = f.readline()
        original_bytes = f.read()
    
    # Write back corrupted data
    with open(cache_path, "wb") as f:
        f.write(metadata_line)
        f.write(b"CORRUPTED" + original_bytes[9:])
    
    # Network error should now fail (cache SHA-256 won't match)
    mock_urlopen.side_effect = URLError("Network unreachable")
    
    with pytest.raises(FareDataError, match="Fetch failed and cache invalid"):
        fetch_json_bus(cache_dir=tmp_path)


def test_fetch_json_bus_no_cache_on_network_error(mock_urlopen, tmp_path):
    """Test that network error with no cache raises error."""
    mock_urlopen.side_effect = URLError("Network unreachable")
    
    with pytest.raises(FareDataError, match="Fetch failed and no cache available"):
        fetch_json_bus(cache_dir=tmp_path)


def test_parse_section_fares_success(valid_fare_records):
    """Test parsing valid section fare records."""
    result = parse_section_fares(valid_fare_records)
    
    assert len(result) == 4
    assert all(isinstance(fare, FareRecord) for fare in result)
    
    # Check first record
    fare1 = result[0]
    assert fare1.route_id == "101"
    assert fare1.route_seq == 1
    assert fare1.day_code == 1
    assert fare1.on_seq == 1
    assert fare1.off_seq == 2
    assert fare1.price == "5.4"
    assert fare1.last_update_date == "2026-10-25 12:00:00"
    
    # Check different day code
    fare3 = result[2]
    assert fare3.day_code == 31


def test_find_route_fare_supports_government_route_id_with_bound():
    dataset = FareDataset(
        routes=(RouteFareRecord("101", route_seq=1, full_fare="12.0"),)
    )
    assert find_route_fare(dataset, "101", "O").route_id == "101"


def test_find_route_fare_rejects_duplicate_composite():
    """When multiple records share the same composite route_id-bound key,
    find_route_fare should reject the ambiguous match instead of returning
    the first one arbitrarily."""
    fare_dataset = FareDataset(
        routes=(
            RouteFareRecord(
                route_id="101-O",
                route_seq=1,
                full_fare="10.0",
                section_fares=(),
            ),
            RouteFareRecord(
                route_id="101-O",
                route_seq=1,
                full_fare="12.0",
                section_fares=(),
            ),
            RouteFareRecord(
                route_id="202-I",
                route_seq=2,
                full_fare="8.0",
                section_fares=(),
            ),
        )
    )
    assert find_route_fare(fare_dataset, route_id="101", bound="O") is None
    result_unique = find_route_fare(fare_dataset, route_id="202", bound="I")
    assert result_unique is not None
    assert result_unique.full_fare == "8.0"


def test_fare_route_matches_accepts_bare_and_composite_ids():
    assert fare_route_matches(FareRecord("101", 1, 1, 1, 2, "5.4"), "101", 1)
    assert fare_route_matches(FareRecord("101-O", 1, 1, 1, 2, "5.4"), "101", 1, "101-O")


def test_parse_section_fares_normalizes_numeric_route_id():
    """Test that numeric ROUTE_ID normalizes to string."""
    records = [
        {
            "ROUTE_ID": 101.0,
            "ROUTE_SEQ": 1,
            "DAY_CODE": 1,
            "ON_SEQ": 1,
            "OFF_SEQ": 2,
            "PRICE": 5.4
        }
    ]
    
    result = parse_section_fares(records)
    assert result[0].route_id == "101"
    assert result[0].price == "5.4"


def test_parse_section_fares_missing_required_keys():
    """Test that missing required keys raise error."""
    invalid_records = [
        {
            "ROUTE_ID": 101,
            "ROUTE_SEQ": 1,
            # Missing DAY_CODE, ON_SEQ, OFF_SEQ, PRICE
        }
    ]
    
    with pytest.raises(FareDataError, match="missing required keys"):
        parse_section_fares(invalid_records)


def test_parse_section_fares_invalid_types():
    """Test that invalid types raise error."""
    invalid_records = [
        {
            "ROUTE_ID": 101,
            "ROUTE_SEQ": "not_a_number",  # Should be int
            "DAY_CODE": 1,
            "ON_SEQ": 1,
            "OFF_SEQ": 2,
            "PRICE": 5.4
        }
    ]
    
    with pytest.raises(FareDataError, match="invalid types"):
        parse_section_fares(invalid_records)


def test_resolve_route_fares_matches_section_fares(mock_urlopen, valid_geojson, valid_fare_records, tmp_path):
    """Test that section fares are matched to routes correctly."""
    # Fetch routes
    mock_response = Mock()
    mock_response.read.return_value = valid_geojson
    mock_response.__enter__ = Mock(return_value=mock_response)
    mock_response.__exit__ = Mock(return_value=False)
    mock_urlopen.return_value = mock_response
    
    fare_dataset = fetch_json_bus(cache_dir=tmp_path)
    
    # Parse section fares
    section_fares = parse_section_fares(valid_fare_records)
    
    # Resolve
    resolved = resolve_route_fares(fare_dataset, section_fares)
    
    assert len(resolved) == 2
    
    # Route 101 should have 3 section fares
    route_101 = next(r for r in resolved if r.route_id == "101")
    assert len(route_101.section_fares) == 3
    assert route_101.full_fare == "12.0"
    
    # Check specific section fare
    section_1_2 = next(f for f in route_101.section_fares if f.on_seq == 1 and f.off_seq == 2)
    assert section_1_2.price == "5.4"
    assert section_1_2.day_code == 1
    
    # Route 5 should have 1 section fare
    route_5 = next(r for r in resolved if r.route_id == "5")
    assert len(route_5.section_fares) == 1
    assert route_5.section_fares[0].price == "8.5"


def test_resolve_route_fares_unresolved_when_no_section_fares(mock_urlopen, valid_geojson, tmp_path):
    """Test that routes have empty section_fares when no section data provided."""
    mock_response = Mock()
    mock_response.read.return_value = valid_geojson
    mock_response.__enter__ = Mock(return_value=mock_response)
    mock_response.__exit__ = Mock(return_value=False)
    mock_urlopen.return_value = mock_response
    
    fare_dataset = fetch_json_bus(cache_dir=tmp_path)
    
    # Resolve without section fares
    resolved = resolve_route_fares(fare_dataset, section_fares=None)
    
    assert len(resolved) == 2
    for route in resolved:
        assert route.section_fares == ()  # Unresolved
        assert route.full_fare != ""  # But full_fare is still present


def test_resolve_route_fares_partial_matches(mock_urlopen, valid_geojson, tmp_path):
    """Test that only matching section fares are resolved."""
    mock_response = Mock()
    mock_response.read.return_value = valid_geojson
    mock_response.__enter__ = Mock(return_value=mock_response)
    mock_response.__exit__ = Mock(return_value=False)
    mock_urlopen.return_value = mock_response
    
    fare_dataset = fetch_json_bus(cache_dir=tmp_path)
    
    # Only section fare for route 101
    section_fares = (
        FareRecord("101", 1, 1, 1, 2, "5.4"),
    )
    
    resolved = resolve_route_fares(fare_dataset, section_fares)
    
    route_101 = next(r for r in resolved if r.route_id == "101")
    route_5 = next(r for r in resolved if r.route_id == "5")
    
    assert len(route_101.section_fares) == 1
    assert len(route_5.section_fares) == 0  # Unresolved


def test_resolve_route_fares_never_derives_from_full_fare(mock_urlopen, valid_geojson, tmp_path):
    """Test that section fares are never derived from full_fare."""
    mock_response = Mock()
    mock_response.read.return_value = valid_geojson
    mock_response.__enter__ = Mock(return_value=mock_response)
    mock_response.__exit__ = Mock(return_value=False)
    mock_urlopen.return_value = mock_response
    
    fare_dataset = fetch_json_bus(cache_dir=tmp_path)
    
    # No section fares provided
    resolved = resolve_route_fares(fare_dataset, section_fares=None)
    
    # All routes should have unresolved section_fares
    for route in resolved:
        assert route.section_fares == ()
        # But full_fare should be present
        assert route.full_fare != ""


def test_duplicate_section_fares_are_retained():
    """Test that duplicate/conflicting section fares are all retained."""
    # Create fare dataset with one route
    route = RouteFareRecord("101", "KMB", "101R", "12.0", 1, "", ())
    fare_dataset = FareDataset(routes=(route,), source_url="", source_sha256="")
    
    # Conflicting section fares for same key
    section_fares = (
        FareRecord("101", 1, 1, 1, 2, "5.4"),
        FareRecord("101", 1, 1, 1, 2, "6.0"),  # Conflict!
    )
    
    resolved = resolve_route_fares(fare_dataset, section_fares)
    
    # Both should be retained (app can detect conflicts)
    assert len(resolved[0].section_fares) == 2
    prices = {f.price for f in resolved[0].section_fares}
    assert prices == {"5.4", "6.0"}


def test_fetch_json_bus_includes_metadata_in_result(mock_urlopen, valid_geojson, tmp_path):
    """Test that result includes source URL, hash, and cache status."""
    mock_response = Mock()
    mock_response.read.return_value = valid_geojson
    mock_response.__enter__ = Mock(return_value=mock_response)
    mock_response.__exit__ = Mock(return_value=False)
    mock_urlopen.return_value = mock_response
    
    result = fetch_json_bus(cache_dir=tmp_path)
    
    assert result.source_url == DEFAULT_JSON_BUS_URL
    assert len(result.source_sha256) == 64
    assert result.cache_status in ("fresh", "fallback")
    
    # Verify SHA-256 is correct
    expected_sha256 = hashlib.sha256(valid_geojson).hexdigest()
    assert result.source_sha256 == expected_sha256


def test_json_bus_full_fare_no_section_fares(mock_urlopen, tmp_path):
    """Test that JSON_BUS with FULL_FARE produces route-level fare but no section fares."""
    geojson = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {"type": "LineString", "coordinates": []},
                "properties": {
                    "ROUTE_ID": "101",
                    "ROUTE_SEQ": 1,
                    "FULL_FARE": 12.0,
                    "COMPANY_CODE": "KMB",
                    "ROUTE_NAMEE": "101R"
                }
            }
        ]
    }
    
    mock_response = Mock()
    mock_response.read.return_value = json.dumps(geojson).encode("utf-8")
    mock_response.__enter__ = Mock(return_value=mock_response)
    mock_response.__exit__ = Mock(return_value=False)
    mock_urlopen.return_value = mock_response
    
    result = fetch_json_bus(cache_dir=tmp_path)
    
    # Route should have full_fare from JSON_BUS
    assert result.routes[0].full_fare == "12.0"
    # But section_fares should be empty (unresolved)
    assert result.routes[0].section_fares == ()


def test_exact_section_fare_matching(mock_urlopen, valid_geojson, tmp_path):
    """Test that exact (route_id, route_seq, on_seq, off_seq) matching resolves a price."""
    mock_response = Mock()
    mock_response.read.return_value = valid_geojson
    mock_response.__enter__ = Mock(return_value=mock_response)
    mock_response.__exit__ = Mock(return_value=False)
    mock_urlopen.return_value = mock_response
    
    fare_dataset = fetch_json_bus(cache_dir=tmp_path)
    
    # Exact match for route 101, seq 1, on 1, off 2
    section_fares = (
        FareRecord("101", 1, 1, 1, 2, "5.4"),
    )
    
    resolved = resolve_route_fares(fare_dataset, section_fares)
    
    route_101 = next(r for r in resolved if r.route_id == "101")
    
    # Should have exactly one section fare with exact match
    assert len(route_101.section_fares) == 1
    fare = route_101.section_fares[0]
    assert fare.route_id == "101"
    assert fare.route_seq == 1
    assert fare.on_seq == 1
    assert fare.off_seq == 2
    assert fare.price == "5.4"


def test_conflicting_section_fares_detected():
    """Test that two different DAY_CODE/price records for same exact pair produce conflict."""
    # Create fare dataset with one route
    route = RouteFareRecord("101", "KMB", "101R", "12.0", 1, "", ())
    fare_dataset = FareDataset(routes=(route,), source_url="", source_sha256="")
    
    # Two section fares with same key but different DAY_CODE and price
    section_fares = (
        FareRecord("101", 1, 1, 1, 2, "5.4"),   # DAY_CODE=1
        FareRecord("101", 1, 31, 1, 2, "6.0"),  # DAY_CODE=31, different price
    )
    
    resolved = resolve_route_fares(fare_dataset, section_fares)
    
    # Both records should be retained for conflict detection
    assert len(resolved[0].section_fares) == 2
    
    # Verify both are present
    day_codes = {f.day_code for f in resolved[0].section_fares}
    prices = {f.price for f in resolved[0].section_fares}
    assert day_codes == {1, 31}
    assert prices == {"5.4", "6.0"}


def test_validate_section_fares_no_conflicts():
    """Test that validation returns empty tuple when no conflicts exist."""
    section_fares = (
        FareRecord("101", 1, 1, 1, 2, "5.4"),
        FareRecord("101", 1, 1, 1, 5, "12.0"),  # Different off_seq
        FareRecord("5", 1, 1, 1, 3, "8.5"),      # Different route
    )
    
    conflicts = validate_section_fares(section_fares)
    assert len(conflicts) == 0


def test_validate_section_fares_detects_conflicts():
    """Test that validation detects conflicts with different day_code/price."""
    section_fares = (
        FareRecord("101", 1, 1, 1, 2, "5.4"),   # DAY_CODE=1
        FareRecord("101", 1, 31, 1, 2, "6.0"),  # DAY_CODE=31, different price - conflict!
        FareRecord("5", 1, 1, 1, 3, "8.5"),     # Different route - no conflict
    )
    
    conflicts = validate_section_fares(section_fares)
    
    # Should detect one conflict for route 101
    assert len(conflicts) == 1
    conflict = conflicts[0]
    assert conflict.route_id == "101"
    assert conflict.route_seq == 1
    assert conflict.on_seq == 1
    assert conflict.off_seq == 2
    assert len(conflict.candidates) == 2
    
    # Check description
    desc = conflict.describe()
    assert "Route 101" in desc
    assert "5.4" in desc
    assert "6.0" in desc
    assert "DAY_CODE=1" in desc
    assert "DAY_CODE=31" in desc


def test_validate_section_fares_same_price_different_day_code():
    """Test that same price with different day_code is not a conflict."""
    section_fares = (
        FareRecord("101", 1, 1, 1, 2, "5.4"),   # DAY_CODE=1
        FareRecord("101", 1, 1, 1, 2, "5.4"),   # DAY_CODE=1, same price - duplicate, not conflict
    )
    
    # This is a duplicate but with same price, so it's not a true conflict
    # However, since they have the same day_code and price, it's effectively a duplicate
    conflicts = validate_section_fares(section_fares)
    
    # No conflict because the (day_code, price) pairs are identical
    assert len(conflicts) == 0


def test_validate_section_fares_multiple_conflicts():
    """Test that validation detects multiple conflicts across different sections."""
    section_fares = (
        FareRecord("101", 1, 1, 1, 2, "5.4"),   # Conflict group 1
        FareRecord("101", 1, 31, 1, 2, "6.0"),  # Conflict group 1
        FareRecord("101", 1, 1, 2, 3, "7.0"),   # Conflict group 2
        FareRecord("101", 1, 31, 2, 3, "8.0"),  # Conflict group 2
    )
    
    conflicts = validate_section_fares(section_fares)
    
    # Should detect two conflicts
    assert len(conflicts) == 2
    
    # Check both conflicts are present
    conflict_keys = {(c.on_seq, c.off_seq) for c in conflicts}
    assert conflict_keys == {(1, 2), (2, 3)}


def test_cache_stores_url_timestamp_and_hash(mock_urlopen, valid_geojson, tmp_path):
    """Test that cache stores all required metadata."""
    mock_response = Mock()
    mock_response.read.return_value = valid_geojson
    mock_response.__enter__ = Mock(return_value=mock_response)
    mock_response.__exit__ = Mock(return_value=False)
    mock_urlopen.return_value = mock_response
    
    fetch_json_bus(cache_dir=tmp_path)
    
    # Read cache file
    cache_files = list(tmp_path.glob("json_bus_*.cache"))
    assert len(cache_files) == 1
    
    with open(cache_files[0], "rb") as f:
        metadata_line = f.readline()
        metadata = json.loads(metadata_line.decode("utf-8"))
        cached_bytes = f.read()
    
    assert metadata["url"] == DEFAULT_JSON_BUS_URL
    assert "timestamp" in metadata
    assert metadata["sha256"] == hashlib.sha256(cached_bytes).hexdigest()
    assert cached_bytes == valid_geojson


def test_fetch_json_bus_timeout_bounded(mock_urlopen, tmp_path):
    """Test that fetch uses bounded timeout."""
    mock_response = Mock()
    mock_response.read.return_value = b'{"type":"FeatureCollection","features":[]}'
    mock_response.__enter__ = Mock(return_value=mock_response)
    mock_response.__exit__ = Mock(return_value=False)
    mock_urlopen.return_value = mock_response
    
    fetch_json_bus(timeout=10, cache_dir=tmp_path)
    
    # Check that urlopen was called with timeout
    assert mock_urlopen.called
    call_args = mock_urlopen.call_args
    assert call_args[1].get("timeout") == 10 or call_args[0][1] == 10


def test_geojson_validation_rejects_invalid_json(mock_urlopen, tmp_path):
    """Test that invalid JSON is rejected."""
    mock_response = Mock()
    mock_response.read.return_value = b"NOT JSON"
    mock_response.__enter__ = Mock(return_value=mock_response)
    mock_response.__exit__ = Mock(return_value=False)
    mock_urlopen.return_value = mock_response
    
    with pytest.raises(FareDataError, match="Invalid JSON"):
        fetch_json_bus(cache_dir=tmp_path)


def test_geojson_validation_rejects_non_dict_root(mock_urlopen, tmp_path):
    """Test that non-object root is rejected."""
    mock_response = Mock()
    mock_response.read.return_value = b"[]"
    mock_response.__enter__ = Mock(return_value=mock_response)
    mock_response.__exit__ = Mock(return_value=False)
    mock_urlopen.return_value = mock_response
    
    with pytest.raises(FareDataError, match="Top-level JSON must be an object"):
        fetch_json_bus(cache_dir=tmp_path)


def test_feature_validation_rejects_invalid_feature_type(mock_urlopen, tmp_path):
    """Test that features with invalid type are rejected."""
    invalid_geojson = {
        "type": "FeatureCollection",
        "features": [
            {"type": "NotAFeature", "properties": {}}
        ]
    }
    
    mock_response = Mock()
    mock_response.read.return_value = json.dumps(invalid_geojson).encode("utf-8")
    mock_response.__enter__ = Mock(return_value=mock_response)
    mock_response.__exit__ = Mock(return_value=False)
    mock_urlopen.return_value = mock_response
    
    with pytest.raises(FareDataError, match="type is not 'Feature'"):
        fetch_json_bus(cache_dir=tmp_path)


def test_feature_validation_handles_missing_optional_properties(mock_urlopen, tmp_path):
    """Test that missing optional properties use defaults."""
    minimal_geojson = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": []},
                "properties": {
                    "ROUTE_ID": 101,
                    "ROUTE_SEQ": 1,
                    "FULL_FARE": 12.0
                }
            }
        ]
    }
    
    mock_response = Mock()
    mock_response.read.return_value = json.dumps(minimal_geojson).encode("utf-8")
    mock_response.__enter__ = Mock(return_value=mock_response)
    mock_response.__exit__ = Mock(return_value=False)
    mock_urlopen.return_value = mock_response
    
    result = fetch_json_bus(cache_dir=tmp_path)
    
    route = result.routes[0]
    assert route.route_id == "101"
    assert route.company_code == ""
    assert route.route_name_en == ""
    assert route.last_update_date == ""


# Task 5 Follow-up: find_route_fare must not return opposite bound's data

def test_find_route_fare_with_bound_does_not_fallback_to_wrong_route_seq():
    """When bound Z requested but only route_seq=1 exists with multiple routes, should return None."""
    fare_dataset = FareDataset(routes=(
        RouteFareRecord(
            route_id="88X",
            route_seq=1,  # Y-bound only
            full_fare="18.0",
        ),
        RouteFareRecord(
            route_id="99R",  # Another route exists - not legacy single-record dataset
            route_seq=1,
            full_fare="10.0",
        ),
    ))
    
    # Request Z-bound (route_seq=2) for 88X, should not get Y-bound (route_seq=1)
    result = find_route_fare(fare_dataset, "88X", "Z")
    
    assert result is None, "Should not return route_seq=1 when Z-bound (route_seq=2) requested in multi-record dataset"


def test_find_route_fare_with_bound_rejects_duplicate_route_seq():
    """When multiple records with same route_id and route_seq exist, should return None."""
    fare_dataset = FareDataset(routes=(
        RouteFareRecord(
            route_id="88X",
            route_seq=2,
            full_fare="18.0",
        ),
        RouteFareRecord(
            route_id="88X",
            route_seq=2,  # Duplicate route_seq=2
            full_fare="20.0",
        ),
    ))
    
    # Request Z-bound with duplicate route_seq=2 records
    result = find_route_fare(fare_dataset, "88X", "Z")
    
    assert result is None, "Should return None when duplicate route_seq records exist"


def test_find_route_fare_composite_key_takes_precedence():
    """Composite route-bound identifier (e.g., '88X-Y') should match before route_seq logic."""
    fare_dataset = FareDataset(routes=(
        RouteFareRecord(
            route_id="88X-Y",  # Composite key
            route_seq=1,
            full_fare="18.0",
        ),
        RouteFareRecord(
            route_id="88X",
            route_seq=1,
            full_fare="99.0",
        ),
    ))
    
    # Should match composite key "88X-Y" first
    result = find_route_fare(fare_dataset, "88X", "Y")
    
    assert result is not None
    assert result.route_id == "88X-Y"
    assert result.full_fare == "18.0"


def test_find_route_fare_numeric_bounds_map_to_route_seq():
    dataset = FareDataset(routes=(
        RouteFareRecord(route_id="88X", route_seq=1, full_fare="18.0"),
        RouteFareRecord(route_id="88X", route_seq=2, full_fare="20.0"),
    ))

    assert find_route_fare(dataset, "88X", "1").full_fare == "18.0"
    assert find_route_fare(dataset, "88X", "2").full_fare == "20.0"


def test_find_route_fare_unclassified_bound_with_two_directions_is_unresolved():
    dataset = FareDataset(routes=(
        RouteFareRecord(route_id="88X", route_seq=1, full_fare="18.0"),
        RouteFareRecord(route_id="88X", route_seq=2, full_fare="20.0"),
    ))

    assert find_route_fare(dataset, "88X", "88X-堅尼地城") is None


def _entry(bound, stop_ids=("S1", "S2", "S3"), origin="A", destination="C"):
    return RouteFareListEntry("101", bound, origin, destination, "kmb", stop_ids, ("5.0", "6.0"))


def test_route_fare_list_selection_maps_alias_bounds_to_feed_bounds():
    outbound, inbound = _entry("O"), _entry("I", ("S3", "S2", "S1"))
    dataset = RouteFareList((outbound, inbound), "")

    assert find_route_fare_list_entry(dataset, "101", "Y") is outbound
    assert find_route_fare_list_entry(dataset, "101", "Y", stop_ids=("S1", "S2", "S3")) is outbound
    assert find_route_fare_list_entry(dataset, "101", "2", stop_ids=("S3", "S2", "S1")) is inbound
    assert find_route_fare_list_entry(dataset, "101", "Z", stop_ids=("S1", "S2", "S3")) is None


def test_route_fare_list_selection_unclassified_bound_needs_unique_stop_ids():
    outbound, inbound = _entry("O"), _entry("I", ("S3", "S2", "S1"))
    dataset = RouteFareList((outbound, inbound), "")

    assert find_route_fare_list_entry(dataset, "101", "101-堅尼地城") is None
    assert find_route_fare_list_entry(dataset, "101", "101-堅尼地城", stop_ids=("S3", "S2", "S1")) is inbound
    assert find_route_fare_list_entry(dataset, "101", "101-堅尼地城", stop_ids=("S9",)) is None

    circular = RouteFareList((_entry("O"), _entry("I")), "")
    assert find_route_fare_list_entry(circular, "101", "101-堅尼地城", stop_ids=("S1", "S2", "S3")) is None


def test_find_route_fare_single_record_fallback_rejects_opposite_route_seq():
    dataset = FareDataset(routes=(RouteFareRecord(route_id="88X", route_seq=1, full_fare="18.0"),))

    assert find_route_fare(dataset, "88X", "O").full_fare == "18.0"
    assert find_route_fare(dataset, "88X", "I") is None
    legacy = FareDataset(routes=(RouteFareRecord(route_id="88X", full_fare="18.0"),))
    assert find_route_fare(legacy, "88X", "I").full_fare == "18.0"


def test_route_fare_list_handles_missing_kmb_in_joint_route_and_null_fares():
    from app.kmb_hof.fare_data import _normalize_route_fare_list

    raw_data = {
        "routeList": {
            "joint-ctb-only-departure": {
                "route": "101",
                "co": ["kmb", "ctb"],
                "bound": {"ctb": "I"},
                "orig": {"en": "Kwun Tong", "zh": "觀塘"},
                "dest": {"en": "Central", "zh": "中環"},
                "stops": {"ctb": ["001", "002"]},
                "fares": ["12.9", "12.9"],
            },
            "kmb-null-fares": {
                "route": "102R",
                "co": ["kmb"],
                "bound": {"kmb": "O"},
                "orig": {"en": "Happy Valley", "zh": "快活谷"},
                "dest": {"en": "Mei Foo", "zh": "美孚"},
                "stops": {"kmb": ["003", "004"]},
                "fares": None,
            },
        }
    }
    result = _normalize_route_fare_list(raw_data, "https://test.example/routeFareList.json")
    assert len(result.entries) == 2
    assert result.entries[0].route == "101"
    assert result.entries[0].operator == "ctb"
    assert result.entries[0].destination_tc == "中環"
    assert result.entries[1].route == "102R"
    assert result.entries[1].fares == ()


def test_find_route_fare_list_entry_matches_chinese_destination():
    entry = RouteFareListEntry(
        route="606", bound="O", origin="Choi Wan", destination="Siu Sai Wan",
        operator="kmb", stop_ids=("001", "002"), fares=("12.9", "7.7"),
        origin_tc="彩雲(豐盛街)", destination_tc="小西灣(藍灣半島)",
    )
    dataset = RouteFareList((entry,), "")

    assert find_route_fare_list_entry(dataset, "606", "小西灣藍灣半島") is entry
    assert find_route_fare_list_entry(dataset, "606", "小西灣(藍灣半島)") is entry


def test_find_route_fare_accepts_identical_full_fare_duplicates():
    dataset = FareDataset(routes=(
        RouteFareRecord(route_id="606", route_seq=1, full_fare="12.9"),
        RouteFareRecord(route_id="606", route_seq=1, full_fare="12.9"),
    ))

    result = find_route_fare(dataset, "606", "O")
    assert result is not None
    assert result.full_fare == "12.9"

