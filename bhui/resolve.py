"""The cascade, element contexts and the portability rules.

Precedence follows the Unreal markup: #name over .class over type, then source order; an
element's own attributes win over every rule.
"""

from . import vocab
from .markup import children, classes, is_element

STACKING = {"Stack", "Grid"}  # parents whose slots default to start, not fill


class PortabilityError(ValueError):
    pass


class Fonts:
    """fonts.json: family id -> UMG font asset and faces."""

    def __init__(self, data):
        self.families = data["families"]

    def umg_ref(self, family):
        if family not in self.families:
            raise vocab.VocabError("unknown font-family %r%s" % (family, vocab.did_you_mean(family, self.families)))
        return "ref(%s)" % self.families[family]["umg"]

    def family_of_umg(self, ref):
        for family, info in self.families.items():
            if "ref(%s)" % info["umg"] == ref:
                return family
        raise vocab.VocabError("no font family for UMG %s" % ref)

    def has_face(self, family, weight):
        return weight in self.families[family]["faces"]


def element_attrs(node):
    """Style properties set on the element itself, in source order."""
    return [(k, v) for k, v in node.attrib.items()
            if k not in vocab.RESERVED_ATTRS and not k.startswith(vocab.ENGINE_ATTR_PREFIXES)]


def static_rules(sheet, node):
    tag, name, cls = node.tag, node.get("name"), classes(node)
    hits = [r for r in sheet.rules if not r.runtime and r.matches(tag, name, cls)]
    return sorted(hits, key=lambda r: (r.specificity, r.order))


def cascade(sheet, node):
    """[(property, raw value, source)] in the order they apply; the last of a property wins."""
    out = []
    for rule in static_rules(sheet, node):
        out += [(p, v, rule) for p, v in rule.decls]
    out += [(p, v, None) for p, v in element_attrs(node)]
    return out


def resolved(sheet, node):
    return {p: v for p, v, _ in cascade(sheet, node)}


def context(sheet, node, props=None):
    """The element's mapping context: its tag, or Box/plain | Box/rounded."""
    if node.tag != "Box":
        return node.tag
    props = resolved(sheet, node) if props is None else props
    return vocab.BOX_ROUNDED if any(p in props for p in vocab.ROUNDED_BOX_PROPS) else vocab.BOX_PLAIN


def runtime_context(sheet, assets, rule):
    """A runtime rule paints like its base class (`row--focused` like `.row`); a Box state with no
    base class in markup paints as a rounded Box."""
    tag = rule.selector["type"]
    if tag != "Box":
        return tag
    shapes = set()
    for cls in rule.selector["classes"]:
        base = cls.split("--")[0]
        for asset in assets:
            for node in asset.elements():
                if node.tag == "Box" and base in classes(node):
                    shapes.add(context(sheet, node))
    if len(shapes) > 1:
        raise PortabilityError("%s: its base class is on both plain and rounded Boxes" % rule.text())
    return shapes.pop() if shapes else vocab.BOX_ROUNDED


def matched_contexts(sheet, assets, rule):
    """Contexts of every element a static rule matches."""
    out = set()
    for asset in assets:
        for node in asset.elements():
            if rule.matches(node.tag, node.get("name"), classes(node)):
                out.add(context(sheet, node))
    return out


def _numbers(raw, sheet, where):
    try:
        return [float(x) for x in sheet.resolve(raw, where).split()]
    except ValueError:
        raise PortabilityError("%s: %r is not a length" % (where, raw))


def sides(entries, shorthand, sheet, where):
    """Left, top, right, bottom of a margin-like property after the cascade."""
    lrtb = [0.0, 0.0, 0.0, 0.0]
    names = {shorthand + "-left": 0, shorthand + "-top": 1, shorthand + "-right": 2, shorthand + "-bottom": 3}
    for prop, raw, _ in entries:
        if prop == shorthand:
            n = _numbers(raw, sheet, where)
            if len(n) == 1:
                lrtb = n * 4
            elif len(n) == 2:
                lrtb = [n[0], n[1], n[0], n[1]]
            elif len(n) == 4:
                lrtb = list(n)
            else:
                raise PortabilityError("%s: %s takes 1, 2 or 4 lengths" % (where, shorthand))
        elif prop in names:
            lrtb[names[prop]] = _numbers(raw, sheet, where)[0]
    return lrtb


def check_asset(sheet, fonts, asset):
    """Every portability rule, for every element of the asset. Raises on the first failure."""
    runtime = sheet.runtime_classes()
    for node in asset.elements():
        where = "%s: <%s name=%r>" % (asset.name, node.tag, node.get("name"))
        entries = cascade(sheet, node)
        props = {p: v for p, v, _ in entries}
        for prop, raw, _ in entries:
            vocab.mapping(prop, context(sheet, node, props))  # unknown property -> error
            if vocab.mapping(prop, context(sheet, node, props)) is None:
                raise PortabilityError("%s: %s does not apply to a %s" % (where, prop, node.tag))
        bad = [c for c in classes(node) if c in runtime]
        if bad:
            raise PortabilityError("%s: runtime state class %s in markup" % (where, ", ".join(bad)))
        if node.tag == "Box":
            if children(node) and "padding" not in props:
                raise PortabilityError("%s: a Box with a child needs padding (UMG's default is 4 2)" % where)
            if "background" not in props:
                raise PortabilityError("%s: a Box needs background (UMG's default is a white fill)" % where)
            if context(sheet, node, props) == vocab.BOX_ROUNDED and "radius" not in props:
                raise PortabilityError("%s: a rounded Box needs radius (UMG's default is a pill)" % where)
        _check_centring(sheet, node, entries, props, where)
        if node.tag in ("Text", "Input"):
            for required in ("font-family", "font-size", "color"):
                if required not in props:
                    raise PortabilityError("%s: %s does not resolve" % (where, required))
            family = sheet.resolve(props["font-family"], where)
            fonts.umg_ref(family)
            weight = props.get("font-weight", "regular")
            if not fonts.has_face(family, weight):
                raise PortabilityError("%s: %s has no %s face" % (where, family, weight))


def _check_centring(sheet, node, entries, props, where):
    margin = sides(entries, "margin", sheet, where)
    for axis, a, b in (("align-x", 0, 2), ("align-y", 1, 3)):
        if props.get(axis) == "center" and margin[a] != margin[b]:
            raise PortabilityError("%s: centred on %s with unequal margins %s/%s" % (
                where, axis[-1], vocab.fmt_number(margin[a]), vocab.fmt_number(margin[b])))
    if node.tag == "Box" and "padding" in props:
        padding = sides(entries, "padding", sheet, where)
        for axis, a, b in (("content-x", 0, 2), ("content-y", 1, 3)):
            if props.get(axis) == "center" and padding[a] != padding[b]:
                raise PortabilityError("%s: content centred on %s with unequal padding" % (where, axis[-1]))
        kids = children(node)
        if kids:
            child = resolved(sheet, kids[0])
            for axis, own, a, b in (("align-x", "content-x", 0, 2), ("align-y", "content-y", 1, 3)):
                if child.get(axis) == "center" and padding[a] != padding[b]:
                    raise PortabilityError("%s: child centred on %s with unequal padding" % (where, axis[-1]))
