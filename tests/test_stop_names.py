"""Tests for stop-name marker parsing and page/field separation."""

import pytest

from app.kmb_hof.stop_names import (
    StopNameError,
    StopNameMarkers,
    StopNameParseError,
    parse_stop_name_markers,
    split_fields,
    split_pages,
)


def test_autoskip_prefix():
    """Test # prefix marks stop as autoskip."""
    result = parse_stop_name_markers("#Central Station")
    
    assert result.autoskip is True
    assert result.clean_name == "Central Station"
    assert result.page_count is None
    assert result.word_difference is None
    assert result.english_multiline is False


def test_page_count_suffix():
    """Test *N suffix marks page count."""
    result = parse_stop_name_markers("Central*2")
    
    assert result.autoskip is False
    assert result.page_count == 2
    assert result.clean_name == "Central"


def test_six_word_difference_marker():
    """Test & suffix marks 6-word difference."""
    result = parse_stop_name_markers("Central&")
    
    assert result.word_difference == 6
    assert result.clean_name == "Central"


def test_eight_word_difference_marker():
    """Test $ suffix marks 8-word difference."""
    result = parse_stop_name_markers("Central$")
    
    assert result.word_difference == 8
    assert result.clean_name == "Central"


def test_english_multiline_marker():
    """Test % suffix marks English multiline."""
    result = parse_stop_name_markers("Central%")
    
    assert result.english_multiline is True
    assert result.clean_name == "Central"


def test_combined_markers():
    """Test multiple markers combined in correct order."""
    result = parse_stop_name_markers("#Central*3$%")
    
    assert result.autoskip is True
    assert result.page_count == 3
    assert result.word_difference == 8
    assert result.english_multiline is True
    assert result.clean_name == "Central"


def test_page_count_with_word_difference():
    """Test page count and word difference together."""
    result = parse_stop_name_markers("Central*2&")
    
    assert result.page_count == 2
    assert result.word_difference == 6
    assert result.clean_name == "Central"


def test_all_markers_combined():
    """Test all markers in expected order."""
    result = parse_stop_name_markers("#Central*5&%")
    
    assert result.autoskip is True
    assert result.page_count == 5
    assert result.word_difference == 6
    assert result.english_multiline is True
    assert result.clean_name == "Central"


def test_empty_string():
    """Test empty string returns empty markers."""
    result = parse_stop_name_markers("")
    
    assert result.autoskip is False
    assert result.page_count is None
    assert result.word_difference is None
    assert result.english_multiline is False
    assert result.clean_name == ""


def test_no_markers():
    """Test plain name without markers."""
    result = parse_stop_name_markers("Central Station")
    
    assert result.autoskip is False
    assert result.page_count is None
    assert result.word_difference is None
    assert result.english_multiline is False
    assert result.clean_name == "Central Station"


def test_page_count_missing_number_raises_error():
    """Test *N without number raises parse error."""
    with pytest.raises(StopNameParseError, match="missing number"):
        parse_stop_name_markers("Central*")


def test_page_count_invalid_number_raises_error():
    """Test *N with non-numeric value raises parse error."""
    with pytest.raises(StopNameParseError, match="Invalid page count"):
        parse_stop_name_markers("Central*abc")


def test_page_count_zero_raises_error():
    """Test *0 raises parse error."""
    with pytest.raises(StopNameParseError, match="must be positive"):
        parse_stop_name_markers("Central*0")


def test_page_count_negative_raises_error():
    """Test negative page count raises parse error."""
    with pytest.raises(StopNameParseError, match="must be positive"):
        parse_stop_name_markers("Central*-1")


def test_page_count_with_multiple_stars():
    """Test rightmost * is used for page count."""
    result = parse_stop_name_markers("Star*5*Station*2")
    
    # Should use last *
    assert result.page_count == 2
    assert result.clean_name == "Star*5*Station"


def test_autoskip_only():
    """Test autoskip prefix alone."""
    result = parse_stop_name_markers("#Stop")
    
    assert result.autoskip is True
    assert result.clean_name == "Stop"


def test_word_difference_eight():
    """Test $ for 8-word difference."""
    result = parse_stop_name_markers("Name$")
    
    assert result.word_difference == 8


def test_word_difference_six():
    """Test & for 6-word difference."""
    result = parse_stop_name_markers("Name&")
    
    assert result.word_difference == 6


def test_both_word_differences_uses_last():
    """Test if both $ and & present, rightmost wins."""
    # This is actually invalid per spec, but test current behavior
    result = parse_stop_name_markers("Name$&")
    
    # & is rightmost, so it's processed first
    assert result.word_difference == 6
    # $ remains in clean name
    assert result.clean_name == "Name$"


def test_page_count_large_number():
    """Test large page count is accepted."""
    result = parse_stop_name_markers("Stop*999")
    
    assert result.page_count == 999
    assert result.clean_name == "Stop"


def test_chinese_characters_with_markers():
    """Test Chinese stop names with markers."""
    result = parse_stop_name_markers("#中環*2&%")
    
    assert result.autoskip is True
    assert result.page_count == 2
    assert result.word_difference == 6
    assert result.english_multiline is True
    assert result.clean_name == "中環"


