"""Godot backend: bhui -> scenes (.tscn) laid out at run time by Slate's rules.

Writes under OUT/addons/betahub/ui/:
    generated/<Asset>.tscn   one scene per asset; every node carries its layout in metadata "bh"
    generated/bh_styles.json theme bindings and runtime states, for the styler
    runtime/*.gd             the layout engine (copied from runtime/godot/)
    fonts/                   the TTFs and their licences

Every value a scene needs is resolved here, UMG's defaults included (SPEC.md: defaults are UMG's),
so the runtime only lays out and paints.
"""

import json
import os
import shutil
import struct

from . import resolve, vocab
from .markup import children, classes, is_element

ADDON = os.path.join("addons", "betahub", "ui")
RES_ADDON = "res://addons/betahub/ui"
RUNTIME_SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "runtime", "godot")
WIDGET_SCRIPT = RES_ADDON + "/runtime/bh_widget.gd"

# UMG reference values (UE 5.3) the layout needs; see SPEC.md "Reference semantics".
UMG_BOX_PADDING = [4.0, 2.0, 4.0, 2.0]   # Border.Padding default
UMG_SPACER_SIZE = [1.0, 1.0]             # Spacer.Size default
UMG_IMAGE_SIZE = [32.0, 32.0]            # Image.Brush.ImageSize default
UMG_SCROLLBAR_THICKNESS = 9.0
SLATE_FONT_DPI = 96.0
POINTS_PER_INCH = 72.0
HEAD_FLAG_INTEGER_PPEM = 1 << 3
PILL_RADIUS = 9999                         # StyleBoxFlat clamps it to half the height
OPENTYPE_KERN = 0x6B65726E                 # 'kern'
# TextServer.AUTOWRAP_WORD; AUTOWRAP_WORD_SMART, which is Slate's AllowPerCharacterWrapping: whole
# words, and only a word too long for a line broken by character.
GODOT_AUTOWRAP = {"word": 2, "anywhere": 3}
GODOT_HALIGN = {"start": 0, "center": 1, "end": 2}
MOUSE_STOP, MOUSE_PASS, MOUSE_IGNORE = 0, 1, 2
X_ALIGN = {"fill": "fill", "start": "left", "center": "center", "end": "right"}
Y_ALIGN = {"fill": "fill", "start": "top", "center": "center", "end": "bottom"}
KIND = {"Stack": "stack", "Row": "row", "Column": "column", "Box": "box", "Size": "size",
        "Space": "space", "Text": "text", "Input": "input", "Image": "image", "Grid": "grid",
        "Scroll": "scroll"}


class GodotError(ValueError):
    pass


# ------------------------------------------------------------------ fonts

def _tables(path):
    with open(path, "rb") as fh:
        data = fh.read()
    count = struct.unpack(">H", data[4:6])[0]
    out = {}
    for i in range(count):
        tag, _, offset, length = struct.unpack(">4sIII", data[12 + 16 * i:28 + 16 * i])
        out[tag.decode("latin-1")] = data[offset:offset + length]
    return out


def font_metrics(path):
    t = _tables(path)
    ascent, descent, gap = struct.unpack(">hhh", t["hhea"][4:10])
    return {"upm": struct.unpack(">H", t["head"][18:20])[0],
            "integer_ppem": bool(struct.unpack(">H", t["head"][16:18])[0] & HEAD_FLAG_INTEGER_PPEM),
            "height": ascent - descent + gap, "kern_table": "kern" in t}


def _round_half_up(v):
    return int(v + 0.5)


def text_metrics(metrics, px, letter_spacing_em):
    """ppem, line height and letter spacing in whole pixels, as Slate computes them."""
    points = px * vocab.PT_PER_PX
    ppem = points * SLATE_FONT_DPI / POINTS_PER_INCH
    if metrics["integer_ppem"]:
        ppem = float(_round_half_up(ppem))
    if metrics["kern_table"]:
        raise GodotError("a face with a legacy kern table needs Slate's kerning, which the runtime lacks")
    thousandths = letter_spacing_em * vocab.LETTER_SPACING_UNIT
    return {"ppem": int(round(ppem)), "line_height": _round_half_up(metrics["height"] * ppem / metrics["upm"]),
            "spacing": int(thousandths * points / vocab.LETTER_SPACING_UNIT)}


# ---------------------------------------------------------------- values

def color(raw, where):
    raw = raw.strip()
    if not raw.startswith("#") or len(raw) not in (7, 9):
        raise GodotError("%s: %r is not #RRGGBB[AA]" % (where, raw))
    parts = [int(raw[i:i + 2], 16) / 255.0 for i in range(1, len(raw), 2)]
    if len(parts) == 3:
        parts.append(1.0)
    return "Color(%s)" % ", ".join(_num(p) for p in parts)


