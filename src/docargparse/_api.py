from typing import Optional, Union

from docargparse._argv import Dialect
from docargparse._grammar import parse_spec
from docargparse._parser import UsageParser
from docargparse._plan import compile_plan
from docargparse._result import attribute_names
from docargparse.ast import Spec


__all__ = ["build_parser"]

_ARGPARSE_DIALECT = Dialect(keep_separator=False, error_status=2)


def build_parser(
    doc: Union[str, Spec],
    *,
    options_first: bool = False,
    allow_abbrev: bool = False,
    help: bool = True,
    version: Optional[object] = None,
) -> UsageParser:
    """
    Build an `ArgumentParser` from a docstring (or the result of `parse_spec()`).

    - `options_first`: Everything after the first positional argument is positional as well.
    - `allow_abbrev`: Accept unique abbreviations of long options.
    - `help`: Print the docstring for "-h" and "--help" even if it does not declare these options.
    - `version`: If set, "--version" prints this value.

    Raises a `SpecError` if the docstring is invalid or uses an unsupported pattern.
    """
    spec = doc if isinstance(doc, Spec) else parse_spec(doc)
    plan = compile_plan(spec)
    return UsageParser(
        plan,
        _ARGPARSE_DIALECT,
        attribute_names=attribute_names(plan, spec.source),
        options_first=options_first,
        allow_abbrev=allow_abbrev,
        help=help,
        version=version,
    )
