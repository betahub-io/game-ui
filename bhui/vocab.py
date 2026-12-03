"""The bhui v1 vocabulary: elements, properties, values, and how each maps to UMG.

A property's UMG form can depend on where it lands: `background` is `BrushColor` on a plain Box
and `Background.TintColor` on a rounded one; text properties sit under `WidgetStyle.` on an
Input. That place is a *context*: an element tag, with Box split into "Box/plain" and
"Box/rounded".
"""

SLOT_CONTEXT = "*"

ELEMENTS = {
    "Stack": "Overlay",
    "Row": "HorizontalBox",
    "Column": "VerticalBox",
    "Box": "Border",
    "Size": "SizeBox",
    "Space": "Spacer",
    "Text": "TextBlock",
    "Input": "EditableText",
    "Image": "Image",
    "Grid": "UniformGridPanel",
    "Scroll": "ScrollBox",
}
MULTILINE_INPUT_UMG = "MultiLineEditableText"
UMG_ELEMENTS = {umg: tag for tag, umg in ELEMENTS.items()}
UMG_ELEMENTS[MULTILINE_INPUT_UMG] = "Input"
CONTAINERS_WITH_ONE_CHILD = {"Box", "Size", "Scroll"}

BOX_PLAIN = "Box/plain"
BOX_ROUNDED = "Box/rounded"
# Properties whose presence makes a Box rounded.
ROUNDED_BOX_PROPS = ("radius", "border-width", "border-color")
PILL = "pill"

# Attributes every element may carry that are not style properties.
RESERVED_ATTRS = ("name", "class", "key", "lines")
ENGINE_ATTR_PREFIXES = ("umg.", "godot.", "unity.")

ALIGN_X = {"fill": "Fill", "start": "Left", "center": "Center", "end": "Right"}
ALIGN_Y = {"fill": "Fill", "start": "Top", "center": "Center", "end": "Bottom"}
VISIBILITY = {"visible": "Visible", "hidden": "Hidden", "collapsed": "Collapsed",
              "passive": "HitTestInvisible"}
TEXT_ALIGN = {"start": "Left", "center": "Center", "end": "Right"}
FONT_WEIGHTS = {"regular": "Regular", "medium": "Medium", "semibold": "SemiBold", "bold": "Bold"}
ON_OFF = {"on": "true", "off": "false"}
CLIP = {"true": "ClipToBounds"}

PT_PER_PX = 0.75          # UMG font sizes are points: px * 72 / 96
LETTER_SPACING_UNIT = 1000  # UMG letter spacing is in 1/1000 em
EM_SUFFIX = "em"

# The UMG compiler's own defaults that bhui writes out on purpose (a Text never has a shadow).
TEXT_SHADOW_OFF = ("ShadowOffset", "0")
ROUNDED_DRAW_AS = ("Background.DrawAs", "RoundedBox")
FIXED_RADIUS = ("Background.OutlineSettings.RoundingType", "FixedRadius")


class VocabError(ValueError):
    pass


def fmt_number(value):
    """24.0 -> '24', 28.5 -> '28.5'."""
    text = ("%.6f" % value).rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def _enum(table, what):
    reverse = {v: k for k, v in table.items()}

    def to_umg(raw):
        if raw not in table:
            raise VocabError("%s must be one of %s, not %r" % (what, ", ".join(table), raw))
        return table[raw]

    def from_umg(raw):
        short = raw.split("_")[-1]
        for candidate in (raw, short):
            if candidate in reverse:
                return reverse[candidate]
        raise VocabError("no bhui value for %s %r" % (what, raw))
    return to_umg, from_umg


def _same(raw):
    return raw


def _font_size_to_umg(raw):
    if raw.startswith("var("):
        raise VocabError("font-size cannot be a token in v1")
    return fmt_number(float(raw) * PT_PER_PX)


def _font_size_from_umg(raw):
    return fmt_number(float(raw) / PT_PER_PX)


