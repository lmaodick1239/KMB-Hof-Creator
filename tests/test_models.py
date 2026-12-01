"""Model normalization and deterministic stop identities."""

from uuid import UUID

import pytest

from app.kmb_hof.models import StopRecord, generate_busstop_uuid


@pytest.mark.parametrize(
    "name_tc, name_pth, expected",
    [
        ("中環", "中環碼頭", "中環碼頭"),
        ("中環碼頭", "中環", "中環碼頭"),
        ("中環", "中央", "中環"),
        ("", "中環", "中環"),
        ("中環", "", "中環"),
        ("", "", ""),
        ("中環", "Zhong Huan", "Zhong Huan"),
    ],
)
def test_stop_record_prefers_literal_longer_chinese_name(name_tc, name_pth, expected):
    stop = StopRecord("S001", name_tc=name_tc, name_pth=name_pth)
    assert stop.name_tc == expected
    assert stop.name_pth == name_pth


def test_stop_uuid_is_deterministic_and_distinguishes_name_display_and_salt():
    identity = generate_busstop_uuid("Victoria Park", "VICTORIA PARK")
    assert identity == generate_busstop_uuid("Victoria Park", "VICTORIA PARK")
    assert str(UUID(identity)) == identity
    assert len({
        identity,
        generate_busstop_uuid("Tsing Yi Station", "VICTORIA PARK"),
        generate_busstop_uuid("Victoria Park", "V.PARK"),
        generate_busstop_uuid("Victoria Park", "VICTORIA PARK", salt="second occurrence"),
    }) == 4
