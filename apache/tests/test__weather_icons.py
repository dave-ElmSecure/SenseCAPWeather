"""Tests for apache/cgi-bin/_weather_icons.py.

Covers render_icon(): known vs. unknown icon keys, the default/custom size
attributes, and the optional rotation style attribute.
"""
import unittest

import testutil  # noqa: F401

import _weather_icons as weather_icons


class RenderIconTests(unittest.TestCase):
    """Unit tests for _weather_icons.render_icon()."""

    def test_known_key_renders_its_body(self):
        """A recognized icon key must render as an <svg>...</svg> containing that key's own body markup."""
        svg = weather_icons.render_icon("sun")
        self.assertIn("<svg", svg)
        self.assertIn("</svg>", svg)
        self.assertIn(weather_icons._ICON_BODIES["sun"], svg)

    def test_unknown_key_falls_back_to_circle(self):
        """An unrecognized icon key must fall back to the generic "circle" icon body rather than raising."""
        svg = weather_icons.render_icon("not-a-real-icon")
        self.assertIn(weather_icons._ICON_BODIES["circle"], svg)

    def test_size_is_applied_to_width_and_height(self):
        """An explicit `size` argument must set both the width and height attributes to that value."""
        svg = weather_icons.render_icon("sun", size=42)
        self.assertIn('width="42"', svg)
        self.assertIn('height="42"', svg)

    def test_default_size(self):
        """With no `size` argument, the icon must render at the default 28px width."""
        svg = weather_icons.render_icon("sun")
        self.assertIn('width="28"', svg)

    def test_rotation_adds_inline_transform(self):
        """A `rotation` argument must add an inline `transform: rotate(<deg>deg)` style."""
        svg = weather_icons.render_icon("compass", rotation=90)
        self.assertIn("style=\"transform: rotate(90deg)\"", svg)

    def test_no_rotation_omits_style_attribute(self):
        """With no `rotation` argument, the rendered markup must have no `style=` attribute at all."""
        svg = weather_icons.render_icon("compass")
        self.assertNotIn("style=", svg)


if __name__ == "__main__":
    unittest.main()
