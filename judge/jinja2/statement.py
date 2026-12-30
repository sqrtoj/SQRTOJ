import re
from collections import Counter, namedtuple
from urllib.parse import quote, unquote

from django.core.cache import cache
from django.core.cache.utils import make_template_fragment_key
from django.template.loader import render_to_string
from lxml.html import Element, fromstring

from judge.caching import STATEMENT_FRAGMENTS
from . import registry
from .markdown import markdown
from .reference import reference

_NUMBER = r'(?:\s*#?\s*(\d+))?\s*:?'
_SECTION = re.compile(r'(?:examples?|samples?|tests?|sample tests?|test cases?|ví dụ|test mẫu)' + _NUMBER, re.I)
_INPUT = re.compile(r'(?:sample input|input mẫu|dữ liệu vào mẫu|đầu vào mẫu|ví dụ vào)' + _NUMBER, re.I)
_OUTPUT = re.compile(r'(?:sample output|output mẫu|kết quả mẫu|dữ liệu ra mẫu|đầu ra mẫu|ví dụ ra)' + _NUMBER, re.I)
_SHORT_INPUT = re.compile(r'(?:input|dữ liệu(?: vào)?|đầu vào)' + _NUMBER, re.I)
_SHORT_OUTPUT = re.compile(r'(?:output|kết quả|dữ liệu ra|đầu ra)' + _NUMBER, re.I)
_Column = namedtuple('_Column', 'kind heading block')
_Group = namedtuple('_Group', 'element anchor')


def _label(heading):
    return ' '.join(heading.text_content().split())


def _following(node, tag):
    if (node.tail or '').strip():
        return None
    sibling = node.getnext()
    if sibling is not None and sibling.tag == tag:
        return sibling


def _code_block(heading):
    block = _following(heading, 'pre')
    if block is not None:
        return block
    # markdown2 wraps a highlighted fence in a single, anonymous div.
    wrapper = _following(heading, 'div')
    if (wrapper is not None and wrapper.attrib == {'class': 'codehilite'} and
            len(wrapper) == 1 and wrapper[0].tag == 'pre' and
            not (wrapper.text or '').strip() and not (wrapper[0].tail or '').strip()):
        return wrapper


def _wrap_example(columns):
    group = Element('div', {'class': 'sample-pair' if len(columns) == 2 else 'sample-single'})
    columns[0].heading.addprevious(group)
    # Text following the last block belongs to the statement, outside the grid.
    last = columns[-1].block
    group.tail, last.tail = last.tail, None
    for kind, title, block in columns:
        column = Element('div', {'data-sample': kind})
        actions = Element('div', {'class': 'sample-actions'})
        actions.append(title)
        column.extend((actions, block))
        if block.tag == 'div':
            block.drop_tag()
        group.append(column)
    return group


def _unique_id(ids, preferred):
    anchor = preferred
    while anchor in ids:
        anchor += '-'
    ids[anchor] = 1
    return anchor


def _scope_booklet_ids(article, code):
    # An author can use the same heading ID and local footnote links in multiple tasks.
    ids = Counter()
    targets = {}
    for node in article.xpath('.//*[@id]'):
        original = node.get('id')
        anchor = _unique_id(ids, 'statement-%s-%s' % (code, original))
        targets.setdefault(original, anchor)
        node.set('id', anchor)
    for link in article.xpath('.//a[starts-with(@href, "#")]'):
        target = targets.get(unquote(link.get('href')[1:]))
        if target:
            link.set('href', '#' + quote(target, safe=''))


def _find_examples(article):
    first = None
    pairs = []
    sections = []
    for heading in article.xpath('./h2|./h3|./h4|./h5|./h6'):
        while sections and sections[-1].tag >= heading.tag:
            sections.pop()
        section = _SECTION.fullmatch(_label(sections[-1])) if sections else None
        sections.append(heading)
        block = _code_block(heading)
        if block is None:
            continue
        label = _label(heading)
        sample = _INPUT.fullmatch(label)
        if first is None and (sample or _OUTPUT.fullmatch(label)):
            first = _Column('input' if sample else 'output', heading, block)
        if not sample and section:
            sample = _SHORT_INPUT.fullmatch(label)
        if not sample:
            continue
        if section and section[1] and sample[1] and section[1] != sample[1]:
            continue
        other = _following(block, heading.tag)
        if other is None:
            continue
        match = _OUTPUT.fullmatch(_label(other))
        if not match and section:
            match = _SHORT_OUTPUT.fullmatch(_label(other))
        output = _code_block(other)
        if not match or match[1] != sample[1] or output is None:
            continue
        pairs.append((_Column('input', heading, block), _Column('output', other, output)))
    return pairs, first


def group_samples(article, code, *, sample_input='', sample_output='', editor=False):
    """Link only the groups we build, even if author HTML uses the same classes."""
    examples, first = _find_examples(article)
    if not examples and first and not (sample_input and sample_output):
        examples.append((first,))
    if not examples and not (sample_input or sample_output):
        return None

    groups = []
    ids = Counter(article.xpath('.//@id'))
    for index, columns in enumerate(examples, 1):
        target = columns[0].heading
        anchor = target.get('id')
        if not anchor or ids[anchor] > 1 or any(char.isspace() for char in anchor):
            suffix = '' if index == 1 else '-%d' % index
            anchor = _unique_id(ids, 'examples-' + code + suffix)
            target.set('id', anchor)
        target.set('tabindex', '-1')
        groups.append(_Group(_wrap_example(columns), anchor))
    if sample_input or sample_output:
        field_id = _unique_id(ids, 'sample-fields-' + code)
        fields = fromstring(render_to_string('problem/samples.html', {
            'sample_input': sample_input, 'sample_output': sample_output, 'sample_id': field_id,
        }))
        article.append(fields)
        groups.append(_Group(fields, field_id))
    if editor or len(groups) > 1:
        _add_navigation(groups, editor)
    return groups[0].anchor


def _add_navigation(groups, editor):
    for index, (group, _) in enumerate(groups):
        if len(groups) > 1:
            group.set('data-example', str(index + 1))
        controls = fromstring(render_to_string('problem/sample-navigation.html', {
            'editor': editor, 'position': index + 1, 'total': len(groups),
            'previous': groups[index - 1].anchor if index else None,
            'following': groups[index + 1].anchor if index + 1 < len(groups) else None,
        }))
        controls.tail, group.tail = group.tail, None
        group.addnext(controls)


@registry.function
def statement_body(problem, description, math_engine, language, sample_input, sample_output, view='problem'):
    # Cache the jump destination with the markup so the initial title has its final width.
    key = make_template_fragment_key(STATEMENT_FRAGMENTS[view], (problem.id, math_engine, language))

    def render():
        # A fixed root keeps a lone blockquote, spoiler or imported table out of the heading scan.
        markup = markdown(description, problem.markdown_style, math_engine, first_heading=2)
        article = reference('<div>%s</div>' % markup)
        if view == 'booklet':
            _scope_booklet_ids(article.tree, problem.code)
        anchor = group_samples(article.tree, problem.code, sample_input=sample_input, sample_output=sample_output,
                               editor=view == 'editor')
        return str(article), anchor

    return cache.get_or_set(key, render, 86400)
