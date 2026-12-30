from unittest import TestCase
from unittest.mock import Mock

from judge.utils.compiler import CompilerIssue, MAX_DIAGNOSTICS, MAX_LOG_LENGTH, MAX_MESSAGE_LENGTH, compiler_issues


class CompilerIssuesTestCase(TestCase):
    def test_compiler_order_ansi_duplicates_and_one_source_read(self):
        read = Mock(return_value='int x;\r\nabc\r\n')
        warning = '\033[1m\033[K./ranges.cpp:2:4:\033[m warning: unused variable'
        error = 'ranges.cpp:1:3: fatal error: missing <vector>'
        log = '\n'.join((warning, '  2 | abc', '    |    ^', warning, error))
        issues, incomplete = compiler_issues(log, 'ranges', 'cpp', read)
        self.assertEqual(issues, [CompilerIssue('2:4', 'unused variable', True),
                                  CompilerIssue('1:3', 'missing <vector>', False)])
        self.assertFalse(incomplete)
        read.assert_called_once_with()

    def test_unrelated_or_invalid_diagnostics_do_not_fetch_code(self):
        read = Mock()
        for name in ('/usr/include/main.cpp', '../ranges.cpp', 'header.h', 'other.cpp', 'ranges.py', 'file/main.cpp'):
            self.assertEqual(compiler_issues(name + ':1:2: error: bad', 'ranges', 'cpp', read), ([], True))
        for log in ('error without position', 'main.cpp:0:1: error: bad', 'main.cpp:1:0: error: bad',
                    'main.cpp:1:2: note: another declaration', 'main.cpp:1:123456789: warning: long'):
            self.assertFalse(compiler_issues(log, 'ranges', 'cpp', read)[0])
        read.assert_not_called()

    def test_real_lines_only_and_fall_back_when_columns_are_ambiguous(self):
        source = '\r\n\tint n;\réx\nabc\n'
        log = '\n'.join('ranges.cpp:%s: error: bad' % pos for pos in ('1:1', '2:3', '3:2', '4:5', '4:4', '5'))
        issues, incomplete = compiler_issues(log, 'ranges', 'cpp', lambda: source)
        self.assertTrue(incomplete)
        self.assertEqual([issue.position for issue in issues], ['1:1', '2', '3', '4', '4:4'])
        for unavailable in ('', None):
            self.assertEqual(compiler_issues(log, 'ranges', 'cpp', lambda: unavailable), ([], True))

    def test_python_syntax_error_and_rust_primary_location(self):
        python = '  File "ranges.py", line 2\n    if True\n           ^\nSyntaxError: expected colon'
        rust = 'error[E0425]: not found\n  --> main.rs:2:1\n  |\n  2 | x'
        self.assertEqual(compiler_issues(python, 'ranges', 'py', lambda: 'one\ntwo'),
                         ([CompilerIssue('2', 'SyntaxError: expected colon', False)], False))
        self.assertEqual(compiler_issues(rust, 'ranges', 'rs', lambda: 'one\ntwo'),
                         ([CompilerIssue('2:1', 'not found', False)], False))
        traceback = '  File "ranges.py", line 2, in main\n    other()\nRuntimeError: error'
        self.assertFalse(compiler_issues(traceback, 'ranges', 'py', lambda: 'one\ntwo')[0])

    def test_large_file_columns_preserve_compiler_order_and_handle_the_last_line(self):
        source = 'line\r\n' * 5000 + 'x' * 132000 + '\tend\rfinal'
        positions = ('5002:6', '5001:132001', '2:5', '5001:132002', '5003:1')
        log = '\n'.join('main.cpp:%s: error: unknown identifier' % pos for pos in positions)
        issues, incomplete = compiler_issues(log, 'ranges', 'cpp', lambda: source)
        self.assertTrue(incomplete)
        self.assertEqual([issue.position for issue in issues], ['5002:6', '5001:132001', '2:5', '5001'])

    def test_a_truncated_location_never_opens_a_link(self):
        log = 'notes\n' + ' ' * (MAX_LOG_LENGTH - 36) + 'main.cpp:1:2: error: incomplete diagnostic'
        read = Mock()
        self.assertEqual(compiler_issues(log, 'ranges', 'cpp', read), ([], True))
        read.assert_not_called()

    def test_keep_the_log_visible_if_the_index_is_partial(self):
        first = 'main.cpp:1: error: one'
        for more in ('\nld: error: linking failed', '\nmain.cpp:0: error: two', '\nother.cpp:1: error: two',
                     '\nmain.cpp:1: error: ' + 'x' * MAX_LOG_LENGTH):
            self.assertEqual(compiler_issues(first + more, 'ranges', 'cpp', lambda: 'x'),
                             ([CompilerIssue('1', 'one', False)], True))
        log = '\n'.join('main.cpp:1: error: %d %s' % (n, 'x' * 256) for n in range(MAX_DIAGNOSTICS + 1))
        issues, incomplete = compiler_issues(log, 'ranges', 'cpp', lambda: 'x')
        self.assertTrue(incomplete)
        self.assertEqual(len(issues), MAX_DIAGNOSTICS)
        self.assertTrue(all(len(issue.message) <= MAX_MESSAGE_LENGTH for issue in issues))
