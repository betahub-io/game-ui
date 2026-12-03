"""One-off: the Unreal plugin's UMG markup -> bhui source.

Works on the text, so comments, order and line breaks survive. Each UMG declaration becomes the
bhui property that maps back to it (vocab.reverse_mapping); what bhui derives itself (DrawAs,
FixedRadius, bOverride_*, the text shadow) is dropped and checked to be what bhui would write.
"""

import json
import os
import re
import xml.etree.ElementTree as ET

from . import vocab

TAG_RE = re.compile(r"<(/?)([A-Za-z]\w*)((?:\s+[\w.:-]+\s*=\s*\"[^\"]*\")*)\s*(/?)>")
ATTR_RE = re.compile(r"(\s+)([\w.:-]+)\s*=\s*\"([^\"]*)\"")
BLOCK_RE = re.compile(r"(/\*.*?\*/)|([^{}/]+?)\{([^{}]*)\}", re.S)
FONT_TYPEFACE_PATHS = ("Font.TypefaceFontName", "WidgetStyle.Font.TypefaceFontName")
FONT_OBJECT_PATHS = ("Font.FontObject", "WidgetStyle.Font.FontObject")
SPACER_SIZE = "Size"


class MigrationError(ValueError):
    pass


def candidate_contexts(umg_tag):
    tag = vocab.UMG_ELEMENTS[umg_tag]
    return [vocab.BOX_PLAIN, vocab.BOX_ROUNDED] if tag == "Box" else [tag]


def to_bhui(path, raw, contexts, root_tokens, fonts, where):
    """[(bhui property, value)] for one UMG declaration; [] for what bhui derives."""
    if path.startswith(vocab.DERIVED_PREFIXES):
        if raw != "true":
            raise MigrationError("%s: %s: %s is not what bhui writes" % (where, path, raw))
        return []
    if path in vocab.DERIVED_UMG:
        expected = {"Background.DrawAs": "RoundedBox", "Background.OutlineSettings.RoundingType": "FixedRadius",
                    "ShadowOffset": "0"}[path]
        if raw != expected:
            raise MigrationError("%s: %s: %s is not what bhui writes" % (where, path, raw))
        return []
    if path == SPACER_SIZE and contexts == ["Space"]:
        w, h = raw.split()
        return [("width", w), ("height", h)]
    found = set()
    for ctx in contexts:
        try:
            found.add(vocab.reverse_mapping(path, ctx))
        except vocab.VocabError:
            continue
    if len({prop for prop, _ in found}) != 1:
        raise MigrationError("%s: no single bhui property for %s on %s" % (where, path, contexts))
    prop, from_umg = found.pop()
    if path in FONT_OBJECT_PATHS:
        ref = root_tokens.get(raw[4:-1].strip(), raw) if raw.startswith("var(") else raw
        return [(prop, fonts.family_of_umg(ref))]
    if path in FONT_TYPEFACE_PATHS:
        return [(prop, {v: k for k, v in vocab.FONT_WEIGHTS.items()}[raw])]
    if raw.startswith("var("):
        return [(prop, raw)]
    return [(prop, from_umg(raw))]


def element_contexts(umg_dir):
    """[(UMG tag, classes)] of every element in the markup, for matching static rules."""
    out = []
    for name in sorted(os.listdir(umg_dir)):
        if name.endswith(".umg.xml"):
            for node in ET.parse(os.path.join(umg_dir, name)).getroot().iter():
                if node.tag != "Widget":
                    out.append((node.tag, (node.get("class") or "").split()))
    return out


