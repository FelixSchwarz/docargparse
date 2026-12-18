"""
Immutable syntax tree of a docopt-style docstring.

The tree also represents patterns which argparse can not express.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Optional, Union


__all__ = [
    "Argument",
    "Choice",
    "Command",
    "Group",
    "Node",
    "OneOrMore",
    "OptionRef",
    "OptionSpec",
    "OptionalGroup",
    "OptionsShortcut",
    "Sequence",
    "Span",
    "Spec",
]


@dataclass(frozen=True)
class Span:
    """
    Position in the original docstring: `spec.source[span.start:span.end]`
    """

    start: int
    end: int


@dataclass(frozen=True)
class Sequence:
    """
    An empty sequence is a program without any arguments.
    """

    items: tuple["Node", ...]
    span: Span


@dataclass(frozen=True)
class Choice:
    """
    Mutually exclusive alternatives: `A | B`
    """

    alternatives: tuple[Sequence, ...]
    span: Span


@dataclass(frozen=True)
class Group:
    """
    Explicit parentheses: `(A B)`
    """

    body: Union[Sequence, Choice]
    span: Span


@dataclass(frozen=True)
class OptionalGroup:
    """
    Square brackets. All items of `[A B]` are optional on their own, `[(A B)]` is all or nothing.
    """

    body: Union[Sequence, Choice]
    span: Span


@dataclass(frozen=True)
class OneOrMore:
    """
    Repetition: `A...`
    """

    body: "Node"
    span: Span


@dataclass(frozen=True)
class Command:
    name: str
    span: Span


@dataclass(frozen=True)
class Argument:
    """
    `name` is written as in the docstring (`<file>` or `FILE`).
    """

    name: str
    span: Span


@dataclass(frozen=True)
class OptionRef:
    """
    `key` identifies the `OptionSpec`.
    """

    spelling: str
    key: str
    span: Span


@dataclass(frozen=True)
class OptionsShortcut:
    """
    The placeholder `[options]` which represents `Spec.shortcut_options`.
    """

    span: Span


Node = Union[
    Sequence,
    Choice,
    Group,
    OptionalGroup,
    OneOrMore,
    Command,
    Argument,
    OptionRef,
    OptionsShortcut,
]


@dataclass(frozen=True)
class OptionSpec:
    key: str
    spellings: tuple[str, ...]
    takes_value: bool
    metavar: Optional[str]
    default: Optional[str]
    description: str
    span: Span


@dataclass(frozen=True)
class Spec:
    """
    `usage` contains one item per usage alternative, `usage_span` includes the title. Declared
    options come first in `options`.
    """

    source: str
    prog: str
    usage: tuple[Sequence, ...]
    usage_span: Span
    options: tuple[OptionSpec, ...]
    shortcut_options: tuple[OptionSpec, ...]

    def walk(self) -> Iterator[Node]:
        """
        Visit all usage nodes depth-first: parents before their children, from left to right.
        """
        pending: list[Node] = list(reversed(self.usage))
        while pending:
            node = pending.pop()
            yield node
            pending.extend(reversed(_children(node)))


def _children(node: Node) -> tuple[Node, ...]:
    if isinstance(node, Sequence):
        return node.items
    if isinstance(node, Choice):
        return node.alternatives
    if isinstance(node, (Group, OptionalGroup, OneOrMore)):
        return (node.body,)
    return ()
