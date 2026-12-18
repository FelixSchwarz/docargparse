"""
Translate the syntax tree to rules which argparse and a few additional checks can enforce.

Every node must end up in a rule. If there is no rule which enforces the condition of a node, the
pattern is rejected. Otherwise a program would silently accept arguments which its usage forbids.
"""

from collections.abc import Collection, Iterable
from dataclasses import dataclass, field
from enum import Enum
from typing import NoReturn, Optional

from docargparse._errors import UnsupportedPattern, describe_position
from docargparse.ast import (
    Argument,
    Choice,
    Command,
    Group,
    Node,
    OneOrMore,
    OptionalGroup,
    OptionRef,
    OptionsShortcut,
    Sequence,
    Span,
    Spec,
)


__all__ = [
    "Branch",
    "ExclusiveGroup",
    "Field",
    "FieldKind",
    "Note",
    "Option",
    "ParserPlan",
    "Positional",
    "compile_plan",
]


class FieldKind(Enum):
    COMMAND = "command"
    POSITIONAL = "positional"
    POSITIONAL_LIST = "positional list"
    FLAG = "flag"
    VALUE = "value"


@dataclass(frozen=True)
class Field:
    key: str
    kind: FieldKind
    default: Optional[str]
    span: Span


@dataclass(frozen=True)
class Option:
    key: str
    spellings: tuple[str, ...]
    takes_value: bool
    metavar: Optional[str] = None
    description: str = ""


@dataclass(frozen=True)
class Positional:
    key: str
    nargs: Optional[str]


@dataclass(frozen=True)
class ExclusiveGroup:
    keys: tuple[str, ...]
    required: bool


@dataclass(frozen=True)
class Branch:
    """
    Rules for one command (or for the whole program if `command` is `None`).
    """

    command: Optional[str]
    positionals: tuple[Positional, ...]
    allowed: frozenset[str]
    required: tuple[str, ...]
    groups: tuple[ExclusiveGroup, ...]


@dataclass(frozen=True)
class Note:
    """
    A hint for the author of the docstring, not for the users of the program.
    """

    message: str
    span: Span


@dataclass(frozen=True)
class ParserPlan:
    """
    `options` also contains declared options which no usage pattern allows.
    """

    prog: str
    help_text: str
    usage_text: str
    fields: tuple[Field, ...]
    options: tuple[Option, ...]
    branches: tuple[Branch, ...]
    notes: tuple[Note, ...]

    @property
    def commands(self) -> tuple[str, ...]:
        return tuple(branch.command for branch in self.branches if branch.command is not None)


def compile_plan(spec: Spec, exit_options: Iterable[Option] = ()) -> ParserPlan:
    notes: list[Note] = []
    # "tool --help" ends before the usage patterns matter.
    exit_signatures = {(option.key, option.takes_value) for option in exit_options}
    exit_keys = {o.key for o in spec.options if (o.key, o.takes_value) in exit_signatures}
    patterns = [p for p in spec.usage if not _is_exit_pattern(p, exit_keys)] or spec.usage[:1]
    branches = tuple(_BranchReader(spec, notes).read(pattern) for pattern in patterns)
    _check_commands(spec, patterns, branches)
    options = tuple(
        Option(option.key, option.spellings, option.takes_value, option.metavar, option.description)
        for option in spec.options
    )
    return ParserPlan(
        prog=spec.prog,
        help_text=_strip_blank_lines(spec.source) + "\n",
        usage_text=spec.source[spec.usage_span.start : spec.usage_span.end] + "\n",
        fields=_collect_fields(spec, branches),
        options=options,
        branches=branches,
        notes=tuple(notes),
    )


def _strip_blank_lines(text: str) -> str:
    lines = text.rstrip().split("\n")
    while len(lines) > 1 and not lines[0].strip():
        lines.pop(0)
    return "\n".join(lines)


def _is_exit_pattern(pattern: Sequence, exit_keys: Collection[str]) -> bool:
    item = _unwrap(pattern)
    alternatives = item.alternatives if isinstance(item, Choice) else (item,)
    items = [_unwrap(alternative) for alternative in alternatives]
    return all(isinstance(item, OptionRef) and item.key in exit_keys for item in items)


def _check_commands(spec: Spec, patterns: Iterable[Sequence], branches: tuple[Branch, ...]) -> None:
    if len(branches) == 1:
        return
    seen: dict[str, Span] = {}
    for branch, pattern in zip(branches, patterns):
        if branch.command is None:
            reason = "Multiple usage patterns are only supported if each one starts with a command."
            raise UnsupportedPattern(reason, spec.source, pattern.span)
        if branch.command in seen:
            position = describe_position(spec.source, seen[branch.command])
            reason = f'There is already a pattern for "{branch.command}" at {position}.'
            raise UnsupportedPattern(reason, spec.source, pattern.span)
        seen[branch.command] = pattern.span


def _collect_fields(spec: Spec, branches: tuple[Branch, ...]) -> tuple[Field, ...]:
    repeated = {
        positional.key
        for branch in branches
        for positional in branch.positionals
        if positional.nargs in ("+", "*")
    }
    options = {option.key: option for option in spec.options}
    fields: dict[str, Field] = {}
    for node in spec.walk():
        if isinstance(node, Command):
            fields.setdefault(node.name, Field(node.name, FieldKind.COMMAND, None, node.span))
        elif isinstance(node, Argument):
            # docopt also returns a list for all other commands if one of them repeats an argument.
            is_list = node.name in repeated
            kind = FieldKind.POSITIONAL_LIST if is_list else FieldKind.POSITIONAL
            fields.setdefault(node.name, Field(node.name, kind, None, node.span))
        elif isinstance(node, (OptionRef, OptionsShortcut)):
            is_shortcut = isinstance(node, OptionsShortcut)
            for option in spec.shortcut_options if is_shortcut else (options[node.key],):
                kind = FieldKind.VALUE if option.takes_value else FieldKind.FLAG
                span = option.span if is_shortcut else node.span
                fields.setdefault(option.key, Field(option.key, kind, option.default, span))
    return tuple(fields.values())


