"""The Godot backend: scenes, Slate's text metrics, and (when Godot, Chrome and the Unreal
checkout are available) the layout measured against Unreal's."""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from bhui import godot, project  # noqa: E402

GODOT_BIN = os.environ.get("BHUI_GODOT")
UNREAL = os.environ.get("BHUI_UNREAL", os.path.join(os.path.dirname(project.REPO), "unreal-plugin"))
HARNESS = os.path.join(project.REPO, "godot-harness")
FONTS = os.path.join(project.UI_DIR, "fonts")
LAYOUT_TOLERANCE_PX = 1.0
RENDER_TIMEOUT_S = 120


class ScenesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.proj = project.Project.load()
        godot.write(cls.proj, cls.tmp.name)
        cls.gen = os.path.join(cls.tmp.name, godot.ADDON, "generated")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def scene(self, asset):
        with open(os.path.join(self.gen, asset + ".tscn"), encoding="utf-8") as fh:
            return fh.read()

    def test_every_element_becomes_one_uniquely_named_node(self):
        for asset in self.proj.assets:
            names = re.findall(r'^\[node name="([^"]+)"', self.scene(asset.name), re.M)
            expected = [asset.name] + [e.get("name") for e in asset.elements()]
            self.assertEqual(names, expected, asset.name)

    def test_box_paint_and_text_fonts(self):
        scene = self.scene("BH_AttachmentRow")
        row = scene[scene.index('[sub_resource type="StyleBoxFlat" id="box_Row"]'):]
        self.assertIn("corner_radius_top_left = 10", row.split("\n\n")[0])
        self.assertIn("opentype_features = {1801810542: 0}", scene)  # no kerning, as Slate

    def test_wrap_anywhere_breaks_only_words_too_long_for_a_line(self):
        # Slate's AllowPerCharacterWrapping: Godot's AUTOWRAP_WORD_SMART, not AUTOWRAP_ARBITRARY.
        scene = self.scene("BH_ReportScreen")
        node = scene[scene.index('[node name="DescriptionInput"'):].split("\n\n")[0]
        self.assertIn("autowrap_mode = 3", node)
        self.assertIn('"break_words": true', node)

    def test_styles_table_has_theme_bindings_and_states(self):
        with open(os.path.join(self.gen, "bh_styles.json"), encoding="utf-8") as fh:
            table = json.load(fh)
        self.assertIn(["Row", "background", "--bh-surface"], table["bindings"]["BH_AttachmentRow"])
        # .check-mark sets a fixed colour over Text's themed one, so the theme must not touch it.
        self.assertNotIn(["CheckMark", "color", "--bh-text"], table["bindings"]["BH_AttachmentRow"])
        focused = [s for s in table["states"] if s["classes"] == ["row--focused"]]
        self.assertEqual(focused[0]["decls"][0], ["background", None, "--bh-surface-hi"])


class TextMetricsTest(unittest.TestCase):
    def test_slate_line_height_ppem_and_spacing(self):
        barlow = godot.font_metrics(os.path.join(FONTS, "Barlow-Regular.ttf"))
        self.assertEqual(godot.text_metrics(barlow, 24, 0.0), {"ppem": 24, "line_height": 29, "spacing": 0})
        semi = godot.font_metrics(os.path.join(FONTS, "BarlowSemiCondensed-Bold.ttf"))
        self.assertEqual(godot.text_metrics(semi, 24, 0.056)["spacing"], 1)   # the kicker
        self.assertEqual(godot.text_metrics(semi, 38, 0.010)["spacing"], 0)   # truncated, as Slate


@unittest.skipUnless(GODOT_BIN and os.path.isdir(os.path.join(UNREAL, "widgets")),
                     "set BHUI_GODOT to a Godot 4.7 binary; needs ../unreal-plugin and Chrome")
class LayoutAgainstUnrealTest(unittest.TestCase):
    def test_every_asset_lays_out_as_unreal_within_a_pixel(self):
        sys.path.insert(0, os.path.join(project.REPO, "tools"))
        import compare_godot
        proj = project.Project.load()
        godot.write(proj, HARNESS)
        subprocess.run([GODOT_BIN, "--headless", "--path", HARNESS, "--import"],
                       capture_output=True, timeout=RENDER_TIMEOUT_S)
        with tempfile.TemporaryDirectory() as out:
            for asset in proj.assets:
                subprocess.run([GODOT_BIN, "--path", HARNESS, "-s", "render.gd", "--",
                                "--scene=" + asset.name, "--out=" + out],
                               check=True, capture_output=True, timeout=RENDER_TIMEOUT_S)
                with open(os.path.join(out, asset.name + ".geometry.json"), encoding="utf-8") as fh:
                    mine = json.load(fh)
                rows = compare_godot.compare(compare_godot.preview_rects(UNREAL, asset.name, "1920x1080"), mine)
                worst = rows[0]
                self.assertLessEqual(worst[0], LAYOUT_TOLERANCE_PX, "%s: %s" % (asset.name, worst))


if __name__ == "__main__":
    unittest.main()
