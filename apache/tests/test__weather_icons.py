import unittest

import testutil  # noqa: F401

import _weather_icons as weather_icons


class RenderIconTests(unittest.TestCase):
    def test_known_key_renders_its_body(self):
        svg = weather_icons.render_icon("sun")
        self.assertIn("<svg", svg)
        self.assertIn("</svg>", svg)
        self.assertIn(weather_icons._ICON_BODIES["sun"], svg)

    def test_unknown_key_falls_back_to_circle(self):
        svg = weather_icons.render_icon("not-a-real-icon")
        self.assertIn(weather_icons._ICON_BODIES["circle"], svg)

    def test_size_is_applied_to_width_and_height(self):
        svg = weather_icons.render_icon("sun", size=42)
        self.assertIn('width="42"', svg)
        self.assertIn('height="42"', svg)

    def test_default_size(self):
        svg = weather_icons.render_icon("sun")
        self.assertIn('width="28"', svg)

    def test_rotation_adds_inline_transform(self):
        svg = weather_icons.render_icon("compass", rotation=90)
        self.assertIn("style=\"transform: rotate(90deg)\"", svg)

    def test_no_rotation_omits_style_attribute(self):
        svg = weather_icons.render_icon("compass")
        self.assertNotIn("style=", svg)


if __name__ == "__main__":
    unittest.main()
