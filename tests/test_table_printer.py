import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch

from febiotest.TablePrinter import TablePrinter


class TablePrinterTests(unittest.TestCase):
    def test_invalid_table_inputs(self):
        for args in ((0,), (True,), (1, -1), (1, True)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                TablePrinter(*args)
        table = TablePrinter(2)
        with self.assertRaises(RuntimeError):
            table.print_headers()
        with self.assertRaises(IndexError):
            table.set_column_width(2, 1)
        for action in (lambda: table.set_widths([1, 0]), lambda: table.set_alignments(['left', 'center']),
                       lambda: table.set_headers(['only one']), lambda: table.print_row(['one'])):
            with self.subTest(action=action), self.assertRaises(ValueError):
                action()

    @unittest.skipUnless(__import__('os').name == 'nt', 'Windows console API')
    def test_windows_console_color_success_and_failure(self):
        import ctypes
        stream = SimpleNamespace(isatty=lambda: True, fileno=lambda: 1)
        kernel = SimpleNamespace(GetConsoleMode=unittest.mock.MagicMock(return_value=1),
                                 SetConsoleMode=unittest.mock.MagicMock(return_value=1))
        with patch.dict('os.environ', {'TERM': 'xterm', 'NO_COLOR': ''}), \
             patch('msvcrt.get_osfhandle', return_value=1), patch.object(ctypes.windll, 'kernel32', kernel):
            self.assertTrue(TablePrinter._supports_color(stream))
            kernel.SetConsoleMode.return_value = 0
            self.assertFalse(TablePrinter._supports_color(stream))
        with patch.dict('os.environ', {'TERM': 'xterm', 'NO_COLOR': ''}), \
             patch('msvcrt.get_osfhandle', side_effect=OSError('bad handle')):
            self.assertFalse(TablePrinter._supports_color(stream))
    def test_first_column_left_and_other_columns_right(self):
        table = TablePrinter(3, padding=0)
        table.set_headers(["File", "Count", "Time"])
        table.set_alignments(["left", "right", "right"])
        output = StringIO()
        with redirect_stdout(output):
            table.print_headers()
            table.print_row(["a", 12, 3.5])
        self.assertEqual(output.getvalue().splitlines(), [
            "File | Count | Time",
            "-----|-------|-----",
            "a    |    12 |  3.5",
        ])

    def test_color_does_not_change_padding(self):
        table = TablePrinter(2, padding=0)
        table.set_widths([4, 5])
        table.set_alignments(["left", "right"])
        output = StringIO()
        with redirect_stdout(output), patch.object(table, "_supports_color", return_value=True):
            table.set_color_enabled(True)
            table.print_row(["a", "12"], [None, "32"])
        self.assertEqual(output.getvalue(), "a    | \x1b[32m   12\x1b[0m\n")

    def test_color_is_disabled_by_default_and_can_be_disabled_again(self):
        table = TablePrinter(1)
        output = StringIO()
        with redirect_stdout(output), patch.object(table, "_supports_color", return_value=True) as check:
            table.print_row(["first"], ["32"])
            table.set_color_enabled(True)
            table.print_row(["second"], ["32"])
            table.set_color_enabled(False)
            table.print_row(["third"], ["32"])
        self.assertEqual(output.getvalue().splitlines(), ["first", "\x1b[32msecond\x1b[0m", "third"])
        check.assert_called_once()

    def test_unsupported_color_warns_once_and_rows_are_plain(self):
        table = TablePrinter(1)
        output, warning = StringIO(), StringIO()
        with redirect_stdout(output), redirect_stderr(warning), patch.object(table, "_supports_color", return_value=False):
            table.set_color_enabled(True)
            table.print_row(["one"], ["31"])
            table.print_row(["two"], ["33"])
        self.assertEqual(output.getvalue(), "one\ntwo\n")
        self.assertEqual(warning.getvalue(), "Warning: color printing is not supported.\n")

    def test_redirected_or_dumb_terminal_has_no_color(self):
        self.assertFalse(TablePrinter._supports_color(SimpleNamespace(isatty=lambda: False)))
        with patch.dict("os.environ", {"TERM": "dumb"}):
            self.assertFalse(TablePrinter._supports_color(SimpleNamespace(isatty=lambda: True)))
        with patch.dict("os.environ", {"NO_COLOR": "1"}):
            self.assertFalse(TablePrinter._supports_color(SimpleNamespace(isatty=lambda: True)))
