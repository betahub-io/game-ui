"""UMG backend: bhui -> the Unreal plugin's markup (`widgets/*.umg.xml`, `*.umg.css`).

Unreal's own pipeline takes it from there (markup -> JSON -> UE 5.3 generator -> .uasset), so a
change here is checked by compiling the output with the plugin's `tools/umg_markup.py` and
comparing with the JSON committed there.
"""

from xml.sax.saxutils import escape as xml_escape

from . import resolve, vocab
from .markup import children, is_element

UMG_MARKUP_SUFFIX = ".umg.xml"
UMG_STYLES_SUFFIX = ".umg.css"
BHUI_STYLES_SUFFIX = ".bhui.css"
INDENT = "  "
LINE_WRAP = 100


class BackendError(ValueError):
    pass


def styles_name(bhui_styles):
    if not bhui_styles.endswith(BHUI_STYLES_SUFFIX):
        raise BackendError("styles= must name a %s file, not %r" % (BHUI_STYLES_SUFFIX, bhui_styles))
    return bhui_styles[:-len(BHUI_STYLES_SUFFIX)] + UMG_STYLES_SUFFIX


def convert(prop, raw, ctx, fonts, where):
    """[(UMG path, value)] for one bhui declaration in a context."""
    entry = vocab.mapping(prop, ctx)
    if entry is None:
        raise BackendError("%s: %s does not apply to %s" % (where, prop, ctx))
    path, conv, extra = entry
    if prop == "font-family":
        value = raw if raw.startswith("var(") else fonts.umg_ref(raw)
    else:
        try:
            value = raw if raw.startswith("var(") and conv is vocab.SAME else conv[0](raw)
        except (vocab.VocabError, KeyError, ValueError) as exc:
            raise BackendError("%s: %s: %s" % (where, prop, exc))
    if value is None:
        return []
    return [(path, value)] + list(extra)


def convert_all(decls, ctx_for, fonts, where):
    """Convert in order, then join Spacer Size.X and Size.Y into one Size."""
    out = []
    for prop, raw in decls:
        out += convert(prop, raw, ctx_for(prop), fonts, where)
    paths = [p for p, _ in out]
    if "Size.X" in paths and "Size.Y" in paths:
        x, y = dict(out)["Size.X"], dict(out)["Size.Y"]
        first = min(paths.index("Size.X"), paths.index("Size.Y"))
        out = [d for d in out if d[0] not in ("Size.X", "Size.Y")]
        out.insert(first, ("Size", "%s %s" % (x, y)))
    return out


def rule_context(sheet, assets, rule, prop):
    if rule.runtime:
        return resolve.runtime_context(sheet, assets, rule)
    contexts = resolve.matched_contexts(sheet, assets, rule)
    if not contexts:
        raise BackendError("%s: matches no element, so %s has no UMG form" % (rule.text(), prop))
    forms = {}
    for ctx in contexts:
        entry = vocab.mapping(prop, ctx)
        if entry is not None:
            forms[(entry[0], entry[1])] = ctx
    if len(forms) != 1:
        raise BackendError("%s: %s lands on %s, which UMG spells differently - split the class"
                           % (rule.text(), prop, ", ".join(sorted(contexts))))
    return forms.popitem()[1]


def umg_type(tag):
    if tag is None:
        return ""
    if tag == "Input":
        raise BackendError("a type selector on Input is ambiguous in UMG (single or multi-line)")
    return vocab.ELEMENTS[tag]


