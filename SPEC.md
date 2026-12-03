# bhui v1: BetaHub UI markup

Draft, 2026-12-02. Implemented by `bhui/` (UMG backend: gate passes, see README). One source for the in-game report form, compiled to each engine's own format.
v1 covers exactly what the Unreal 2.4 report form uses (inventory of `unreal-plugin/widgets/BH_*.umg.xml`
and `BH_Widgets.umg.css`: 12 element types, ~45 properties, 55 runtime state rules, 16 theme tokens,
3 font families). Anything else is out of scope until a widget needs it.

## Files

| Path | What |
|---|---|
| `ui/<Asset>.bhui.xml` | One widget asset: a tree of elements |
| `ui/<Sheet>.bhui.css` | Tokens and rules shared by the assets naming it (today `BH_Widgets.bhui.css`; UMG writes `<Sheet>.umg.css`, and the sheet's name is part of Unreal's style table) |
| `ui/themes.json` | Theme token values: the six built-in themes |
| `ui/fonts/fonts.json` + TTFs | Font families, their faces and licences |

Backends write each engine's files into that engine's plugin repo, where they are committed (engines load
only their own formats). Every generated file names the source commit; `check` fails on stale output.

## Reference semantics

Unreal 5.3 UMG is the shipped reference, so **defaults are UMG's** and are listed in this spec. Where a UMG
default surprises, the compiler requires an explicit value instead (see Portability rules). Other backends
reproduce these semantics; the visual gate measures how close they get.

## Document

```xml
<Widget asset="BH_AttachmentRow" styles="BH_Widgets.bhui.css" umg.parent="BH_AttachmentRowWidget">
  <Size name="RowSize" class="row-size">
    <Box name="Row" class="row">
      <Row name="Line">
        <Text name="Name" class="row-name" key="Row.Name">Screenshot</Text>
      </Row>
    </Box>
  </Size>
</Widget>
```

- `asset`: the asset, scene or document name in every engine.
- `name`: unique in the asset, PascalCase. Names are the contract with engine code (UMG `BindWidget`,
  generated Godot bindings). Unnamed elements get generated names.
- `class`: style classes. Runtime state classes (below) may not appear here.
- `key`: localisation key of the element's text. Without one the text is culture-invariant.
- Element text content is the designer's text (`Text`, `Input` hint is a separate `Text`).
- Engine attributes (`umg.parent`, `godot.…`, `unity.…`; dotted, so the XML needs no namespaces) go to
  that backend only. They bind code
  (parent classes, scripts), never looks: a look that needs one is a gap in this spec.
- Comments are kept and carried into generated sources where the format allows. Comments before
  `<Widget>` describe the asset.

## Elements

| bhui | Meaning | UMG | Godot |
|---|---|---|---|
| `Stack` | Children on top of each other | `Overlay` | `Control` |
| `Row` | Children left to right | `HorizontalBox` | `Control` |
| `Column` | Children top to bottom | `VerticalBox` | `Control` |
| `Box` | One child, painted background and outline, padding | `Border` | `Panel` + own `StyleBoxFlat` |
| `Size` | One child, size constraints | `SizeBox` | `Control` |
| `Space` | Empty space | `Spacer` | `Control` |
| `Text` | Text | `TextBlock` | `Label` (`FontVariation`: whole-pixel spacing, no kerning) |
| `Input` | Editable text; `lines="multi"` for several lines | `EditableText` / `MultiLineEditableText` | `LineEdit` / `TextEdit` |
| `Image` | A texture set by code | `Image` | `TextureRect` |
| `Grid` | Uniform cells, filled by code | `UniformGridPanel` | `Control` |
| `Scroll` | Vertical scrolling of one child | `ScrollBox` | `ScrollContainer` |

