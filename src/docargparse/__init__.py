"""
Build argparse parsers from docopt-style docstrings.
"""

from docargparse._api import build_parser, parse_argv
from docargparse._errors import SpecError, UnsupportedPattern, UsageError
from docargparse._grammar import parse_spec


__all__ = [
    "SpecError",
    "UnsupportedPattern",
    "UsageError",
    "build_parser",
    "parse_argv",
    "parse_spec",
]