def _letter_spacing_to_umg(raw):
    if not raw.endswith(EM_SUFFIX):
        raise VocabError("letter-spacing is in em, e.g. 0.056em, not %r" % raw)
    thousandths = float(raw[:-len(EM_SUFFIX)]) * LETTER_SPACING_UNIT
    if abs(thousandths - round(thousandths)) > 1e-6:
        raise VocabError("letter-spacing %s is not a whole number of 1/1000 em" % raw)
    return str(int(round(thousandths)))


def _letter_spacing_from_umg(raw):
    return fmt_number(float(raw) / LETTER_SPACING_UNIT) + EM_SUFFIX


def _grow_to_umg(raw):
    if raw == "auto":
        return "Auto"
    weight = float(raw)
    return "Fill" if weight == 1 else "Fill " + fmt_number(weight)


def _grow_from_umg(raw):
    words = raw.split()
    if words[0].lower() in ("auto", "automatic"):
        return "auto"
    return words[1] if len(words) > 1 else "1"


def _wrap_text_to_umg(raw):
    return {"word": "true", "none": "false"}[raw]


def _wrap_text_from_umg(raw):
    return {"true": "word", "false": "none"}[raw.lower()]


def _wrap_input_to_umg(raw):
    if raw != "anywhere":
        raise VocabError("an Input wraps only as `anywhere` in v1")
    return "AllowPerCharacterWrapping"


def _wrap_input_from_umg(raw):
    if raw != "AllowPerCharacterWrapping":
        raise VocabError("no bhui value for WrappingPolicy %r" % raw)
    return "anywhere"


def _radius_to_umg(raw):
    if raw == PILL:
        return None  # UMG's own default rounding: half the height
    return raw


ALIGN_X_CONV = _enum(ALIGN_X, "align-x")
ALIGN_Y_CONV = _enum(ALIGN_Y, "align-y")
VISIBILITY_CONV = _enum(VISIBILITY, "visibility")
TEXT_ALIGN_CONV = _enum(TEXT_ALIGN, "text-align")
WEIGHT_CONV = _enum(FONT_WEIGHTS, "font-weight")
CONTEXT_MENU_CONV = _enum(ON_OFF, "context-menu")
CLIP_CONV = _enum(CLIP, "clip")
SAME = (_same, _same)

# Each entry: bhui property -> {context: (UMG path, (to_umg, from_umg), extra declarations)}
# `extra` are written after the property, e.g. the bOverride flag of a SizeBox override.
TEXT_CONTEXTS = {"Text": "", "Input": "WidgetStyle."}


def _text_props():
    props = {}
    for name, path, conv in (("font-family", "Font.FontObject", SAME),
                             ("font-weight", "Font.TypefaceFontName", WEIGHT_CONV),
                             ("font-size", "Font.Size", (_font_size_to_umg, _font_size_from_umg)),
                             ("letter-spacing", "Font.LetterSpacing",
                              (_letter_spacing_to_umg, _letter_spacing_from_umg)),
                             ("color", "ColorAndOpacity", SAME)):
        props[name] = {ctx: (prefix + path, conv, ()) for ctx, prefix in TEXT_CONTEXTS.items()}
    return props


def _override(path):
    return (path, SAME, (("bOverride_" + path, "true"),))


