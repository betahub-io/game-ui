"""Widget documents: one <Widget> holding one root element. Comments are kept."""

import os
import re
import xml.etree.ElementTree as ET

from . import vocab

DOCUMENT = "Widget"


class MarkupError(ValueError):
    pass


class Asset:
    def __init__(self, path, top):
        self.path = path
        self.top = top
        self.name = top.get("asset")
        self.styles = top.get("styles")
        self.root = top_root(top, path)
        self.lead_comments = []

    def engine_attr(self, engine, name):
        return self.top.get("%s.%s" % (engine, name))

    def elements(self):
        """Every element of the tree, depth first, comments left out."""
        return [e for e in self.root.iter() if is_element(e)]


def is_element(node):
    return isinstance(node.tag, str)


def children(node):
    return [c for c in node if is_element(c)]


def classes(node):
    return (node.get("class") or "").split()


def top_root(top, path):
    roots = children(top)
    if top.tag != DOCUMENT:
        raise MarkupError("%s: the document element must be <Widget>, not <%s>" % (path, top.tag))
    if not top.get("asset"):
        raise MarkupError("%s: <Widget> needs asset=" % path)
    if len(roots) != 1:
        raise MarkupError("%s: <Widget> holds exactly one root element, found %d" % (path, len(roots)))
    return roots[0]


def parse(text, path):
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
    try:
        top = ET.fromstring(text, parser=parser)
    except ET.ParseError as exc:
        raise MarkupError("%s: not well-formed XML: %s" % (path, exc))
    asset = Asset(path, top)
    head = text[:text.find("<" + DOCUMENT)]
    asset.lead_comments = re.findall(r"<!--(.*?)-->", head, re.S)
    for node in asset.elements():
        if node.tag not in vocab.ELEMENTS:
            raise MarkupError("%s: unknown element <%s>%s" % (
                path, node.tag, vocab.did_you_mean(node.tag, vocab.ELEMENTS)))
    return asset


def load(path):
    with open(path, "r", encoding="utf-8") as fh:
        return parse(fh.read(), path)


def load_dir(directory, suffix=".bhui.xml"):
    return [load(os.path.join(directory, f)) for f in sorted(os.listdir(directory)) if f.endswith(suffix)]