def migrate_styles(text, elements, fonts):
    root_tokens = {}
    out, pos = [], 0
    for match in BLOCK_RE.finditer(text):
        out.append(text[pos:match.start()])
        pos = match.end()
        if match.group(1):
            out.append(match.group(1))
            continue
        selector, body = match.group(2), match.group(3)
        sel = selector.strip()
        decls = [(p.strip(), " ".join(v.split())) for p, v in
                 (d.split(":", 1) for d in body.split(";") if d.strip())]
        if sel == ":root":
            root_tokens = dict(decls)
            kept = [(k, v) for k, v in decls if not v.startswith("ref(")]
            out.append(selector + "{" + _body(body, kept) + "}")
            continue
        type_match = re.match(r"^([A-Za-z]\w*)", sel)
        classes = re.findall(r"\.([\w-]+)", sel)
        if type_match:
            umg_tag = type_match.group(1)
            contexts = candidate_contexts(umg_tag)
            new_sel = vocab.UMG_ELEMENTS[umg_tag] + sel[len(umg_tag):]
        else:
            tags = {t for t, cls in elements if all(c in cls for c in classes)}
            if not tags:
                raise MigrationError("%s matches no element" % sel)
            contexts = sorted({c for t in tags for c in candidate_contexts(t)})
            new_sel = sel
        new_decls = []
        for path, raw in decls:
            new_decls += to_bhui(path, raw, contexts, root_tokens, fonts, sel)
        paths = [p for p, _ in decls]
        if "Background.DrawAs" in paths and not any(
                p in paths for p in ("Background.OutlineSettings.CornerRadii", "Background.OutlineSettings.RoundingType")):
            new_decls.append(("radius", vocab.PILL))  # UMG's default rounding, written out
        out.append(selector.replace(sel, new_sel) + "{" + _body(body, new_decls) + "}")
    out.append(text[pos:])
    return "".join(out)


def _body(old_body, decls):
    if "\n" in old_body:
        return "\n" + "".join("  %s: %s;\n" % d for d in decls)
    return " " + " ".join("%s: %s;" % d for d in decls) + " "


def migrate_markup(text, fonts):
    def tag(match):
        closing, name, attrs, selfclose = match.groups()
        if name == "Widget":
            return _widget_tag(match.group(0), attrs, closing, selfclose)
        if name not in vocab.UMG_ELEMENTS:
            raise MigrationError("unknown UMG element <%s>" % name)
        new_name = vocab.UMG_ELEMENTS[name]
        if closing:
            return "</%s>" % new_name
        contexts = candidate_contexts(name)
        pieces = []
        if name == vocab.MULTILINE_INPUT_UMG:
            pieces.append(' lines="multi"')
        for ws, key, value in ATTR_RE.findall(attrs):
            if key in ("name", "class", "key"):
                pieces.append('%s%s="%s"' % (ws, key, value))
                continue
            for prop, new_value in to_bhui(key, value, contexts, {}, fonts, "<%s>" % name):
                pieces.append('%s%s="%s"' % (ws if not pieces or ws.strip() == "" else " ", prop, new_value))
        return "<%s%s%s>" % (new_name, "".join(pieces), " /" if selfclose else "")
    return TAG_RE.sub(tag, text)


def _widget_tag(whole, attrs, closing, selfclose):
    if closing:
        return "</Widget>"
    values = dict((k, v) for _, k, v in ATTR_RE.findall(attrs))
    styles = values["styles"].replace(".umg.css", ".bhui.css")
    return '<Widget asset="%s" styles="%s" umg.parent="%s">' % (values["asset"], styles, values["parent"])


def migrate_dir(umg_dir, out_dir, fonts):
    os.makedirs(out_dir, exist_ok=True)
    elements = element_contexts(umg_dir)
    written = []
    for name in sorted(os.listdir(umg_dir)):
        src = os.path.join(umg_dir, name)
        if name.endswith(".umg.xml"):
            with open(src, encoding="utf-8") as fh:
                text = migrate_markup(fh.read(), fonts)
            dst = os.path.join(out_dir, name.replace(".umg.xml", ".bhui.xml"))
        elif name.endswith(".umg.css"):
            with open(src, encoding="utf-8") as fh:
                text = migrate_styles(fh.read(), elements, fonts)
            dst = os.path.join(out_dir, name.replace(".umg.css", ".bhui.css"))
        else:
            continue
        with open(dst, "w", encoding="utf-8") as fh:
            fh.write(text)
        written.append(dst)
    return written


def load_fonts(path):
    from .resolve import Fonts
    with open(path, encoding="utf-8") as fh:
        return Fonts(json.load(fh))
