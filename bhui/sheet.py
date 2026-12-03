"""Stylesheets: tokens in :root, then rules of a type, .classes and/or #name.

Selectors are compounded but never nested or listed. Comments before a rule stay with it, so
backends can carry them into the stylesheets they write.
"""

import re

COMMENT_RE = re.compile(r"/\*.*?\*/", re.S)
BLOCK_RE = re.compile(r"([^{}]+?)\s*\{([^{}]*)\}", re.S)
SELECTOR_RE = re.compile(r"^(?P<type>[A-Za-z_]\w*)?(?P<rest>(?:[.#][A-Za-z_][\w-]*)*)$")
TOKEN_RE = re.compile(r"^--[A-Za-z0-9_-]+$")
VAR_RE = re.compile(r"var\(\s*(--[A-Za-z0-9_-]+)\s*\)")
WHOLE_VAR_RE = re.compile(r"^\s*var\(\s*(--[A-Za-z0-9_-]+)\s*\)\s*$")
ROOT = ":root"
MAX_TOKEN_DEPTH = 16
THEME_PREFIX = "--bh-"


class SheetError(ValueError):
    pass


class Rule:
    def __init__(self, selector, decls, comment, order, multiline):
        self.selector = selector
        self.decls = decls
        self.comment = comment
        self.order = order
        self.multiline = multiline

    @property
    def runtime(self):
        """A type and a class: a state the game switches at run time."""
        return bool(self.selector["type"] and self.selector["classes"] and not self.selector["ids"])

    @property
    def specificity(self):
        s = self.selector
        return (len(s["ids"]), len(s["classes"]), 1 if s["type"] else 0)

    def text(self):
        s = self.selector
        return (s["type"] or "") + "".join("." + c for c in s["classes"]) + "".join("#" + i for i in s["ids"])

    def matches(self, tag, name, classes):
        s = self.selector
        if s["type"] and s["type"] != tag:
            return False
        if any(i != name for i in s["ids"]):
            return False
        return all(c in classes for c in s["classes"])


class Sheet:
    def __init__(self, tokens, root_comment, root_multiline, rules, trailing):
        self.tokens = tokens
        self.root_comment = root_comment
        self.root_multiline = root_multiline
        self.rules = rules
        self.trailing = trailing

    def resolve(self, raw, where, depth=0):
        """`raw` with every var() replaced by its token's value."""
        if depth > MAX_TOKEN_DEPTH:
            raise SheetError("%s: tokens refer to each other in a loop" % where)

        def sub(match):
            name = match.group(1)
            if name not in self.tokens:
                raise SheetError("%s: unknown token %s" % (where, name))
            return self.resolve(self.tokens[name], where, depth + 1)
        return VAR_RE.sub(sub, raw)

    def theme_token(self, raw):
        """The --bh-* token a value is exactly, or None."""
        match = WHOLE_VAR_RE.match(raw)
        if match and match.group(1).startswith(THEME_PREFIX):
            return match.group(1)
        return None

    def runtime_classes(self):
        return {c for r in self.rules if r.runtime for c in r.selector["classes"]}


def parse_selector(text, where):
    match = SELECTOR_RE.match(text.strip())
    if not match or not text.strip():
        raise SheetError("%s: cannot read selector %r" % (where, text))
    rest = re.findall(r"([.#])([A-Za-z_][\w-]*)", match.group("rest"))
    return {"type": match.group("type"), "classes": [n for k, n in rest if k == "."],
            "ids": [n for k, n in rest if k == "#"]}


def parse_decls(body, where):
    decls = []
    for part in body.split(";"):
        if not part.strip():
            continue
        if ":" not in part:
            raise SheetError("%s: %r is not `property: value`" % (where, part.strip()))
        prop, value = part.split(":", 1)
        decls.append((prop.strip(), " ".join(value.split())))
    return decls


def parse(text, name="stylesheet"):
    tokens, root_comment, root_multiline, rules = {}, None, False, []
    pos, pending = 0, []
    pattern = re.compile(r"(/\*.*?\*/)|([^{}/]+?\{[^{}]*\})", re.S)
    while True:
        match = pattern.search(text, pos)
        if not match:
            if text[pos:].strip():
                raise SheetError("%s: cannot read %r" % (name, text[pos:].strip()[:40]))
            break
        if text[pos:match.start()].strip():
            raise SheetError("%s: cannot read %r" % (name, text[pos:match.start()].strip()[:40]))
        pos = match.end()
        if match.group(1):
            pending.append(match.group(1))
            continue
        block = BLOCK_RE.match(match.group(2).strip())
        selector_text, body = block.group(1).strip(), block.group(2)
        comment = "\n".join(pending) if pending else None
        pending = []
        where = "%s: %s" % (name, selector_text)
        decls = parse_decls(body, where)
        multiline = "\n" in body
        if selector_text == ROOT:
            for prop, value in decls:
                if not TOKEN_RE.match(prop):
                    raise SheetError("%s: %s is not a --token" % (where, prop))
                tokens[prop] = value
            root_comment, root_multiline = comment, multiline
            continue
        rules.append(Rule(parse_selector(selector_text, where), decls, comment, len(rules), multiline))
    return Sheet(tokens, root_comment, root_multiline, rules, "\n".join(pending) if pending else None)
