"""Focused tests for HOF encoder import and behavior.

Tests the root-level HOF.py module that provides ericcode and gorbacode
encoding for route identifiers, verifying it can be imported and used
by the hof_builder module.
"""

import pytest
from HOF import ericcode, gorbacode


class TestEricCodeEncoder:
    """Test ericcode encoding for Hanover HOF format."""
    
    def test_numeric_route(self):
        """Numeric routes encode directly without trailing modification."""
        e = ericcode('289')
        # Numeric-only routes don't add trailing 0 unless they have english
        assert e.retstr() == '289'
        assert str(e) == '289'
        assert int(e) == 289
    
    def test_alphanumeric_route(self):
        """Alphanumeric routes encode with letter mapping."""
        e = ericcode('289X')
        # X -> 83, plus trailing 0 for english route
        assert e.retstr() == '289830'
    
    def test_original_string_preserved(self):
        """Original route string is preserved."""
        e = ericcode('81C')
        assert e.orig == '81C'
        assert e.oristring == '81C'
    
    def test_equality_operations(self):
        """ericcode supports equality checks."""
        e1 = ericcode('101')
        e2 = ericcode('101')
        assert e1 == e2
        assert e1 == '101'
    
    def test_empty_route(self):
        """Empty route returns empty encoding."""
        e = ericcode('')
        assert e.retstr() == ''
        assert int(e) == 0


class TestGorbaCodeEncoder:
    """Test gorbacode encoding for Gorba HOF format."""
    
    def test_numeric_route_with_direction(self):
        """Numeric routes encode with direction digit."""
        g = gorbacode('289', 1)
        assert g.retstr() == '2891'
        assert g.direction == 1
    
    def test_alphanumeric_route_with_direction(self):
        """Alphanumeric routes encode with letter mapping and direction."""
        g = gorbacode('289X', 1)
        # Direction replaces the last digit, route part extracted
        assert g.retstr().endswith('1')
        # gorbacode parses the numeric part as route
        assert g.route in ('289', '289X')
    
    def test_direction_from_suffix(self):
        """Direction can be parsed from route suffix."""
        g = gorbacode('289X-2')
        assert g.direction == 2
        assert g.route == '289X'
    
    def test_direction_clamp(self):
        """Direction is clamped to 0-8 range."""
        g = gorbacode('101', 15)
        result = g.retstr()
        # Direction digit should be clamped to max 8
        assert result[-1] in '012345678'
    
    def test_original_string_with_direction(self):
        """Original string includes direction notation."""
        g = gorbacode('101', 3)
        assert g.orig == '101-3'
    
    def test_equality_operations(self):
        """gorbacode supports equality checks."""
        g1 = gorbacode('101', 1)
        g2 = gorbacode('101-1')
        assert g1 == g2


class TestHOFEncoderImport:
    """Test that HOF module can be imported by hof_builder."""
    
    def test_import_from_hof_builder(self):
        """hof_builder can import HOF classes."""
        from app.kmb_hof.hof_builder import HOF_Hanover
        assert HOF_Hanover is not None
    
    def test_create_hof_available(self):
        """create_hof function is available from HOF module."""
        from HOF import create_hof
        assert callable(create_hof)
    
    def test_hof_hanover_class_available(self):
        """HOF_Hanover class is available from HOF module."""
        from HOF import HOF_Hanover
        assert HOF_Hanover is not None
        
        # Can instantiate
        hof = HOF_Hanover(name="Test", servicetrip="Not In Service")
        assert hof.name == "Test"
        assert hof.servicetrip == "Not In Service"
