import random
from typing import Optional

import pytest

from docargparse._argv import (
    ArgvError,
    Dialect,
    OptionTable,
    protect,
    read_argv,
    unprotect,
)
from docargparse._plan import Option


_OPTIONS = (
    Option("--verbose", ("-v", "--verbose"), takes_value=False),
    Option("--version-file", ("--version-file",), takes_value=True, metavar="FILE"),
    Option("--quiet", ("-q", "--quiet"), takes_value=False),
    Option("--out", ("-o", "--out"), takes_value=True, metavar="FILE"),
)
_ARGPARSE = Dialect(keep_separator=False, error_status=2)
_DOCOPT = Dialect(keep_separator=True, error_status=1)


def read(
    argv: str,
    dialect: Dialect = _ARGPARSE,
    options_first: bool = False,
    allow_abbrev: bool = False,
) -> tuple[list[tuple[str, Optional[str]]], list[str], Optional[str]]:
    table = OptionTable(
        _OPTIONS,
        implicit_options=[Option(name, (name,), takes_value=False) for name in ("-h", "--help")],
    )
    arguments = read_argv(
        argv.split(), table, dialect, options_first=options_first, allow_abbrev=allow_abbrev
    )
    options = [(option.key, value) for option, value in arguments.options]
    return options, list(arguments.words), arguments.unknown_option


@pytest.mark.parametrize(
    "argv, options, words",
    [
        ("a -v b", [("--verbose", None)], ["a", "b"]),
        ("-vqo1 -", [("--verbose", None), ("--quiet", None), ("--out", "1")], ["-"]),
        ("--out=1 --out 2", [("--out", "1"), ("--out", "2")], []),
        ("--out= -o=1", [("--out", ""), ("--out", "=1")], []),
        ("--out --quiet -o -v", [("--out", "--quiet"), ("--out", "-v")], []),
        ("--out -- a", [("--out", "--")], ["a"]),
        ("a -- -v -- b", [], ["a", "-v", "--", "b"]),
        ("--help", [("--help", None)], []),
    ],
)
def test_read_argv(argv: str, options: list, words: list[str]) -> None:
    assert read(argv) == (options, words, None)


def test_options_first() -> None:
    assert read("-v a -q -- b", options_first=True) == (
        [("--verbose", None)],
        ["a", "-q", "--", "b"],
        None,
    )


def test_docopt_keeps_separator() -> None:
    assert read("a -- -v", _DOCOPT) == ([], ["a", "--", "-v"], None)


def test_abbreviations() -> None:
    assert read("--qu --verb", allow_abbrev=True)[0] == [("--quiet", None), ("--verbose", None)]
    assert read("--qu") == ([], [], "--qu")
    with pytest.raises(ArgvError, match="--ver is ambiguous"):
        read("--ver", allow_abbrev=True)


def test_implicit_options_can_not_be_abbreviated() -> None:
    assert read("--he", allow_abbrev=True) == ([], [], "--he")


def test_abbreviation_is_more_important_than_implicit_option() -> None:
    options = [Option("--helper", ("--helper",), takes_value=True)]
    table = OptionTable(options, [Option("--help", ("--help",), takes_value=False)])
    for allow_abbrev, expected in ((True, "--helper"), (False, "--help")):
        option = table.find("--help", allow_abbrev=allow_abbrev)
        assert option is not None and option.key == expected


@pytest.mark.parametrize(
    "argv, unknown",
    [("--foo=secret", "--foo"), ("-xsecret", "-x"), ("-x --foo", "-x")],
)
def test_unknown_option_does_not_contain_value(argv: str, unknown: str) -> None:
    assert read(f"{argv} --help") == ([("--help", None)], [], unknown)


@pytest.mark.parametrize(
    "argv, message",
    [
        ("--out", "--out requires a value"),
        ("-vo", "-o requires a value"),
        ("--quiet=secret", "--quiet does not take a value"),
    ],
)
def test_invalid_values(argv: str, message: str) -> None:
    with pytest.raises(ArgvError) as exc_info:
        read(argv)
    assert str(exc_info.value) == message


def test_protected_words_never_look_like_options() -> None:
    rng = random.Random(0)
    words = ["".join(rng.choices("-= ax", k=rng.randint(0, 5))) for _ in range(500)]
    for word in words:
        assert not protect(word).startswith("-")
        assert unprotect(protect(word)) == word
