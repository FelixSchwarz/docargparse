from typing import Optional

from docargparse.ast import Span


__all__ = ["SpecError", "UnsupportedPattern", "UsageError", "describe_position", "line_and_column"]


class SpecError(ValueError):
    """
    The docstring is not a valid description of a command line.

    `line` and `column` start at 1 and refer to the original docstring. They are `None` if the
    problem is not related to a specific position.
    """

    def __init__(self, reason: str, source: str = "", span: Optional[Span] = None) -> None:
        self.reason = reason
        self.line: Optional[int] = None
        self.column: Optional[int] = None
        message = reason
        if span is not None:
            self.line, self.column = line_and_column(source, span.start)
            message = f"{_excerpt(source, span, self.line, self.column)}\n{reason}"
        super().__init__(message)


class UnsupportedPattern(SpecError):
    """
    The docstring is valid but docargparse can not express it with argparse.
    """


class UsageError(SystemExit):
    """
    The arguments on the command line are invalid.
    """

    def __init__(self, message: str, status: int) -> None:
        super().__init__(message, status)
        self.message = message
        self.code = status

    def __str__(self) -> str:
        return self.message


def describe_position(source: str, span: Span) -> str:
    line, column = line_and_column(source, span.start)
    return f"line {line}, column {column}"


def line_and_column(source: str, index: int) -> tuple[int, int]:
    line_start = source.rfind("\n", 0, index) + 1
    return source.count("\n", 0, index) + 1, index - line_start + 1


def _excerpt(source: str, span: Span, line: int, column: int) -> str:
    source_line = source.split("\n")[line - 1]
    marker_width = max(1, min(span.end - span.start, len(source_line) - column + 1))
    padding = "".join(c if c == "\t" else " " for c in source_line[: column - 1])
    marker = "^" * marker_width
    return f"line {line}, column {column}\n{source_line.rstrip()}\n{padding}{marker}"