Godot does not use its containers: every scene's root runs Slate's own two layout passes
(`runtime/godot/bh_layout.gd`, a port of the Unreal plugin's Slate preview) over plain Controls, with
each node's slot and sizes in metadata. Text is measured as Slate does (whole-pixel advances, line
height from the font's hhea metrics), so layouts match Unreal's to the pixel.

## Layout

A box model of nested containers and slots (Slate's and Godot's), not flexbox. An element's position is
decided by its parent's slot, set on the child:

| Property | Values | UMG | Default |
|---|---|---|---|
| `align-x`, `align-y` | `fill` `start` `center` `end` | `slot.HorizontalAlignment` / `VerticalAlignment` | `fill`; in `Stack` and `Grid`: `start` |
| `margin` | 1, 2 or 4 lengths (all / x y / left top right bottom), negative allowed | `slot.Padding` | `0` |
| `margin-left` … `margin-bottom` | length | `slot.Padding.Left` … | `0` |
| `grow` | `auto` or a weight | `slot.Size` (`Automatic` / `Fill N`); `Row`, `Column` only | `auto` |

Margins follow FMargin's shorthand (`x y` is horizontal then vertical), not CSS's (`top right`).

Element-own layout:

| Element | Property | UMG | Default |
|---|---|---|---|
| `Box` | `padding` (shorthand as margin) | `Padding` (+ mirrored child slot) | **required with a child** |
| `Box` | `content-x`, `content-y` | `HorizontalAlignment` / `VerticalAlignment` (= the child's `align-*`; set one side) | `fill` |
| `Size` | `width`, `height` | `WidthOverride`, `HeightOverride` (+ `bOverride_*`) | none |
| `Size` | `min-width`, `min-height`, `max-height` | `MinDesiredWidth`, `MinDesiredHeight`, `MaxDesiredHeight` | none |
| `Space` | `width`, `height` | `Size` | `1px` each (UMG's default) |
| `Grid` | `cell-padding` | `SlotPadding` | `0` |

## Paint

| Element | Property | UMG | Default |
|---|---|---|---|
| `Box` | `background` | see shape | **required** (UMG's default is a white fill) |
| `Box` | `radius`: length, 4 lengths (TL TR BR BL), or `pill` | `Background.OutlineSettings.CornerRadii`, `RoundingType` | **required on a rounded Box** |
| `Box` | `border-width`, `border-color` | `Background.OutlineSettings.Width`, `.Color` | `0`, transparent |
| any | `opacity` | `RenderOpacity` | `1` |
| any | `visibility`: `visible` `hidden` `collapsed` `passive` (drawn, but it and its children ignore the pointer) | `Visibility` (`passive` = `HitTestInvisible`) | `visible` |
| any | `clip`: `true` `false` | `Clipping: ClipToBounds` | `false` |
| `Image` | `tint` | `ColorAndOpacity` | white |
| `Scroll` | `scrollbar-width` | `ScrollbarThickness` | `9px` |
| `Scroll` | `scrollbar-color`, `scrollbar-hover-color`, `scrollbar-active-color` | `WidgetBarStyle.{Normal,Hovered,Dragged}ThumbImage.TintColor` | engine |

**Box shape.** A Box with only `background` is a plain fill (UMG `BrushColor`). A Box with `radius`,
`border-width` or `border-color` anywhere in its rules is rounded (UMG `Background.DrawAs: RoundedBox`,
`Background.TintColor`; a number radius is `FixedRadius`, `pill` is `HalfHeightRadius`). Godot draws both
with `StyleBoxFlat`; `pill` is a radius larger than the box, which Godot clamps to half the height.

## Text

`Text` and `Input`:

| Property | Values | UMG | Default |
|---|---|---|---|
| `font-family` | a family id from `fonts.json` | `Font.FontObject` | required |
| `font-weight` | a face of the family: `regular` `medium` `semibold` `bold` | `Font.TypefaceFontName` | `regular` |
| `font-size` | px | `Font.Size` = px × 0.75 (points) | required |
| `letter-spacing` | em | `Font.LetterSpacing` = em × 1000 | `0` |
| `color` | colour | `ColorAndOpacity` | required |
| `wrap` | `none` `word` `anywhere` | `AutoWrapText`, `WrappingPolicy` | `none` |
| `text-align` | `start` `center` `end` | `Justification` | `start` |

`Input` maps the same properties to `WidgetStyle.Font.*` and `WidgetStyle.ColorAndOpacity`, and adds
`context-menu: on|off` (`AllowContextMenu`). "Required" means set by some rule: the stylesheet's `Text` rule
sets them for every text today. Text never has a shadow (UMG `ShadowOffset: 0` is always
written: a shadow offset adds to the line height).

## Values

- **Lengths** are px at 1920×1080, written without a unit (`margin: 0 10 0 9`, `font-size: 24`). Each
  engine scales the whole widget by its height / 1080. `letter-spacing` is the one value in `em`.
- **Colours** are sRGB `#RRGGBB` or `#RRGGBBAA` (UMG stores them linear).
- **Tokens**: `--name: value` in `:root`; `var(--name)` anywhere a value goes.

## Stylesheet

Unchanged from the Unreal markup: `:root` tokens; selectors are a type, `.class`es and/or `#name`,
compounded, never nested; precedence `#name` > `.class` > type, then source order; element attributes win
over every rule.

- **Theme tokens** `--bh-*` (`ground surface surface-hi line text muted accent on-accent ok warn err field
  field-hi bar scrim radius`): the `:root` values are the Dark theme. Every property set from one is
  re-coloured when the game picks another theme. `themes.json` holds all six.
- **Runtime states**: a rule naming a type and a class (`Box.row--focused`) is a state code switches at run
  time. Each backend emits a state table; the compiler refuses such classes in markup. A Box state paints
  like its base class (`Box.row--focused` like `.row`: plain fill or rounded); a state whose base class
  is on no Box (`Box.pad--xbox-a`) paints as a rounded Box.
- A static rule whose property UMG spells differently on the elements it matches (a class on both Text
  and Input setting `font-size`, a class on plain and rounded Boxes setting `background`) is refused:
  split the class.

## Portability rules

The compiler refuses, with the element's path:

1. A `Box` with a child and no `padding` (UMG's default is `4px 2px`, Godot's 0).
2. A rounded `Box` without `radius` (UMG's default is a pill).
3. `align-x` or `align-y` of `center` with unequal margins (or `Box` padding) on that axis: Slate shifts the
   child by the whole difference, Godot by half. Centre in a sized box and add a `Space` instead. (`start`
   and `end` agree.)
4. A runtime state class in markup.
5. A `font-weight` the family has no face for, or a `Text`/`Input` whose `font-family`, `font-size` or
   `color` does not resolve (UMG's own default is Roboto Bold 24 pt, which other engines do not have).
6. A `letter-spacing` that is not a whole number of 1/1000 em.
8. A `Box` without `background` (UMG fills it white).
7. Unknown elements, properties or values (with a "did you mean").

## Known differences

Measured by the visual gate, not refused:

- Text: font hinting and metrics; Slate rounds every glyph advance and truncates letter spacing to whole
  pixels.
- Godot `TextEdit` and `LineEdit` add their own caret and inner margins; the backend zeroes what it can.

## Open questions

1. `.frame-ring` (the newest clip frame's outline) sets no radius, so Unreal draws it as a pill today. Keep
   it (`radius: pill`, Unreal unchanged) or make it a rectangle (asset changes)?
2. Canonical names are Unreal's PascalCase. Unity's `bh-*` names move over when Unity joins.
