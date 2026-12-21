import re

from django.core.cache import cache
from django.core.cache.utils import make_template_fragment_key
from lxml.html import Element

from judge.caching import STATEMENT_FRAGMENT
from . import registry
from .markdown import markdown
from .reference import reference

_INPUT = re.compile(r'(?:sample input|input mẫu|dữ liệu vào mẫu|đầu vào mẫu)\s*#?(\d*)\s*:?', re.I)
_OUTPUT = re.compile(r'(?:sample output|output mẫu|kết quả mẫu|dữ liệu ra mẫu|đầu ra mẫu)\s*#?(\d*)\s*:?', re.I)


def _following(node, tag):
    if (node.tail or '').strip():
        return None
    sibling = node.getnext()
    if sibling is not None and sibling.tag == tag:
        return sibling


def _pair_examples(heading, inputs, output_heading, outputs):
    pair = Element('div', {'class': 'sample-pair'})
    heading.addprevious(pair)
    # Text following the last block belongs to the statement, outside the grid.
    pair.tail, outputs.tail = outputs.tail, None
    for title, block in ((heading, inputs), (output_heading, outputs)):
        column = Element('div')
        column.extend((title, block))
        pair.append(column)


def group_samples(article, code):
    """Pair consecutive examples in the rendered statement and return the first usable anchor."""
    first = None
    first_pair = None
    for heading in article.xpath('./h2|./h3|./h4|./h5|./h6'):
        if heading.getparent() is not article:
            continue
        block = _following(heading, 'pre')
        if block is None:
            continue
        label = heading.text_content().strip()
        sample = _INPUT.fullmatch(label)
        if first is None and (sample or _OUTPUT.fullmatch(label)):
            first = heading
        if not sample:
            continue
        other = _following(block, heading.tag)
        if other is None:
            continue
        match = _OUTPUT.fullmatch(other.text_content().strip())
        output = _following(other, 'pre')
        if not match or match[1] != sample[1] or output is None:
            continue
        _pair_examples(heading, block, other, output)
        if first_pair is None:
            first_pair = heading

    target = first_pair if first_pair is not None else first
    if target is None:
        return None
    anchor = target.get('id')
    ids = article.xpath('.//@id')
    if not anchor or ids.count(anchor) > 1 or any(char.isspace() for char in anchor):
        ids = set(ids)
        anchor = 'examples-' + code
        while anchor in ids:
            anchor += '-'
        target.set('id', anchor)
    target.set('tabindex', '-1')
    return anchor


@registry.function
def statement_body(problem, description, math_engine, language):
    # Cache the jump destination with the markup so the initial title has its final width.
    key = make_template_fragment_key(STATEMENT_FRAGMENT, (problem.id, math_engine, language))

    def render():
        article = reference(markdown(description, problem.markdown_style, math_engine, first_heading=2))
        anchor = group_samples(article.tree, problem.code)
        return str(article), anchor

    return cache.get_or_set(key, render, 86400)
