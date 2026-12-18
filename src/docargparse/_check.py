import re
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from typing import Optional, Union

from docargparse._errors import line_and_column
from docargparse._grammar import parse_spec
from docargparse._parser import exit_options
from docargparse._plan import Note, Option, ParserPlan, compile_plan
from docargparse._result import attribute_names
from docargparse.ast import (
    Argument,
    Choice,
    OptionalGroup,
    OptionRef,
    OptionSpec,
    OptionsShortcut,
    Sequence,
    Span,
    Spec,
)


__all__ = ["DocstringFinding", "check_docstring"]


@dataclass(frozen=True)
class DocstringFinding:
    message: str
    line: int
    column: int


def check_docstring(
    doc: Union[str, Spec],
    *,
    prog: Optional[str] = None,
    help: bool = True,
    version: Optional[object] = None,
    completion: bool = True,
) -> tuple[DocstringFinding, ...]:
    """
    Return everything in a valid docstring which probably has a different meaning than intended.

    - `prog`: The name which is used to start the program.
    - `help`, `version`, `completion`: The same values as for `build_parser()`.

    Raises the same errors as `build_parser()`.
    """
    spec = doc if isinstance(doc, Spec) else parse_spec(doc)
    exits = exit_options(help=help, version=version, completion=completion)
    plan = compile_plan(spec, exits)
    attribute_names(plan, spec.source)
    notes = [
        *plan.notes,
        *_check_prog(spec, prog),
        *_check_usage(spec, exits),
        *_check_declarations(spec, plan, exits),
    ]
    notes.sort(key=lambda note: note.span.start)
    return tuple(
        DocstringFinding(note.message, *line_and_column(spec.source, note.span.start))
        for note in notes
    )


def _check_prog(spec: Spec, prog: Optional[str]) -> Iterator[Note]:
    if prog is not None and prog != spec.prog:
        start = spec.source.index(spec.prog, spec.usage_span.start + len("usage:"))
        message = f'The program is called "{prog}" but the usage contains "{spec.prog}".'
        yield Note(message, Span(start, start + len(spec.prog)))


def _check_usage(spec: Spec, exits: Iterable[Option]) -> Iterator[Note]:
    exit_signatures = {(option.key, option.takes_value) for option in exits}
    exit_keys = {o.key for o in spec.options if (o.key, o.takes_value) in exit_signatures}
    options = {option.key: option for option in spec.options}
    for node in spec.walk():
        if isinstance(node, OptionsShortcut) and not spec.shortcut_options:
            yield Note("There are no options for [options].", node.span)
        elif isinstance(node, Choice):
            yield from _check_aliases(node, options, exit_keys)
        elif isinstance(node, OptionalGroup) and isinstance(node.body, Sequence):
            yield from _check_separate_value(node.body, options)


def _check_separate_value(body: Sequence, options: Mapping[str, OptionSpec]) -> Iterator[Note]:
    for option, value in zip(body.items, body.items[1:]):
        if not isinstance(option, OptionRef) or not isinstance(value, Argument):
            continue
        if options[option.key].takes_value:
            continue
        message = f"{option.spelling} is a flag and {value.name} is an independent argument. Declare {option.spelling} with a value if they belong together."  # noqa: E501 (line too long)
        yield Note(message, Span(option.span.start, value.span.end))


def _check_aliases(
    node: Choice, options: Mapping[str, OptionSpec], exit_keys: set[str]
) -> Iterator[Note]:
    references = [
        item
        for alternative in node.alternatives
        for item in alternative.items
        if isinstance(item, OptionRef) and item.key not in exit_keys
    ]
    for short in references:
        for long in references:
            if short.key.startswith("--") or not long.key.startswith(f"--{short.key[1]}"):
                continue
            if options[short.key].description and options[long.key].description:
                continue
            message = f'{short.key} and {long.key} are different options. Declare them as "{short.key}, {long.key}" if they have the same meaning.'  # noqa: E501 (line too long)
            yield Note(message, short.span)


def _check_declarations(spec: Spec, plan: ParserPlan, exits: Iterable[Option]) -> Iterator[Note]:
    exit_signatures = {(option.key, option.takes_value) for option in exits}
    allowed = {key for branch in plan.branches for key in branch.allowed}
    for option in spec.options:
        if option.key not in allowed and (option.key, option.takes_value) not in exit_signatures:
            message = f"{option.key} is declared but can not be used with any usage pattern."
            yield Note(message, option.span)
        if not option.takes_value and re.search(r"\[default: ", option.description, re.IGNORECASE):
            message = f"{option.key} is a flag, so its default value is ignored."
            yield Note(message, option.span)
        if (
            re.match(r",?(?![ \t]*  )[ \t]+[^ \t\r\n]", spec.source[option.span.end :])
            and option.description
        ):
            message = f"Separate {option.key} and its description with at least two spaces."
            yield Note(message, option.span)
