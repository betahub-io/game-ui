"""The ui/ directory as a whole: assets, their stylesheet, fonts."""

import glob
import importlib
import json
import os
import shutil
import sys
import tempfile

from . import markup, migrate_umg, resolve, sheet, umg

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UI_DIR = os.path.join(REPO, "ui")
FONTS_JSON = os.path.join(UI_DIR, "fonts", "fonts.json")
UNREAL_WIDGETS = "widgets"
UNREAL_TOOLS = "tools"
UNREAL_STYLES_INL = os.path.join("Source", "BetaHubBugReporter", "Private", "Generated", "BH_WidgetStyles.inl")


class Project:
    def __init__(self, ui_dir, assets, sheets, fonts):
        self.ui_dir = ui_dir
        self.assets = assets
        self.sheets = sheets
        self.fonts = fonts

    @classmethod
    def load(cls, ui_dir=UI_DIR):
        assets = markup.load_dir(ui_dir)
        sheets = {}
        for asset in assets:
            if asset.styles not in sheets:
                with open(os.path.join(ui_dir, asset.styles), encoding="utf-8") as fh:
                    sheets[asset.styles] = sheet.parse(fh.read(), asset.styles)
        with open(os.path.join(ui_dir, "fonts", "fonts.json"), encoding="utf-8") as fh:
            fonts = resolve.Fonts(json.load(fh))
        return cls(ui_dir, assets, sheets, fonts)

    def sheet_of(self, asset):
        return self.sheets[asset.styles]

    def assets_of(self, styles):
        return [a for a in self.assets if a.styles == styles]

    def check(self):
        for asset in self.assets:
            resolve.check_asset(self.sheet_of(asset), self.fonts, asset)

    def write_umg(self, out_dir):
        self.check()
        os.makedirs(out_dir, exist_ok=True)
        written = []
        for styles, sh in self.sheets.items():
            path = os.path.join(out_dir, umg.styles_name(styles))
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(umg.compile_styles(sh, self.assets_of(styles), self.fonts))
            written.append(path)
        for asset in self.assets:
            path = os.path.join(out_dir, asset.name + umg.UMG_MARKUP_SUFFIX)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(umg.compile_asset(self.sheet_of(asset), self.fonts, asset))
            written.append(path)
        return written

    def umg_gate(self, unreal_dir):
        """Problems, empty when the generated markup compiles to exactly the plugin's committed
        widget JSON and runtime style table. Reads the plugin, changes nothing in it."""
        tools = os.path.join(unreal_dir, UNREAL_TOOLS)
        sys.path.insert(0, tools)
        try:
            umg_markup = importlib.import_module("umg_markup")
        finally:
            sys.path.remove(tools)
        with tempfile.TemporaryDirectory() as tmp:
            self.write_umg(tmp)
            for asset in self.assets:
                shutil.copy(os.path.join(unreal_dir, UNREAL_WIDGETS, asset.name + ".json"), tmp)
            return umg_markup.check(tmp, styles_out=os.path.join(unreal_dir, UNREAL_STYLES_INL))


def migrate(unreal_dir, ui_dir=UI_DIR):
    with open(os.path.join(ui_dir, "fonts", "fonts.json"), encoding="utf-8") as fh:
        fonts = resolve.Fonts(json.load(fh))
    return migrate_umg.migrate_dir(os.path.join(unreal_dir, UNREAL_WIDGETS), ui_dir, fonts)
