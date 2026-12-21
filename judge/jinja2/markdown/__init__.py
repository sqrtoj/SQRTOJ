import logging
import re
import threading

import markdown2
from bleach.css_sanitizer import CSSSanitizer
from bleach.sanitizer import Cleaner
from django.conf import settings
from django.utils.translation import gettext as _
from lxml import html
from lxml.etree import ParserError, XMLSyntaxError
from markupsafe import Markup

from judge.jinja2.markdown.lazy_load import lazy_load as lazy_load_processor
from judge.utils.camo import client as camo_client
from .bleach_whitelist import all_styles, mathml_attrs, mathml_tags
from .. import registry

logger = logging.getLogger('judge.html')

NOFOLLOW_WHITELIST = settings.NOFOLLOW_EXCLUDED


cleaner_cache = {}
cleaner_cache_lock = threading.Lock()

FENCE_START_RE = re.compile(r'^[ ]{0,3}(`{3,}|~{3,})')
HEADER_TAG_RE = re.compile(r'<(/?)h([1-9][0-9]*)(?=[>\s])([^>]*)>')
INLINE_TEX_PAREN_RE = re.compile(r'(?<!\\)((?:\\\\)*)\\\((.+?)(?<!\\)((?:\\\\)*)\\\)', re.DOTALL)
DISPLAY_TEX_BRACKET_RE = re.compile(r'(?<!\\)((?:\\\\)*)\\\[(.+?)(?<!\\)((?:\\\\)*)\\\]', re.DOTALL)
TEX_DOLLAR_RE = re.compile(
    r'(?<!\\)((?:\\\\)*)'
    r'(?:'
    r'(\$\$.+?(?<!\\)(?:\\\\)*\$\$)'
    r'|'
    r'(?<!\$)\$(?!\$)(.+?)(?<!\\)((?:\\\\)*)(?<!\$)\$(?!\$)'
    r')',
    re.DOTALL,
)


def _replace_tex_dollar(match):
    prefix = match.group(1)
    if match.group(2) is not None:
        return prefix + match.group(2)
    return prefix + '~' + match.group(3) + match.group(4) + '~'


def _normalize_math_plain(text):
    text = DISPLAY_TEX_BRACKET_RE.sub(r'\1$$\2\3$$', text)
    text = INLINE_TEX_PAREN_RE.sub(r'\1~\2\3~', text)
    text = TEX_DOLLAR_RE.sub(_replace_tex_dollar, text)
    return text


def _has_odd_preceding_backslashes(text, pos):
    count = 0
    idx = pos - 1
    while idx >= 0 and text[idx] == '\\':
        count += 1
        idx -= 1
    return (count % 2) == 1


def _normalize_math_non_fenced(text):
    out = []
    pos = 0
    length = len(text)
    plain_start = 0

    while pos < length:
        tick_pos = text.find('`', pos)
        if tick_pos == -1:
            break

        if _has_odd_preceding_backslashes(text, tick_pos):
            pos = tick_pos + 1
            continue

        tick_end = tick_pos
        while tick_end < length and text[tick_end] == '`':
            tick_end += 1
        tick_count = tick_end - tick_pos

        search = tick_end
        close_pos = -1
        while search < length:
            cand = text.find('`', search)
            if cand == -1:
                break
            cand_end = cand
            while cand_end < length and text[cand_end] == '`':
                cand_end += 1
            if cand_end - cand == tick_count:
                close_pos = cand_end
                break
            search = cand_end

        if close_pos == -1:
            pos = tick_end
            continue

        if tick_pos > plain_start:
            out.append(_normalize_math_plain(text[plain_start:tick_pos]))
        out.append(text[tick_pos:close_pos])
        pos = close_pos
        plain_start = close_pos

    if plain_start < length:
        out.append(_normalize_math_plain(text[plain_start:]))
    return ''.join(out)


def _normalize_math_delimiters(text):
    out = []
    plain_lines = []
    fence_char = None
    fence_len = 0

    for line in text.splitlines(keepends=True):
        if fence_char is None:
            match = FENCE_START_RE.match(line)
            if match:
                fence = match.group(1)
                rest = line[match.end():]
                if fence[0] != '`' or '`' not in rest:
                    if plain_lines:
                        out.append(_normalize_math_non_fenced(''.join(plain_lines)))
                        plain_lines = []
                    fence_char = fence[0]
                    fence_len = len(fence)
                    out.append(line)
                    continue
            plain_lines.append(line)
        else:
            out.append(line)
            stripped = line.lstrip(' ')
            leading_spaces = len(line) - len(stripped)
            if leading_spaces <= 3 and stripped.startswith(fence_char * fence_len):
                remainder = stripped.lstrip(fence_char)
                if remainder.strip() == '':
                    fence_char = None
                    fence_len = 0

    if plain_lines:
        out.append(_normalize_math_non_fenced(''.join(plain_lines)))
    return ''.join(out)