@dataclass
class _BranchReader:
    _spec: Spec
    _notes: list[Note]
    _command: Optional[str] = None
    _positionals: list[tuple[Argument, Optional[str]]] = field(default_factory=list)
    _has_shortcut: bool = False
    _used_options: set[str] = field(default_factory=set)
    _required: list[str] = field(default_factory=list)
    _groups: list[ExclusiveGroup] = field(default_factory=list)

    def read(self, pattern: Sequence) -> Branch:
        self._read(pattern, optional=False)
        return Branch(
            command=self._command,
            positionals=self._read_positionals(),
            allowed=frozenset(self._used_options),
            required=tuple(self._required),
            groups=tuple(self._groups),
        )

    def _read(self, node: Node, *, optional: bool) -> None:
        if isinstance(node, Sequence):
            for item in node.items:
                self._read(item, optional=optional)
        elif isinstance(node, OptionalGroup):
            self._read(node.body, optional=True)
        elif isinstance(node, Group):
            if optional and isinstance(node.body, Sequence) and len(node.body.items) > 1:
                self._fail("Arguments which must be used together are not supported.", node)
            self._read(node.body, optional=optional)
        elif isinstance(node, Choice):
            self._read_choice(node, optional=optional)
        elif isinstance(node, OneOrMore):
            self._read_repetition(node, optional=optional)
        elif isinstance(node, Argument):
            self._add_positional(node, "?" if optional else None)
        elif isinstance(node, Command):
            self._set_command(node, optional=optional)
        elif isinstance(node, OptionRef):
            self._use_option(node)
            if not optional:
                self._required.append(node.key)
        elif isinstance(node, OptionsShortcut):
            if self._has_shortcut:
                self._fail("[options] is used more than once.", node)
            self._has_shortcut = True
            self._used_options.update(option.key for option in self._spec.shortcut_options)

    def _read_choice(self, node: Choice, *, optional: bool) -> None:
        references: dict[str, OptionRef] = {}
        for alternative in node.alternatives:
            item = _unwrap(alternative)
            if isinstance(item, Command):
                self._fail("Use a separate usage line for each command.", node)
            if not isinstance(item, OptionRef):
                self._fail("Only single options can be mutually exclusive.", node)
            references.setdefault(item.key, item)
        for reference in references.values():
            self._use_option(reference)
        keys = tuple(references)
        if len(keys) > 1:
            self._groups.append(ExclusiveGroup(keys, required=not optional))
        elif not optional:
            # "(-a | --all)" with two spellings of the same option
            self._required.extend(keys)

    def _read_repetition(self, node: OneOrMore, *, optional: bool) -> None:
        item = _unwrap(node.body)
        while isinstance(item, OptionalGroup):
            optional = True
            item = _unwrap(item.body)
        if not isinstance(item, Argument):
            self._fail("Only a single positional argument can be repeated.", node)
        self._add_positional(item, "*" if optional else "+")

    def _add_positional(self, node: Argument, nargs: Optional[str]) -> None:
        if any(node.name == argument.name for argument, _ in self._positionals):
            reason = f'{node.name} is used more than once, use "{node.name}..." for a list.'
            self._fail(reason, node)
        self._positionals.append((node, nargs))

    def _read_positionals(self) -> tuple[Positional, ...]:
        is_required = [nargs in (None, "+") for _, nargs in self._positionals]
        positionals = []
        for index, (argument, nargs) in enumerate(self._positionals):
            is_last = index == len(self._positionals) - 1
            if nargs in ("+", "*") and not is_last:
                self._fail("Only the last positional argument can be repeated.", argument)
            if nargs == "?" and any(is_required[index + 1 :]):
                # docopt assigns words from left to right without backtracking. argparse would skip
                # the optional argument instead.
                nargs = None
                message = (
                    f"{argument.name} can never be omitted because a required argument follows."
                )
                self._notes.append(Note(message, argument.span))
            positionals.append(Positional(argument.name, nargs))
        return tuple(positionals)

    def _set_command(self, node: Command, *, optional: bool) -> None:
        if node.name.startswith("-"):
            self._fail(f'"{node.name}" is not supported in usage patterns.', node)
        if optional:
            self._fail("Optional commands are not supported.", node)
        if self._command is not None:
            self._fail("Nested commands are not supported.", node)
        if self._positionals:
            self._fail("A command must be the first positional argument.", node)
        self._command = node.name

    def _use_option(self, node: OptionRef) -> None:
        if node.key in self._used_options:
            self._fail(f"{node.key} is used more than once.", node)
        self._used_options.add(node.key)

    def _fail(self, reason: str, node: Node) -> NoReturn:
        raise UnsupportedPattern(reason, self._spec.source, node.span)


def _unwrap(node: Node) -> Node:
    while True:
        if isinstance(node, Group):
            node = node.body
        elif isinstance(node, Sequence) and len(node.items) == 1:
            node = node.items[0]
        else:
            return node