def _num(v):
    return vocab.fmt_number(v) if isinstance(v, float) else str(v)


def numbers(raw):
    return [float(x) for x in raw.split()]


def margin4(raw):
    n = numbers(raw)
    if len(n) == 1:
        return n * 4
    if len(n) == 2:
        return [n[0], n[1], n[0], n[1]]
    return n


def gd_value(v):
    """Python value -> Godot text resource syntax."""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return _num(float(v)) if isinstance(v, float) else str(v)
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, list):
        return "[" + ", ".join(gd_value(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{" + ", ".join("%s: %s" % (json.dumps(k), gd_value(x)) for k, x in v.items()) + "}"
    raise GodotError("no Godot form for %r" % (v,))


# ---------------------------------------------------------------- scene

class Scene:
    def __init__(self, asset, project, fonts_meta):
        self.asset = asset
        self.project = project
        self.sheet = project.sheet_of(asset)
        self.fonts_meta = fonts_meta
        self.ext = []        # (type, path, id)
        self.sub = []        # (type, id, [(key, value)])
        self.nodes = []      # (name, type, parent, [(key, value)])
        self.font_vars = {}

    def ext_id(self, kind, path):
        for k, p, i in self.ext:
            if p == path:
                return i
        i = "%d" % (len(self.ext) + 1)
        self.ext.append((kind, path, i))
        return i

    def sub_id(self, kind, sid, props):
        self.sub.append((kind, sid, props))
        return sid

    def props(self, node):
        resolved = resolve.resolved(self.sheet, node)
        return {p: self.sheet.resolve(v, "%s %s" % (self.asset.name, p)) for p, v in resolved.items()}

    def font_variation(self, family, weight, spacing):
        key = (family, weight, spacing)
        if key not in self.font_vars:
            face = self.project.fonts.families[family]["faces"][weight]
            ext = self.ext_id("FontFile", "%s/fonts/%s" % (RES_ADDON, face))
            sid = "font_%s_%s_%d" % (family.replace("-", "_"), weight, spacing)
            self.sub_id("FontVariation", sid, [("base_font", 'ExtResource("%s")' % ext),
                                               ("opentype_features", "{%d: 0}" % OPENTYPE_KERN),
                                               ("spacing_glyph", str(spacing))])
            self.font_vars[key] = sid
        return self.font_vars[key]

    def build(self):
        script = self.ext_id("Script", WIDGET_SCRIPT)
        self.nodes.append((self.asset.name, "Control", None, [
            ("mouse_filter", str(MOUSE_IGNORE)), ("script", 'ExtResource("%s")' % script),
            ("metadata/bh", gd_value({"kind": "widget", "asset": self.asset.name}))]))
        root = self.asset.root
        self.element(root, ".", "widget", None, False)
        return self.text()

    def slot(self, node, props, parent_kind, parent_props):
        if parent_kind == "box":
            pad = margin4(parent_props.get("padding", "")) if "padding" in parent_props else UMG_BOX_PADDING
            h = props.get("align-x", parent_props.get("content-x", "fill"))
            v = props.get("align-y", parent_props.get("content-y", "fill"))
            return {"h": X_ALIGN[h], "v": Y_ALIGN[v], "pad": pad, "fill": 0.0}
        stacking = parent_kind in ("stack", "grid")
        sides = resolve.sides(resolve.cascade(self.sheet, node), "margin", self.sheet, self.asset.name)
        grow = props.get("grow", "auto")
        fill = 0.0 if grow == "auto" or parent_kind not in ("row", "column") else float(grow)
        return {"h": X_ALIGN[props.get("align-x", "start" if stacking else "fill")],
                "v": Y_ALIGN[props.get("align-y", "start" if stacking else "fill")],
                "pad": sides, "fill": fill}

    def element(self, node, parent_path, parent_kind, parent_props, passive):
        if not is_element(node):
            return
        where = "%s: <%s name=%r>" % (self.asset.name, node.tag, node.get("name"))
        props = self.props(node)
        kind = KIND[node.tag]
        name = node.get("name")
        if not name:
            raise GodotError("%s: Godot needs every element named" % where)
        meta = {"kind": kind, "slot": self.slot(node, props, parent_kind, parent_props or {})}
        visibility = props.get("visibility", "visible")
        passive = passive or visibility == "passive"
        out = [("unique_name_in_owner", "true")]
        if visibility == "collapsed":
            out.append(("visible", "false"))
        if visibility == "hidden":
            meta["hidden"] = True
        if "opacity" in props:
            meta["opacity"] = float(props["opacity"])
        if props.get("clip") == "true":
            out.append(("clip_contents", "true"))
        godot_type, mouse = getattr(self, "_" + kind)(node, props, meta, out, where)
        out.append(("mouse_filter", str(MOUSE_IGNORE if passive else mouse)))
        cls = classes(node)
        if cls:
            meta["classes"] = cls
        out.append(("metadata/bh", gd_value(meta)))
        self.nodes.append((name, godot_type, parent_path, out))
        path = name if parent_path == "." else parent_path + "/" + name
        for kid in node:
            self.element(kid, path, kind, props, passive)

    # one method per element: (Godot type, mouse filter), filling meta and properties

    def _stack(self, node, props, meta, out, where):
        return "Control", MOUSE_IGNORE

    _row = _column = _stack

    def _grid(self, node, props, meta, out, where):
        meta["cell_pad"] = margin4(props.get("cell-padding", "0"))
        return "Control", MOUSE_IGNORE

    def _size(self, node, props, meta, out, where):
        sizes = {}
        for prop, key in (("width", "w"), ("height", "h"), ("min-width", "min_w"),
                          ("min-height", "min_h"), ("max-height", "max_h")):
            if prop in props:
                sizes[key] = float(props[prop])
        meta["sizes"] = sizes
        return "Control", MOUSE_IGNORE

    def _space(self, node, props, meta, out, where):
        meta["size"] = [float(props.get("width", UMG_SPACER_SIZE[0])), float(props.get("height", UMG_SPACER_SIZE[1]))]
        return "Control", MOUSE_IGNORE

    def _image(self, node, props, meta, out, where):
        meta["size"] = list(UMG_IMAGE_SIZE)
        out += [("expand_mode", "1"), ("stretch_mode", "0")]
        if "tint" in props:
            out.append(("modulate", color(props["tint"], where)))
        return "TextureRect", MOUSE_IGNORE

    def _scroll(self, node, props, meta, out, where):
        meta["scrollbar"] = {"width": float(props.get("scrollbar-width", UMG_SCROLLBAR_THICKNESS))}
        for prop, key in (("scrollbar-color", "color"), ("scrollbar-hover-color", "hover"),
                          ("scrollbar-active-color", "active")):
            if prop in props:
                meta["scrollbar"][key] = props[prop]
        out += [("horizontal_scroll_mode", "0")]
        return "ScrollContainer", MOUSE_PASS

    def _box(self, node, props, meta, out, where):
        if "background" not in props:
            raise GodotError("%s: a Box needs background (UMG's default is a white fill)" % where)
        meta["padding"] = margin4(props["padding"]) if "padding" in props else list(UMG_BOX_PADDING)
        # Own copy per instance: states recolour one row, not every row.
        style = [("resource_local_to_scene", "true"), ("bg_color", color(props["background"], where))]
        if "radius" in props:
            radii = [PILL_RADIUS] * 4 if props["radius"] == vocab.PILL else [int(round(r)) for r in _radii(props["radius"])]
            for corner, r in zip(("top_left", "top_right", "bottom_right", "bottom_left"), radii):
                style.append(("corner_radius_" + corner, str(r)))
        if "border-width" in props:
            width = int(round(float(props["border-width"])))
            for side in ("left", "top", "right", "bottom"):
                style.append(("border_width_" + side, str(width)))
        if "border-color" in props:
            style.append(("border_color", color(props["border-color"], where)))
        sid = self.sub_id("StyleBoxFlat", "box_" + node.get("name"), style)
        out.append(("theme_override_styles/panel", 'SubResource("%s")' % sid))
        return "Panel", MOUSE_PASS

    def _text_common(self, node, props, meta, out, where, prefix):
        family, weight = props["font-family"], props.get("font-weight", "regular")
        face = self.project.fonts.families[family]["faces"][weight]
        spacing = props.get("letter-spacing")
        spacing_em = float(spacing[:-len(vocab.EM_SUFFIX)]) if spacing else 0.0
        m = text_metrics(self.fonts_meta[face], float(props["font-size"]), spacing_em)
        meta.update(m)
        meta["font"] = {"family": family, "weight": weight, "size": float(props["font-size"]),
                        "spacing_em": spacing_em}
        fv = self.font_variation(family, weight, m["spacing"])
        out += [("theme_override_fonts/font", 'SubResource("%s")' % fv),
                ("theme_override_font_sizes/font_size", str(m["ppem"])),
                ("theme_override_colors/%s" % prefix, color(props["color"], where))]

    def _text(self, node, props, meta, out, where):
        self._text_common(node, props, meta, out, where, "font_color")
        wrap = props.get("wrap", "none")
        meta["wrap"] = wrap != "none"
        meta["break_words"] = wrap == "anywhere"
        meta["justify"] = props.get("text-align", "start")
        out += [("text", gd_value(node.text or "")), ("vertical_alignment", "0"),
                ("horizontal_alignment", str(GODOT_HALIGN[meta["justify"]]))]
        if wrap != "none":
            out.append(("autowrap_mode", str(GODOT_AUTOWRAP[wrap])))
        return "Label", MOUSE_IGNORE

    def _input(self, node, props, meta, out, where):
        self._text_common(node, props, meta, out, where, "font_color")
        multi = node.get("lines") == "multi"
        empty = self.empty_style()
        for state in ("normal", "focus", "read_only"):
            out.append(("theme_override_styles/%s" % state, 'SubResource("%s")' % empty))
        out.append(("context_menu_enabled", "false" if props.get("context-menu") == "off" else "true"))
        meta["wrap"] = multi  # MultiLineEditableText wraps by default in UMG
        meta["break_words"] = multi and props.get("wrap", "word") == "anywhere"
        if multi:
            out += [("wrap_mode", "1"), ("autowrap_mode", str(GODOT_AUTOWRAP.get(props.get("wrap", "word"), 2)))]
        return ("TextEdit" if multi else "LineEdit"), MOUSE_STOP

    def empty_style(self):
        if not any(s[1] == "empty" for s in self.sub):
            self.sub_id("StyleBoxEmpty", "empty", [])
        return "empty"

    def text(self):
        lines = ["[gd_scene format=3]", ""]
        for kind, path, i in self.ext:
            lines.append('[ext_resource type="%s" path="%s" id="%s"]' % (kind, path, i))
        if self.ext:
            lines.append("")
        for kind, sid, props in self.sub:
            lines.append('[sub_resource type="%s" id="%s"]' % (kind, sid))
            lines += ["%s = %s" % kv for kv in props]
            lines.append("")
        for name, kind, parent, props in self.nodes:
            head = '[node name="%s" type="%s"%s]' % (name, kind, "" if parent is None else ' parent="%s"' % parent)
            lines.append(head)
            lines += ["%s = %s" % kv for kv in props]
            lines.append("")
        return "\n".join(lines)


def _radii(raw):
    n = numbers(raw)
    return n * 4 if len(n) == 1 else n


# ---------------------------------------------------------------- styles

def styles_table(project, fonts_meta):
    """Themes, theme bindings per asset, runtime states (in bhui terms) and the faces' metrics,
    for the Godot styler."""
    with open(os.path.join(project.ui_dir, "themes.json"), encoding="utf-8") as fh:
        themes = json.load(fh)
    families = {f: {w: dict(fonts_meta[face], file=face) for w, face in info["faces"].items()}
                for f, info in project.fonts.families.items()}
    out = {"default_theme": themes["default"], "themes": themes["themes"], "fonts": families,
           "bindings": {}, "states": []}
    for styles, sh in project.sheets.items():
        for rule in sh.rules:
            if not rule.runtime:
                continue
            decls = []
            for prop, raw in rule.decls:
                token = sh.theme_token(raw)
                decls.append([prop, None if token else sh.resolve(raw, rule.text()), token])
            out["states"].append({"type": rule.selector["type"], "classes": rule.selector["classes"],
                                  "specificity": rule.specificity[0] * 10000 + rule.specificity[1] * 100 + rule.specificity[2],
                                  "order": rule.order, "decls": decls})
    for asset in project.assets:
        sh = project.sheet_of(asset)
        bindings = []
        for node in asset.elements():
            # Only the declaration that wins the cascade binds a property to the theme.
            for prop, raw in resolve.resolved(sh, node).items():
                token = sh.theme_token(raw)
                if token:
                    bindings.append([node.get("name"), prop, token])
        out["bindings"][asset.name] = bindings
    return out


def write(project, out_dir):
    project.check()
    root = os.path.join(out_dir, ADDON)
    gen, fonts_dir, runtime_dir = (os.path.join(root, d) for d in ("generated", "fonts", "runtime"))
    for d in (gen, fonts_dir, runtime_dir):
        os.makedirs(d, exist_ok=True)
    written = []
    fonts_src = os.path.join(project.ui_dir, "fonts")
    fonts_meta = {}
    for name in sorted(os.listdir(fonts_src)):
        if name.endswith((".ttf", ".txt")):
            shutil.copy(os.path.join(fonts_src, name), fonts_dir)
            written.append(os.path.join(fonts_dir, name))
            if name.endswith(".ttf"):
                fonts_meta[name] = font_metrics(os.path.join(fonts_src, name))
    for name in sorted(os.listdir(RUNTIME_SRC)):
        if name.endswith(".gd"):
            shutil.copy(os.path.join(RUNTIME_SRC, name), runtime_dir)
            written.append(os.path.join(runtime_dir, name))
    for asset in project.assets:
        path = os.path.join(gen, asset.name + ".tscn")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(Scene(asset, project, fonts_meta).build())
        written.append(path)
    path = os.path.join(gen, "bh_styles.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(styles_table(project, fonts_meta), fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    written.append(path)
    return written
