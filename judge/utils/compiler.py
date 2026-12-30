import re
from io import StringIO
from typing import NamedTuple

# Keep the index small. The full log is always available independently.
MAX_DIAGNOSTICS = 6
MAX_LOG_LENGTH = 64 * 1024
MAX_MESSAGE_LENGTH = 240
_STYLE = re.compile(r'\x1b\[[0-9;:]*[mK]')
_FILE = r'(?P<file>[^:\s"<>]{1,512})'
_POSITION = r'(?P<line>[1-9][0-9]{0,7})(?::(?P<column>[1-9][0-9]{0,7}))?'
_DIAGNOSTIC = re.compile(_FILE + ':' + _POSITION + r':\s*(?P<kind>fatal error|error|warning):\s*(?P<message>.+)')
_PYTHON = re.compile(r'File "' + _FILE + r'", line (?P<line>[1-9][0-9]{0,7})$')
_RUST = re.compile(r'(?P<kind>error|warning)(?:\[\w+\])?:\s*(?P<message>.+)')
_RUST_LOCATION = re.compile(r'-->\s*' + _FILE + ':' + _POSITION + '$')
_UNMAPPED = re.compile(r'(?:^|:\s*)(?:fatal error|error|warning)(?:\[\w+\])?:|undefined reference to ')
_NON_PRINTABLE_ASCII = re.compile(r'[^ -~]')


class CompilerIssue(NamedTuple):
    position: str
    message: str
    warning: bool


def _messages(lines, extension):
    for index, text in enumerate(lines):
        location = _DIAGNOSTIC.fullmatch(text)
        if location:
            yield location, location['message'], location['kind'] == 'warning'
        elif extension == 'py' and (location := _PYTHON.fullmatch(text)):
            # Only a syntax error block, never arbitrary traceback frames.
            for detail in lines[index + 1:index + 4]:
                if _PYTHON.fullmatch(detail):
                    break
                if detail.startswith(('SyntaxError:', 'IndentationError:', 'TabError:')):
                    yield location, detail, False
                    break
        elif extension == 'rs' and index + 1 < len(lines) and (header := _RUST.fullmatch(text)):
            location = _RUST_LOCATION.fullmatch(lines[index + 1])
            yield location, header['message'], header['kind'] == 'warning'
        elif _UNMAPPED.search(text):
            yield None, text, False


def _column_limits(source, requested):
    # Index only referenced lines, once, even for a large source or repeated diagnostics.
    limits = {}
    with StringIO(source, newline=None) as lines:
        for number, text in enumerate(lines, 1):
            if number in requested:
                # After a tab or non-ASCII character, byte, display and editor offsets can differ.
                boundary = _NON_PRINTABLE_ASCII.search(text)
                limits[number] = (boundary.start() if boundary else len(text)) + 1
                if len(limits) == len(requested):
                    break
    return limits


def compiler_issues(output, code, extension, read_source):
    """Index recognised locations in one submitted file. Never interpret a path as a URL."""
    filenames = {'%s.%s' % (name, extension) for name in (code, 'main', 'Main', 'solution', 'source')}
    incomplete = len(output) > MAX_LOG_LENGTH
    if incomplete:
        output = output[:MAX_LOG_LENGTH].rpartition('\n')[0]
    lines = [line.strip() for line in _STYLE.sub('', output).splitlines()]
    candidates = []
    for location, message, warning in _messages(lines, extension):
        if not location or location['file'].removeprefix('./') not in filenames:
            incomplete = True
            continue
        candidates.append((int(location['line']), location.groupdict().get('column'), message, warning))
    if not candidates:
        return [], incomplete

    limits = _column_limits(read_source() or '', {line for line, *_ in candidates})
    issues = []
    for line, column, message, warning in candidates:
        if line not in limits:
            incomplete = True
            continue
        position = '%d:%s' % (line, column) if column and int(column) <= limits[line] else str(line)
        if len(message) > MAX_MESSAGE_LENGTH:
            message = message[:MAX_MESSAGE_LENGTH - 1] + '…'
            incomplete = True
        issue = CompilerIssue(position, message, warning)
        if issue in issues:
            continue
        if len(issues) == MAX_DIAGNOSTICS:
            incomplete = True
            break
        issues.append(issue)
    return issues, incomplete
