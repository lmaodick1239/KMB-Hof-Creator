"""Stop-name compatibility markers and independent page/field separators."""

import pytest

from app.kmb_hof.stop_names import StopNameMarkers, StopNameParseError, parse_stop_name_markers, split_fields, split_pages


@pytest.mark.parametrize(
    "text, expected",
    [
        ("", StopNameMarkers()),
        ("Central Station", StopNameMarkers(clean_name="Central Station")),
        ("#Central Station", StopNameMarkers(autoskip=True, clean_name="Central Station")),
        ("Central*2", StopNameMarkers(page_count=2, clean_name="Central")),
        ("Central&", StopNameMarkers(word_difference=6, clean_name="Central")),
        ("Central$", StopNameMarkers(word_difference=8, clean_name="Central")),
        ("Central%", StopNameMarkers(english_multiline=True, clean_name="Central")),
        ("#Central*3$%", StopNameMarkers(True, 3, 8, True, "Central")),
        ("#Central*5&%", StopNameMarkers(True, 5, 6, True, "Central")),
        ("Central*2&", StopNameMarkers(page_count=2, word_difference=6, clean_name="Central")),
        ("Star*5*Station*2", StopNameMarkers(page_count=2, clean_name="Star*5*Station")),
        ("Stop*999", StopNameMarkers(page_count=999, clean_name="Stop")),
        ("#中環*2&%", StopNameMarkers(True, 2, 6, True, "中環")),
        ("#Central (MTR)@Station*2", StopNameMarkers(True, 2, clean_name="Central (MTR)@Station")),
        ("Central@Admiralty|Wan Chai", StopNameMarkers(clean_name="Central@Admiralty|Wan Chai")),
        ("#Central@Admiralty|Wan Chai*2&%", StopNameMarkers(True, 2, 6, True, "Central@Admiralty|Wan Chai")),
        ("#  Central  Station  *2", StopNameMarkers(True, 2, clean_name="  Central  Station  ")),
        # Suffixes are processed once, from right to left; earlier markers remain literal.
        ("Name$&", StopNameMarkers(word_difference=6, clean_name="Name$")),
        ("Stop%$*2", StopNameMarkers(page_count=2, clean_name="Stop%$")),
    ],
)
def test_parse_stop_name_markers(text, expected):
    assert parse_stop_name_markers(text) == expected


@pytest.mark.parametrize(
    "text, message",
    [
        ("Central*", "missing number"),
        ("Central*abc", "Invalid page count"),
        ("Central*2.5", "Invalid page count"),
        ("Central*0", "must be positive"),
        ("Central*-1", "must be positive"),
    ],
)
def test_invalid_page_counts_raise_parse_errors(text, message):
    with pytest.raises(StopNameParseError, match=message):
        parse_stop_name_markers(text)


@pytest.mark.parametrize(
    "text, pages, fields",
    [
        ("", [], []),
        ("Single", ["Single"], ["Single"]),
        ("Page1@Page2@Page3", ["Page1", "Page2", "Page3"], ["Page1@Page2@Page3"]),
        ("Field1|Field2|Field3", ["Field1|Field2|Field3"], ["Field1", "Field2", "Field3"]),
        ("Page1@@Page3", ["Page1", "", "Page3"], ["Page1@@Page3"]),
        ("Field1||Field3", ["Field1||Field3"], ["Field1", "", "Field3"]),
        ("Page1@Page2|Field1|Field2", ["Page1", "Page2|Field1|Field2"], ["Page1@Page2", "Field1", "Field2"]),
    ],
)
def test_page_and_field_splitting_are_independent(text, pages, fields):
    assert split_pages(text) == pages
    assert split_fields(text) == fields
