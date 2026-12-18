"""
Build argparse parsers from docopt-style docstrings.
"""

from docargparse._errors import SpecError, UnsupportedPattern
from docargparse._grammar import parse_spec


__all__ = ["SpecError", "UnsupportedPattern", "parse_spec"]
