"""The UMG backend against the Unreal plugin's committed widgets, and the portability rules."""

import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from bhui import project, resolve, sheet, markup, umg, vocab  # noqa: E402

UNREAL = os.environ.get("BHUI_UNREAL", os.path.join(os.path.dirname(project.REPO), "unreal-plugin"))
HAS_UNREAL = os.path.isdir(os.path.join(UNREAL, "widgets"))
FONTS = resolve.Fonts({"families": {"barlow": {"umg": "/Script/Engine.Font'/X/Barlow.Barlow'",
                                               "faces": {"regular": "a.ttf", "bold": "b.ttf"}}}})
BASE_CSS = ":root { --bh-text: #FFFFFF; }\nText { font-family: barlow; font-size: 24; color: var(--bh-text); }\n"


def check(markup_body, css=""):
    asset = markup.parse('<Widget asset="T" styles="T.bhui.css" umg.parent="P">%s</Widget>' % markup_body, "T")
    resolve.check_asset(sheet.parse(BASE_CSS + css, "T.bhui.css"), FONTS, asset)


@unittest.skipUnless(HAS_UNREAL, "needs the unreal-plugin checkout next to this repo (or BHUI_UNREAL)")
class UmgGateTest(unittest.TestCase):
    def test_generated_markup_compiles_to_the_committed_json_and_styles(self):
        self.assertEqual(project.Project.load().umg_gate(UNREAL), [])

    def test_a_changed_value_fails_the_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            ui = os.path.join(tmp, "ui")
            shutil.copytree(project.UI_DIR, ui)
            path = os.path.join(ui, "BH_Widgets.bhui.css")
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            self.assertIn("font-size: 48;", text)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text.replace("font-size: 48;", "font-size: 50;", 1))
            stale = project.Project.load(ui).umg_gate(UNREAL)
            self.assertTrue(any("BH_ReportScreen.json is out of date" in s for s in stale), stale)


class PortabilityTest(unittest.TestCase):
    def test_box_with_a_child_needs_padding(self):
        with self.assertRaisesRegex(resolve.PortabilityError, "needs padding"):
            check('<Box name="B" background="#000000"><Space name="S"/></Box>')
        check('<Box name="B" padding="0" background="#000000"><Space name="S"/></Box>')

    def test_box_needs_background(self):
        with self.assertRaisesRegex(resolve.PortabilityError, "needs background"):
            check('<Box name="B"/>')

    def test_rounded_box_needs_radius(self):
        with self.assertRaisesRegex(resolve.PortabilityError, "needs radius"):
            check('<Box name="B" background="#000000" border-width="3"/>')
        check('<Box name="B" background="#000000" border-width="3" radius="pill"/>')

    def test_centring_with_unequal_margins_is_refused(self):
        with self.assertRaisesRegex(resolve.PortabilityError, "unequal margins"):
            check('<Stack name="S"><Space name="X" align-y="center" margin="0 10 0 9"/></Stack>')
        check('<Stack name="S"><Space name="X" align-y="end" margin="0 10 0 9"/></Stack>')

    def test_centring_inside_unequal_box_padding_is_refused(self):
        with self.assertRaisesRegex(resolve.PortabilityError, "unequal padding"):
            check('<Box name="B" background="#000000" padding="0 0 0 54" content-y="center"><Space name="S"/></Box>')

    def test_runtime_class_in_markup_is_refused(self):
        with self.assertRaisesRegex(resolve.PortabilityError, "runtime state class"):
            check('<Box name="B" background="#000000" class="row--on"/>', "Box.row--on { background: #FFFFFF; }")

    def test_text_needs_a_resolved_font_and_an_existing_face(self):
        with self.assertRaisesRegex(resolve.PortabilityError, "medium face"):
            check('<Text name="T" font-weight="medium">x</Text>')
        with self.assertRaisesRegex(resolve.PortabilityError, "font-family does not resolve"):
            asset = markup.parse('<Widget asset="T" styles="s"><Text name="T">x</Text></Widget>', "T")
            resolve.check_asset(sheet.parse("", "s"), FONTS, asset)

    def test_unknown_property_suggests_a_name(self):
        with self.assertRaisesRegex(vocab.VocabError, "did you mean 'margin'"):
            check('<Space name="S" margn="4"/>')


class ConversionTest(unittest.TestCase):
    def test_font_size_and_letter_spacing_round_trip(self):
        for px, pt in (("24", "18"), ("38", "28.5"), ("17", "12.75")):
            self.assertEqual(vocab.PROPERTIES["font-size"]["Text"][1][0](px), pt)
            self.assertEqual(vocab.PROPERTIES["font-size"]["Text"][1][1](pt), px)
        to_umg, from_umg = vocab.PROPERTIES["letter-spacing"]["Text"][1]
        self.assertEqual(to_umg("0.056em"), "56")
        self.assertEqual(from_umg("56"), "0.056em")
        with self.assertRaisesRegex(vocab.VocabError, "1/1000 em"):
            to_umg("0.0565em")

    def test_box_background_follows_the_shape(self):
        css = sheet.parse(BASE_CSS, "s")
        asset = markup.parse('<Widget asset="T" styles="s.bhui.css" umg.parent="P"><Stack name="R">'
                             '<Box name="Plain" background="#000000"/>'
                             '<Box name="Round" background="#000000" radius="4"/></Stack></Widget>', "T")
        out = umg.compile_asset(css, FONTS, asset)
        self.assertIn('name="Plain" BrushColor="#000000"', out)
        round_box = out[out.index('name="Round"'):]
        for expected in ('Background.TintColor="#000000"', 'Background.OutlineSettings.CornerRadii="4"',
                         'Background.DrawAs="RoundedBox"', 'Background.OutlineSettings.RoundingType="FixedRadius"'):
            self.assertIn(expected, round_box)
        self.assertNotIn("BrushColor", round_box)


if __name__ == "__main__":
    unittest.main()