def test_special_characters_in_name():
    """Test stop names with special characters."""
    result = parse_stop_name_markers("#Central (MTR)@Station*2")
    
    assert result.autoskip is True
    assert result.page_count == 2
    # @ and () are part of the name, not separators at this layer
    assert result.clean_name == "Central (MTR)@Station"


def test_pipe_not_interpreted_as_marker():
    """Test | is not interpreted as marker (it's a field separator)."""
    result = parse_stop_name_markers("Central|Admiralty")
    
    # | should remain in clean name
    assert result.clean_name == "Central|Admiralty"


def test_at_sign_not_interpreted_as_marker():
    """Test @ is not interpreted as marker (it's a page separator)."""
    result = parse_stop_name_markers("Central@Admiralty")
    
    # @ should remain in clean name
    assert result.clean_name == "Central@Admiralty"


def test_split_pages_single_page():
    """Test split_pages with single page."""
    result = split_pages("Single Page")
    
    assert result == ["Single Page"]


def test_split_pages_multiple_pages():
    """Test split_pages with multiple pages."""
    result = split_pages("Page1@Page2@Page3")
    
    assert result == ["Page1", "Page2", "Page3"]


def test_split_pages_empty_string():
    """Test split_pages with empty string."""
    result = split_pages("")
    
    assert result == []


def test_split_pages_with_empty_pages():
    """Test split_pages with empty pages between separators."""
    result = split_pages("Page1@@Page3")
    
    assert result == ["Page1", "", "Page3"]


def test_split_fields_single_field():
    """Test split_fields with single field."""
    result = split_fields("Single Field")
    
    assert result == ["Single Field"]


def test_split_fields_multiple_fields():
    """Test split_fields with multiple fields."""
    result = split_fields("Field1|Field2|Field3")
    
    assert result == ["Field1", "Field2", "Field3"]


def test_split_fields_empty_string():
    """Test split_fields with empty string."""
    result = split_fields("")
    
    assert result == []


def test_split_fields_with_empty_fields():
    """Test split_fields with empty fields between separators."""
    result = split_fields("Field1||Field3")
    
    assert result == ["Field1", "", "Field3"]


def test_split_pages_and_fields_independence():
    """Test page and field splitting are independent operations."""
    # A string with both separators
    text = "Page1@Page2|Field1|Field2"
    
    pages = split_pages(text)
    assert len(pages) == 2
    assert pages[0] == "Page1"
    assert pages[1] == "Page2|Field1|Field2"
    
    fields = split_fields(text)
    assert len(fields) == 3
    assert fields[0] == "Page1@Page2"
    assert fields[1] == "Field1"
    assert fields[2] == "Field2"


def test_marker_parsing_preserves_separators():
    """Test marker parsing doesn't affect @ and | separators."""
    result = parse_stop_name_markers("#Central@Admiralty|Wan Chai*2&%")
    
    assert result.autoskip is True
    assert result.page_count == 2
    assert result.word_difference == 6
    assert result.english_multiline is True
    # @ and | preserved in clean name
    assert result.clean_name == "Central@Admiralty|Wan Chai"


def test_complex_real_world_example():
    """Test complex real-world scenario with all features."""
    # Original name with markers
    marked = "#Central Ferry Piers*3$%"
    
    # Parse markers
    markers = parse_stop_name_markers(marked)
    assert markers.autoskip is True
    assert markers.page_count == 3
    assert markers.word_difference == 8
    assert markers.english_multiline is True
    assert markers.clean_name == "Central Ferry Piers"
    
    # If clean name had pages/fields, split them independently
    clean_with_pages = "Central@Admiralty"
    pages = split_pages(clean_with_pages)
    assert pages == ["Central", "Admiralty"]
    
    clean_with_fields = "Central|Central Station"
    fields = split_fields(clean_with_fields)
    assert fields == ["Central", "Central Station"]


def test_whitespace_handling():
    """Test whitespace in names is preserved."""
    result = parse_stop_name_markers("#  Central  Station  *2")
    
    assert result.autoskip is True
    assert result.page_count == 2
    # Whitespace preserved in clean name
    assert result.clean_name == "  Central  Station  "


def test_page_count_float_rejected():
    """Test page count with decimal is rejected."""
    with pytest.raises(StopNameParseError, match="Invalid page count"):
        parse_stop_name_markers("Central*2.5")


def test_marker_order_matters_for_suffixes():
    """Test suffix markers are processed right-to-left."""
    # Correct order: *N & $ %
    result = parse_stop_name_markers("Stop*2$%")
    assert result.page_count == 2
    assert result.word_difference == 8
    assert result.english_multiline is True
    
    # If markers appear in wrong order, they may be treated as part of name
    result2 = parse_stop_name_markers("Stop%$*2")
    # *2 is rightmost so processed first
    assert result2.page_count == 2
    # %$ are then leftover in name
    assert "%$" in result2.clean_name
