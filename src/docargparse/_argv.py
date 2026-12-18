"""
Split the command line arguments into options and positional words.

argparse alone can not do this: It has no equivalent for `options_first`, it accepts duplicate
options and a value like "-1" or "--help" is easily mistaken for an option.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Optional

from docargparse._plan import Option


__all__ = ["ArgvError", "Arguments", "Dialect", "OptionTable", "protect", "read_argv", "unprotect"]


class ArgvError(Exception):
    pass


@dataclass(frozen=True)
class Dialect:
    keep_separator: bool
    error_status: int


@dataclass(frozen=True)
class Arguments:
    options: tuple[tuple[Option, Optional[str]], ...]
    words: tuple[str, ...]
    unknown_option: Optional[str]


class OptionTable:
    def __init__(self, options: Iterable[Option], implicit_options: Iterable[str]) -> None:
        self._declared = {name: option for option in options for name in option.spellings}
        self._implicit = {
            name: Option(name, (name,), takes_value=False)
            for name in implicit_options
            if name not in self._declared
        }

    def find(self, name: str, *, allow_abbrev: bool) -> Optional[Option]:
        exact = self._declared.get(name)
        if exact is not None:
            return exact
        if not allow_abbrev or not name.startswith("--"):
            return self._implicit.get(name)
        # Implicit options are not mentioned in the docstring so they must not cause ambiguities.
        matches = {
            option.key: option
            for spelling, option in self._declared.items()
            if spelling.startswith(name)
        }
        if len(matches) > 1:
            raise ArgvError(f"{name} is ambiguous, it could be {' or '.join(matches)}")
        return next(iter(matches.values()), self._implicit.get(name))


def read_argv(
    argv: Sequence[str],
    table: OptionTable,
    dialect: Dialect,
    *,
    options_first: bool,
    allow_abbrev: bool,
) -> Arguments:
    options: list[tuple[Option, Optional[str]]] = []
    words: list[str] = []
    unknown_option: Optional[str] = None
    index = 0
    while index < len(argv):
        word = argv[index]
        if word == "--":
            words.extend(argv[index if dialect.keep_separator else index + 1 :])
            break
        if word == "-" or not word.startswith("-"):
            if options_first:
                words.extend(argv[index:])
                break
            words.append(word)
            index += 1
            continue

        next_word = argv[index + 1] if index + 1 < len(argv) else None
        if word.startswith("--"):
            found, unknown, uses_next_word = _read_long(word, next_word, table, allow_abbrev)
        else:
            found, unknown, uses_next_word = _read_shorts(word, next_word, table)
        options.extend(found)
        # An unknown option is not an error yet as a later "--help" is more important.
        unknown_option = unknown_option or unknown
        index += 2 if uses_next_word else 1
    return Arguments(tuple(options), tuple(words), unknown_option)


_Found = tuple[list[tuple[Option, Optional[str]]], Optional[str], bool]


def _read_long(
    word: str, next_word: Optional[str], table: OptionTable, allow_abbrev: bool
) -> _Found:
    name, separator, value = word.partition("=")
    option = table.find(name, allow_abbrev=allow_abbrev)
    if option is None:
        return [], name, False
    if separator:
        if not option.takes_value:
            raise ArgvError(f"{option.key} does not take a value")
        return [(option, value)], None, False
    if not option.takes_value:
        return [(option, None)], None, False
    if next_word is None:
        raise ArgvError(f"{option.key} requires a value")
    return [(option, next_word)], None, True


def _read_shorts(word: str, next_word: Optional[str], table: OptionTable) -> _Found:
    found: list[tuple[Option, Optional[str]]] = []
    unknown: Optional[str] = None
    for position in range(1, len(word)):
        name = f"-{word[position]}"
        option = table.find(name, allow_abbrev=False)
        if option is None:
            unknown = unknown or name
        elif not option.takes_value:
            found.append((option, None))
        elif position + 1 < len(word):
            found.append((option, word[position + 1 :]))
            break
        elif next_word is not None:
            return [*found, (option, next_word)], unknown, True
        else:
            raise ArgvError(f"{name} requires a value")
    return found, unknown, False


def protect(word: str) -> str:
    """
    Encode a value so that argparse never treats it as an option or separator.

    A leading "--" is not sufficient: argparse in Python 3.9 also removes "--" from the values.
    """
    return f"={word}" if word.startswith(("-", "=")) else word


def unprotect(word: str) -> str:
    return word[1:] if word.startswith("=") else word