def get_cleaner(name, params):
    cleaner = cleaner_cache.get(name)
    if cleaner is not None:
        return cleaner

    with cleaner_cache_lock:
        cleaner = cleaner_cache.get(name)
        if cleaner is not None:
            return cleaner

        params = params.copy()
        styles = params.pop('styles', None)
        if styles:
            params['css_sanitizer'] = CSSSanitizer(allowed_css_properties=all_styles if styles is True else styles)

        if params.pop('mathml', False):
            params['tags'] = list(params.get('tags', [])) + mathml_tags
            params['attributes'] = params.get('attributes', {}).copy()
            params['attributes'].update(mathml_attrs)

        cleaner = cleaner_cache[name] = Cleaner(**params)
        return cleaner


def fragments_to_tree(fragment):
    tree = html.Element('div')
    try:
        parsed = html.fragments_fromstring(fragment, parser=html.HTMLParser(recover=True))
    except (XMLSyntaxError, ParserError) as e:
        if fragment and (not isinstance(e, ParserError) or e.args[0] != 'Document is empty'):
            logger.exception('Failed to parse HTML string')
        return tree

    if parsed and isinstance(parsed[0], str):
        tree.text = parsed[0]
        parsed = parsed[1:]
    tree.extend(parsed)
    return tree


def strip_paragraphs_tags(tree):
    for p in reversed(tree.xpath('.//p')):
        parent = p.getparent()
        if parent is None:
            continue
        prev = p.getprevious()
        children = list(p)
        if children:
            if p.tail:
                children[-1].tail = (children[-1].tail or '') + p.tail
            for child in reversed(children):
                p.addnext(child)
            leading_text = p.text or ''
        else:
            leading_text = (p.text or '') + (p.tail or '')

        if leading_text:
            if prev is not None:
                prev.tail = (prev.tail or '') + leading_text
            else:
                parent.text = (parent.text or '') + leading_text
        parent.remove(p)


def fragment_tree_to_str(tree):
    return html.tostring(tree, encoding='unicode')[len('<div>'):-len('</div>')]


def convert_spoilers(tree):
    # Keep both Markdown's >! syntax and imported HTML usable without JavaScript.
    for quote in tree.iter('blockquote'):
        if 'spoiler' not in quote.get('class', '').split():
            continue
        quote.tag = 'details'
        label = html.Element('summary')
        label.text = _('Hidden content')
        label.tail = quote.text
        quote.text = None
        quote.insert(0, label)


def inc_header(text, level):
    return HEADER_TAG_RE.sub(
        lambda x: '<' + x.group(1) + 'h' + str(min(int(x.group(2)) + level, 6)) + x.group(3) + '>',
        text,
    )


def add_table_class(text):
    if '<table' not in text.lower():
        return text
    tree = fragments_to_tree(text)
    for table in tree.xpath('.//table'):
        classes = table.get('class', '').split()
        for cls in ('table', 'table-bordered'):
            if cls not in classes:
                classes.append(cls)
        table.set('class', ' '.join(classes))
        parent = table.getparent()
        if parent is None:
            continue
        if parent.tag == 'div' and 'table-responsive' in parent.get('class', '').split():
            continue
        wrapper = html.Element('div', {'class': 'table-responsive'})
        wrapper.tail = table.tail
        table.tail = None
        parent.replace(table, wrapper)
        wrapper.append(table)
    return fragment_tree_to_str(tree)


@registry.filter
def markdown(text, style, math_engine=None, lazy_load=False, strip_paragraphs=False, first_heading=None):
    text = _normalize_math_delimiters(text or '')

    styles = settings.MARKDOWN_STYLES.get(style, settings.MARKDOWN_DEFAULT_STYLE)
    if styles.get('safe_mode', True):
        safe_mode = 'escape'
    else:
        safe_mode = None

    extras = ['vnoj-latex', 'spoiler', 'fenced-code-blocks', 'cuddled-lists', 'tables', 'strike']
    if styles.get('nofollow', True):
        extras.append('nofollow')

    bleach_params = styles.get('bleach', {})

    post_processors = []
    if styles.get('use_camo', False) and camo_client is not None:
        post_processors.append(camo_client.update_tree)
    if lazy_load:
        post_processors.append(lazy_load_processor)

    result = markdown2.markdown(text, safe_mode=safe_mode, extras=extras)

    if 'spoiler' in result and '<blockquote' in result:
        post_processors.append(convert_spoilers)
    result = add_table_class(result)
    if first_heading is None:
        result = inc_header(result, 2)
    else:
        # Statements may start with either # or ##. Preserve relative depth below their page title.
        levels = (int(tag.group(2)) for tag in HEADER_TAG_RE.finditer(result))
        result = inc_header(result, first_heading - min(levels, default=first_heading))

    if post_processors or strip_paragraphs:
        tree = fragments_to_tree(result)
        for processor in post_processors:
            processor(tree)
        if strip_paragraphs:
            strip_paragraphs_tags(tree)
        result = fragment_tree_to_str(tree)
    if bleach_params:
        result = get_cleaner(style, bleach_params).clean(result)
    return Markup(result)