def compile_styles(sheet, assets, fonts):
    lines = []
    if sheet.root_comment:
        lines.append(sheet.root_comment)
    tokens = [(k, v) for k, v in sheet.tokens.items()]
    lines.append(":root {")
    lines += ["%s%s: %s;" % (INDENT, k, v) for k, v in tokens]
    lines.append("}")
    for rule in sheet.rules:
        where = rule.text()
        decls = convert_all(rule.decls, lambda p, r=rule: rule_context(sheet, assets, r, p), fonts, where)
        selector = umg_type(rule.selector["type"]) + "".join("." + c for c in rule.selector["classes"]) \
            + "".join("#" + i for i in rule.selector["ids"])
        lines.append("")
        if rule.comment:
            lines.append(rule.comment)
        if rule.multiline:
            lines.append(selector + " {")
            lines += ["%s%s: %s;" % (INDENT, p, v) for p, v in decls]
            lines.append("}")
        else:
            lines.append("%s { %s }" % (selector, " ".join("%s: %s;" % d for d in decls)))
    if sheet.trailing:
        lines += ["", sheet.trailing]
    return "\n".join(lines) + "\n"


def element_decls(sheet, fonts, node, where):
    props = resolve.resolved(sheet, node)
    ctx = resolve.context(sheet, node, props)
    decls = convert_all(resolve.element_attrs(node), lambda p: ctx, fonts, where)
    if ctx == vocab.BOX_ROUNDED:
        decls.append(vocab.ROUNDED_DRAW_AS)
        if props.get("radius") != vocab.PILL:
            decls.append(vocab.FIXED_RADIUS)
    if node.tag == "Text":
        decls.append(vocab.TEXT_SHADOW_OFF)
    return decls


def umg_tag(node):
    if node.tag == "Input" and node.get("lines") == "multi":
        return vocab.MULTILINE_INPUT_UMG
    return vocab.ELEMENTS[node.tag]


def attr(value):
    return xml_escape(value, {'"': "&quot;", "\n": "&#10;"})


def emit(sheet, fonts, asset, node, depth, lines):
    pad = INDENT * depth
    if not is_element(node):
        lines.append("%s<!--%s-->" % (pad, node.text))
        return
    where = "%s: <%s name=%r>" % (asset.name, node.tag, node.get("name"))
    attrs = [(k, node.get(k)) for k in ("name", "class", "key") if node.get(k) is not None]
    attrs += element_decls(sheet, fonts, node, where)
    tag = umg_tag(node)
    rendered = ['%s="%s"' % (k, attr(v)) for k, v in attrs]
    head = "%s<%s%s" % (pad, tag, "".join(" " + r for r in rendered))
    if len(head) > LINE_WRAP and len(rendered) > 1:
        head = "%s<%s %s" % (pad, tag, rendered[0]) + "".join("\n%s    %s" % (pad, r) for r in rendered[1:])
    kids = list(node)
    text = (node.text or "").strip()
    if text:
        lines.append("%s>%s</%s>" % (head, xml_escape(text), tag))
    elif kids:
        lines.append(head + ">")
        for kid in kids:
            emit(sheet, fonts, asset, kid, depth + 1, lines)
        lines.append("%s</%s>" % (pad, tag))
    else:
        lines.append(head + "/>")


def compile_asset(sheet, fonts, asset):
    parent = asset.engine_attr("umg", "parent")
    if not parent:
        raise BackendError("%s: <Widget> needs umg.parent= for Unreal" % asset.name)
    lines = ['<?xml version="1.0" encoding="utf-8"?>',
             "<!-- Generated from %s by bhui. Edit the bhui source, not this file. -->"
             % asset.path.split("/")[-1]]
    lines += ["<!--%s-->" % c for c in asset.lead_comments]
    lines += ['<Widget asset="%s" parent="%s" styles="%s">' % (
                 attr(asset.name), attr(parent), attr(styles_name(asset.styles)))]
    for node in asset.top:
        emit(sheet, fonts, asset, node, 1, lines)
    lines.append("</Widget>")
    return "\n".join(lines) + "\n"


def check(sheet, fonts, assets):
    for asset in assets:
        resolve.check_asset(sheet, fonts, asset)
        if children(asset.top) != [asset.root]:
            raise BackendError("%s: one root element" % asset.name)
