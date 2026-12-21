from django.utils.html import format_html
from django.utils.safestring import mark_safe

__all__ = ['highlight_code', 'source_listing']

# Avoid constructing a token span and an interactive gutter for unbounded input.
MAX_HIGHLIGHT_CHARS = 128 * 1024
MAX_NUMBERED_LINES = 4096


def _make_pre_code(code):
    return format_html('<pre><code>{0}</code></pre>', code)


try:
    import pygments
    import pygments.lexers
    import pygments.formatters
    import pygments.util
except ImportError:
    pygments = None

    def highlight_code(code, language, cssclass=None):
        return _make_pre_code(code)
else:
    def highlight_code(code, language, cssclass='codehilite'):
        try:
            lexer = pygments.lexers.get_lexer_by_name(language)
        except pygments.util.ClassNotFound:
            return _make_pre_code(code)

        return mark_safe(
            pygments.highlight(code, lexer, pygments.formatters.HtmlFormatter(cssclass=cssclass, wrapcode=True)),
        )


def _source_lines(text, language):
    if pygments is not None:
        try:
            lexer = pygments.lexers.get_lexer_by_name(language, stripnl=False, ensurenl=False)
        except pygments.util.ClassNotFound:
            pass
        else:
            # Some lexers normalise the input. Prefer faithful plain text in that case.
            tokens = list(lexer.get_tokens(text))
            if ''.join(value for _, value in tokens) == text:
                html = pygments.format(tokens, pygments.formatters.HtmlFormatter(nowrap=True))
                return [mark_safe(line) for line in html.removesuffix('\n').split('\n')]
    return text.removesuffix('\n').split('\n')


def source_listing(source, language):
    text = source.replace('\r\n', '\n').replace('\r', '\n')
    count = text.count('\n') + int(bool(text) and not text.endswith('\n'))
    numbered = 0 < count <= MAX_NUMBERED_LINES and len(text) <= MAX_HIGHLIGHT_CHARS
    return {
        'line_count': count,
        'source_lines': _source_lines(text, language) if numbered else None,
        'source_text': text,
        # HTML parsers normalise CR and NUL. Only embed a second copy when needed.
        'source_original': source if '\r' in source or '\0' in source else None,
    }
