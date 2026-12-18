from collections.abc import Iterable
from typing import Any, Optional, Union

from docargparse._argv import Dialect
from docargparse._grammar import parse_spec
from docargparse._parser import UsageParser, exit_options
from docargparse._plan import compile_plan
from docargparse._result import attribute_names
from docargparse.ast import Spec


__all__ = ["build_parser", "parse_argv"]

_ARGPARSE_DIALECT = Dialect(keep_separator=False, error_status=2)
_DOCOPT_DIALECT = Dialect(keep_separator=True, error_status=1)


def build_parser(
    doc: Union[str, Spec],
    *,
    options_first: bool = False,
    allow_abbrev: bool = False,
    help: bool = True,
    version: Optional[object] = None,
    completion: bool = True,
) -> UsageParser:
    """
    Build an `ArgumentParser` from a docstring (or the result of `parse_spec()`).

    - `options_first`: Everything after the first positional argument is positional as well.
    - `allow_abbrev`: Accept unique abbreviations of long options.
    - `help`: Print the docstring for "-h" and "--help" even if it does not declare these options.
    - `version`: If set, "--version" prints this value.
    - `completion`: "--print-completion bash" prints a completion script.

    Raises a `SpecError` if the docstring is invalid or uses an unsupported pattern.
    """
    spec = doc if isinstance(doc, Spec) else parse_spec(doc)
    plan = compile_plan(spec, exit_options(help=help, version=version, completion=completion))
    return UsageParser(
        plan,
        _ARGPARSE_DIALECT,
        attribute_names=attribute_names(plan, spec.source),
        options_first=options_first,
        allow_abbrev=allow_abbrev,
        help=help,
        version=version,
        completion=completion,
    )


def parse_argv(
    doc: Union[str, Spec],
    argv: Optional[Iterable[str]] = None,
    help: bool = True,
    version: Optional[object] = None,
    options_first: bool = False,
    completion: bool = True,
    allow_abbrev: bool = False,
) -> dict[str, Any]:
    """
    Parse `argv` (default: `sys.argv[1:]`) and return a dict with the names from the docstring.

    This follows the conventions of docopt 0.6.2 so that existing programs can keep their code.
    """
    spec = doc if isinstance(doc, Spec) else parse_spec(doc)
    # docopt ignores an empty version.
    version = version or None
    parser = UsageParser(
        compile_plan(spec, exit_options(help=help, version=version, completion=completion)),
        _DOCOPT_DIALECT,
        attribute_names={},
        options_first=options_first,
        allow_abbrev=allow_abbrev,
        help=help,
        version=version,
        completion=completion,
    )
    _, values = parser.parse_values(argv)
    return values