PROPERTIES = {
    # slot: set on the child, read by its parent
    "align-x": {SLOT_CONTEXT: ("slot.HorizontalAlignment", ALIGN_X_CONV, ())},
    "align-y": {SLOT_CONTEXT: ("slot.VerticalAlignment", ALIGN_Y_CONV, ())},
    "margin": {SLOT_CONTEXT: ("slot.Padding", SAME, ())},
    "margin-left": {SLOT_CONTEXT: ("slot.Padding.Left", SAME, ())},
    "margin-top": {SLOT_CONTEXT: ("slot.Padding.Top", SAME, ())},
    "margin-right": {SLOT_CONTEXT: ("slot.Padding.Right", SAME, ())},
    "margin-bottom": {SLOT_CONTEXT: ("slot.Padding.Bottom", SAME, ())},
    "grow": {SLOT_CONTEXT: ("slot.Size", (_grow_to_umg, _grow_from_umg), ())},
    # any element
    "opacity": {SLOT_CONTEXT: ("RenderOpacity", SAME, ())},
    "visibility": {SLOT_CONTEXT: ("Visibility", VISIBILITY_CONV, ())},
    "clip": {SLOT_CONTEXT: ("Clipping", CLIP_CONV, ())},
    # Box
    "padding": {BOX_PLAIN: ("Padding", SAME, ()), BOX_ROUNDED: ("Padding", SAME, ())},
    "content-x": {BOX_PLAIN: ("HorizontalAlignment", ALIGN_X_CONV, ()),
                  BOX_ROUNDED: ("HorizontalAlignment", ALIGN_X_CONV, ())},
    "content-y": {BOX_PLAIN: ("VerticalAlignment", ALIGN_Y_CONV, ()),
                  BOX_ROUNDED: ("VerticalAlignment", ALIGN_Y_CONV, ())},
    "background": {BOX_PLAIN: ("BrushColor", SAME, ()),
                   BOX_ROUNDED: ("Background.TintColor", SAME, ())},
    "radius": {BOX_ROUNDED: ("Background.OutlineSettings.CornerRadii", (_radius_to_umg, _same), ())},
    "border-width": {BOX_ROUNDED: ("Background.OutlineSettings.Width", SAME, ())},
    "border-color": {BOX_ROUNDED: ("Background.OutlineSettings.Color", SAME, ())},
    # Size
    "width": {"Size": _override("WidthOverride"), "Space": ("Size.X", SAME, ())},
    "height": {"Size": _override("HeightOverride"), "Space": ("Size.Y", SAME, ())},
    "min-width": {"Size": _override("MinDesiredWidth")},
    "min-height": {"Size": _override("MinDesiredHeight")},
    "max-height": {"Size": _override("MaxDesiredHeight")},
    # Image, Grid, Scroll
    "tint": {"Image": ("ColorAndOpacity", SAME, ())},
    "cell-padding": {"Grid": ("SlotPadding", SAME, ())},
    "scrollbar-width": {"Scroll": ("ScrollbarThickness", SAME, ())},
    "scrollbar-color": {"Scroll": ("WidgetBarStyle.NormalThumbImage.TintColor", SAME, ())},
    "scrollbar-hover-color": {"Scroll": ("WidgetBarStyle.HoveredThumbImage.TintColor", SAME, ())},
    "scrollbar-active-color": {"Scroll": ("WidgetBarStyle.DraggedThumbImage.TintColor", SAME, ())},
    # Text and Input
    "wrap": {"Text": ("AutoWrapText", (_wrap_text_to_umg, _wrap_text_from_umg), ()),
             "Input": ("WrappingPolicy", (_wrap_input_to_umg, _wrap_input_from_umg), ())},
    "text-align": {"Text": ("Justification", TEXT_ALIGN_CONV, ())},
    "context-menu": {"Input": ("AllowContextMenu", CONTEXT_MENU_CONV, ())},
}
PROPERTIES.update(_text_props())

# UMG declarations bhui derives itself, so a migrated source leaves them out.
DERIVED_UMG = {"Background.DrawAs", "Background.OutlineSettings.RoundingType", "ShadowOffset"}
DERIVED_PREFIXES = ("bOverride_",)


def mapping(prop, context):
    """(UMG path, converters, extra) of `prop` in `context`, or None if it does not apply there."""
    table = PROPERTIES.get(prop)
    if table is None:
        raise VocabError("unknown property %r%s" % (prop, _did_you_mean(prop, PROPERTIES)))
    return table.get(context) or table.get(SLOT_CONTEXT)


def contexts_of(prop):
    return set(PROPERTIES[prop])


def reverse_mapping(umg_path, context):
    """bhui property and from_umg converter for a UMG path in `context`."""
    for prop, table in PROPERTIES.items():
        for ctx in (context, SLOT_CONTEXT):
            entry = table.get(ctx)
            if entry and entry[0] == umg_path:
                return prop, entry[1][1]
    raise VocabError("no bhui property for UMG %s on %s" % (umg_path, context))


def _did_you_mean(word, known):
    import difflib
    close = difflib.get_close_matches(word, list(known), n=1)
    return " - did you mean %r?" % close[0] if close else ""


def did_you_mean(word, known):
    return _did_you_mean(word, known)
