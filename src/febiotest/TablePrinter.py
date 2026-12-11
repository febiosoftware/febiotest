from typing import Any, Sequence
import os
import sys

class TablePrinter:
    """Formats and prints aligned ASCII tables to the console.

    Attributes:
        num_columns: The fixed number of columns in the table.
        padding: Extra spaces added to automatic column widths.
        sep: The delimiter string placed between columns.
        headers: The list of column header titles.
        widths: The character width assigned to each column.
    """

    def __init__(self, num_columns: int, padding: int = 2, sep: str = " | ") -> None:
        if not isinstance(num_columns, int) or isinstance(num_columns, bool) or num_columns <= 0:
            raise ValueError("num_columns must be at least 1.")
        if not isinstance(padding, int) or isinstance(padding, bool) or padding < 0:
            raise ValueError("padding must be a nonnegative integer.")
        
        self.num_columns = num_columns
        self.padding = padding
        self.sep = sep
        
        # Internal state initialized with sensible defaults
        self.headers: list[str] = []
        self.widths: list[int] = [0] * num_columns
        self.alignments: list[str] = ["left"] * num_columns
        self.color_enabled = False

    @staticmethod
    def _supports_color(stream) -> bool:
        """Check terminal support and enable Windows virtual terminal processing."""
        if not stream.isatty() or os.environ.get("TERM") == "dumb" or os.environ.get("NO_COLOR"):
            return False
        if os.name == "nt":
            import ctypes
            try:
                import msvcrt
                from ctypes import wintypes
                handle = msvcrt.get_osfhandle(stream.fileno())
                mode = wintypes.DWORD()
                kernel = ctypes.windll.kernel32
                kernel.GetConsoleMode.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
                kernel.SetConsoleMode.argtypes = (wintypes.HANDLE, wintypes.DWORD)
                return bool(kernel.GetConsoleMode(handle, ctypes.byref(mode)) and
                            kernel.SetConsoleMode(handle, mode.value | 0x0004))
            except (OSError, ValueError, AttributeError):
                return False
        return True

    def set_color_enabled(self, enabled: bool) -> None:
        """Enable color when supported, or disable it without a capability check."""
        self.color_enabled = False
        if enabled:
            self.color_enabled = self._supports_color(sys.stdout)
            if not self.color_enabled:
                print("Warning: color printing is not supported.", file=sys.stderr)

    def set_headers(self, headers: Sequence[str]) -> None:
        """Sets the column headers and calculates minimum column widths."""

        self._validate_length(headers)
        self.headers = [str(h) for h in headers]
        
        # Set each column's width to fit its header plus padding
        self.widths = [max(width, len(h) + self.padding)
                       for width, h in zip(self.widths, self.headers)]

    def set_widths(self, widths: Sequence[int]) -> None:
        """Manually overrides all column widths at once."""
        self._validate_length(widths)
        for width in widths:
            self._validate_width(width)
        self.widths = list(widths)

    def set_column_width(self, col_index: int, width: int) -> None:
        """Manually overrides the width of a single column."""
        if not 0 <= col_index < self.num_columns:
            raise IndexError("Column index out of range.")
        self._validate_width(width)
        self.widths[col_index] = width

    def set_alignments(self, alignments: Sequence[str]) -> None:
        """Set each column's row alignment to 'left' or 'right'."""
        self._validate_length(alignments)
        if any(alignment not in ("left", "right") for alignment in alignments):
            raise ValueError("Alignments must be 'left' or 'right'.")
        self.alignments = list(alignments)

    def print_headers(self) -> None:
        """Prints the header row followed by a divider line."""
        if not self.headers:
            raise RuntimeError("Headers have not been set.")
        
        self._print_row(self.headers, self.alignments)
        
        # Build a matching divider line (e.g., ------+--------)
        divider_parts = ["-" * w for w in self.widths]
        divider_sep = self.sep.replace(" ", "-")
        print(divider_sep.join(divider_parts), flush=True)

    def print_row(self, values: Sequence[Any], colors: Sequence[str | None] | None = None) -> None:
        """Formats and prints a single row of values."""
        self._print_row(values, self.alignments, colors)

    def _print_row(self, values: Sequence[Any], alignments: Sequence[str],
                   colors: Sequence[str | None] | None = None) -> None:
        self._validate_length(values)
        if colors is not None:
            self._validate_length(colors)
        texts = [str(value) for value in values]
        # Rows are printed as they arrive; widen columns rather than lose data.
        widths = [max(width, len(text)) for width, text in zip(self.widths, texts)]
        formatted_cells = []
        for index, (text, width, alignment) in enumerate(zip(texts, widths, alignments)):
            padded = text.rjust(width) if alignment == "right" else text.ljust(width)
            color = colors[index] if self.color_enabled and colors is not None else None
            formatted_cells.append(f"\x1b[{color}m{padded}\x1b[0m" if color else padded)
            
        print(self.sep.join(formatted_cells), flush=True)

    @staticmethod
    def _validate_width(width: int) -> None:
        if not isinstance(width, int) or isinstance(width, bool) or width <= 0:
            raise ValueError("Column widths must be positive integers.")

    def _validate_length(self, items: Sequence[Any]) -> None:
        """Ensures passed sequences match the table's column count."""
        if len(items) != self.num_columns:
            raise ValueError(f"Expected {self.num_columns} items, got {len(items)}.")
