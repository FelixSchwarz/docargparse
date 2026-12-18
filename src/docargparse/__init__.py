"""
Build argparse parsers from docopt-style docstrings.
"""

from docargparse._api import build_parser, parse_argv
from docargparse._check import DocstringFinding, check_docstring
from docargparse._errors import SpecError, UnsupportedPattern, UsageError
from docargparse._grammar import parse_spec


__all__ = [
    "DocstringFinding",
    "SpecError",
    "UnsupportedPattern",
    "UsageError",
    "build_parser",
    "check_docstring",
    "parse_argv",
    "parse_spec",
]
