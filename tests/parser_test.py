import argparse
import pickle
from typing import Optional

import pytest

from docargparse import SpecError, UnsupportedPattern, UsageError, build_parser, parse_spec


_ARCHIVE = """
    Copy files into an archive (100% safe).

    Usage:
        archive [options] (--create | --append) --target=DIR <file>...

    Options:
        -v, --verbose  List 100% of the files.
        --format=FMT   Archive format [default: zip].
    """

_SCHEMA = """
schema

Usage:
    schema [--quiet | --json] status <CFG>
    schema [--quiet] upgrade <CFG> [<REVISION>]
    schema [--quiet] downgrade <CFG> <REVISION>
    schema --author=NAME create <MESSAGE>
    schema squash

Options:
    --quiet     Print less.
"""


def schema(*argv: str) -> dict:
    return vars(build_parser(_SCHEMA, options_first=True).parse_args(argv))


def failure(
    capsys: pytest.CaptureFixture[str], parser: argparse.ArgumentParser, argv: list[str]
) -> str:
    with pytest.raises(SystemExit) as exc_info:
        parser.parse_args(argv)
    captured = capsys.readouterr()
    assert (exc_info.value.code, captured.out) == (2, "")
    assert captured.err.startswith(parser.format_usage())
    return captured.err[len(parser.format_usage()) :].rstrip("\n")


def test_namespace() -> None:
    parser = build_parser(_ARCHIVE)
    assert isinstance(parser, argparse.ArgumentParser)
    args = parser.parse_args(["a", "-v", "--target", "x", "b", "--create"])
    assert vars(args) == {
        "verbose": True,
        "format": "zip",
        "create": True,
        "append": False,
        "target": "x",
        "file": ["a", "b"],
    }


def test_uses_sys_argv_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.argv", ["ignored", "a"])
    parser = build_parser("Usage: tool [<x>]")
    assert parser.parse_args().x == "a"
    assert parser.parse_args([]).x is None


def test_accepts_syntax_tree() -> None:
    assert build_parser(parse_spec("Usage: tool <x>")).parse_args(["1"]).x == "1"


@pytest.mark.parametrize("word", ["--", "-1", "--help", "-v", "=", "=-1", "", "a b", "-v x"])
def test_values_are_passed_unchanged(word: str) -> None:
    parser = build_parser("Usage: tool [-v] [-s V] [--long=V] <x> [<y>...]\n\n-s V")
    args = parser.parse_args(["-s", word, f"--long={word}", "--", word, word, word])
    assert (args.s, args.long, args.x, args.y) == (word, word, word, [word, word])


@pytest.mark.parametrize(
    "argv, message",
    [
        ("--create --target=x", "the following arguments are required: <file>"),
        ("--create a", "the following arguments are required: --target"),
        ("--target=x a", "one of the arguments --create --append is required"),
        ("--create -v -v --target=x a", "--verbose must not be used more than once"),
        ("--create -v --verbose --target=x a", "--verbose must not be used more than once"),
        ("--format=a --format=b", "--format must not be used more than once"),
        ("--verb", "unknown option --verb"),
        ("--verbose=1", "--verbose does not take a value"),
        ("--target", "--target requires a value"),
    ],
)
def test_invalid_arguments(capsys: pytest.CaptureFixture[str], argv: str, message: str) -> None:
    assert failure(capsys, build_parser(_ARCHIVE), argv.split()) == f"archive: error: {message}"


def test_mutually_exclusive_options(capsys: pytest.CaptureFixture[str]) -> None:
    message = failure(capsys, build_parser(_ARCHIVE), ["--create", "--append", "--target=x", "a"])
    assert "--create" in message
    assert "--append" in message


def test_commands() -> None:
    assert schema("--json", "status", "cfg") == {
        "command": "status",
        "quiet": False,
        "json": True,
        "author": None,
        "cfg": "cfg",
        "revision": None,
        "message": None,
    }
    assert schema("squash")["command"] == "squash"


def test_options_first_treats_later_words_as_data() -> None:
    assert schema("status", "--json") == {**schema("status", "x"), "cfg": "--json"}
    assert schema("downgrade", "cfg", "-1")["revision"] == "-1"
    assert schema("--author=x", "create", "--help")["message"] == "--help"
    assert schema("upgrade", "cfg", "--")["revision"] == "--"


def test_options_are_accepted_after_the_command_by_default() -> None:
    args = build_parser(_SCHEMA).parse_args(["status", "cfg", "--json"])
    assert (args.cfg, args.json) == ("cfg", True)


@pytest.mark.parametrize(
    "argv, message",
    [
        ("--json upgrade cfg", "--json is only allowed with status"),
        ("--quiet squash", "--quiet is only allowed with status, upgrade, downgrade"),
        ("--quiet --json status cfg", "--json is not allowed together with --quiet"),
        ("create m", "--author is required for create"),
        ("downgrade cfg", "the following arguments are required: <REVISION>"),
        ("status cfg --json", "1 unexpected argument"),
        ("", "the following arguments are required: command"),
        (
            "foo",
            "unknown command (choose from status, upgrade, downgrade, create, squash)",
        ),
    ],
)
def test_rules_of_a_command(capsys: pytest.CaptureFixture[str], argv: str, message: str) -> None:
    parser = build_parser(_SCHEMA, options_first=True)
    assert failure(capsys, parser, argv.split()) == f"schema: error: {message}"


def test_required_choice_depends_on_the_command(capsys: pytest.CaptureFixture[str]) -> None:
    parser = build_parser("Usage: tool (-a | -b) x\n       tool y")
    assert parser.parse_args(["x", "-a"]).a is True
    assert parser.parse_args(["y"]).a is False
    assert failure(capsys, parser, ["x"]) == "tool: error: one of -a, -b is required"


def test_declared_option_which_is_not_part_of_the_usage(
    capsys: pytest.CaptureFixture[str],
) -> None:
    parser = build_parser("Usage: tool <x>\n\n--force  Text")
    assert vars(parser.parse_args(["a"])) == {"x": "a"}
    assert failure(capsys, parser, ["a", "--force"]) == "tool: error: --force is not allowed"


def test_errors_do_not_contain_values(capsys: pytest.CaptureFixture[str]) -> None:
    parser = build_parser("Usage: set-password [--config=FILE] USER PASSWORD")
    for argv in (
        ["user", "secret", "secret"],
        ["user", "secret", "--bogus=secret"],
        ["user", "secret", "-xsecret"],
        ["user", "secret", "--config=secret", "--config=secret"],
    ):
        assert "secret" not in failure(capsys, parser, argv)


def test_parser_can_be_used_multiple_times(capsys: pytest.CaptureFixture[str]) -> None:
    parser = build_parser("Usage: tool [--x=N] [<y>...]")
    first = parser.parse_args([])
    first.y.append("changed")
    assert vars(parser.parse_args(["--x=1", "a"])) == {"x": "1", "y": ["a"]}
    failure(capsys, parser, ["--bogus"])
    assert vars(parser.parse_args([])) == {"x": None, "y": []}


def test_existing_namespace_is_only_updated_on_success() -> None:
    parser = build_parser("Usage: tool --x=N [<y>]")
    namespace = argparse.Namespace(x="old", other=1)
    with pytest.raises(SystemExit):
        parser.parse_args([], namespace)
    assert vars(namespace) == {"x": "old", "other": 1}
    assert parser.parse_args(["--x=new"], namespace) is namespace
    assert vars(namespace) == {"x": "new", "y": None, "other": 1}


@pytest.mark.parametrize("argv", ["--help", "-h", "--bogus --help", "-h a b"])
def test_help_prints_the_docstring(capsys: pytest.CaptureFixture[str], argv: str) -> None:
    parser = build_parser(f"\n \n{_ARCHIVE}")
    with pytest.raises(SystemExit) as exc_info:
        parser.parse_args(argv.split())
    captured = capsys.readouterr()
    expected = _ARCHIVE.lstrip("\n").rstrip() + "\n"
    assert (exc_info.value.code, captured.out, captured.err) == (0, expected, "")


def test_help_can_be_disabled(capsys: pytest.CaptureFixture[str]) -> None:
    doc = "Usage: tool [options]\n\n-h, --human-readable  Text"
    assert build_parser(doc).parse_args(["-h"]).human_readable is True
    parser = build_parser(doc, help=False)
    assert failure(capsys, parser, ["--help"]) == "tool: error: unknown option --help"


def test_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        build_parser("Usage: tool <x>", version="1.2").parse_args(["--version"])
    assert (exc_info.value.code, capsys.readouterr().out) == (0, "1.2\n")
    parser = build_parser("Usage: tool <x>")
    assert failure(capsys, parser, ["--version"]) == "tool: error: unknown option --version"


@pytest.mark.parametrize("pattern", ["-h | --help | --version", "(-h | --help)", "--version"])
def test_usage_line_which_only_shows_help_or_version(pattern: str) -> None:
    doc = f"Usage:\n  tool add <x>\n  tool {pattern}\n  tool list\n\n-h, --help"
    args = build_parser(doc, version="1.2").parse_args(["add", "1"])
    assert (args.command, args.x) == ("add", "1")
    doc = f"Usage: tool <x>\n       tool {pattern}"
    assert build_parser(doc, version="1.2").parse_args(["a"]).x == "a"


def test_usage_lines_which_only_show_help_and_version(
    capsys: pytest.CaptureFixture[str],
) -> None:
    parser = build_parser("Usage: tool --help\n       tool --version", version="1.2")
    with pytest.raises(SystemExit) as exc_info:
        parser.parse_args(["--version"])
    assert (exc_info.value.code, capsys.readouterr().out) == (0, "1.2\n")
    assert "required: --help" in failure(capsys, parser, [])


@pytest.mark.parametrize(
    "pattern", ["--version", "[--help]", "--help <topic>", "--help | --all", "--help=TOPIC"]
)
def test_other_usage_lines_with_help_or_version_are_regular_patterns(pattern: str) -> None:
    with pytest.raises(UnsupportedPattern):
        build_parser(f"Usage: tool add <x>\n       tool {pattern}")


def test_format_usage() -> None:
    assert build_parser("Text\n\n  usage: tool\n    <x>\n\nMore").format_usage() == (
        "usage: tool\n    <x>\n"
    )


@pytest.mark.parametrize(
    "usage, name",
    [
        ("--dry-run", "dry_run"),
        ("<Some-File>", "some_file"),
        ("--async", "async_"),
        ("<command>", "command"),
    ],
)
def test_attribute_names(usage: str, name: Optional[str]) -> None:
    assert list(vars(build_parser(f"Usage: tool [{usage}]").parse_args([]))) == [name]


@pytest.mark.parametrize(
    "pattern, reason",
    [
        ("--dry-run <dry_run>", "<dry_run> and --dry-run at line 1, column 13"),
        ("--async --async_", '"args.async_"'),
        ("go <command>", 'conflicts with "args.command"'),
        ("<1>", "can not be used as attribute name"),
        ("--__dict__", "can not be used as attribute name"),
    ],
)
def test_rejects_unusable_attribute_names(pattern: str, reason: str) -> None:
    with pytest.raises(SpecError) as exc_info:
        build_parser(f"Usage: tool {pattern}")
    assert reason in exc_info.value.reason


def test_unsupported_pattern_is_reported_before_parsing() -> None:
    with pytest.raises(UnsupportedPattern) as exc_info:
        build_parser("Usage:\n    tool (<src> <dst>)...")
    assert str(exc_info.value) == (
        "line 2, column 10\n"
        "    tool (<src> <dst>)...\n"
        "         ^^^^^^^^^^^^^^^^\n"
        "Only a single positional argument can be repeated."
    )


def test_usage_error() -> None:
    with pytest.raises(UsageError, match="^unknown option --bogus$") as exc_info:
        build_parser("Usage: tool").parse_args(["--bogus"])
    assert exc_info.value.code == 2
    copied = pickle.loads(pickle.dumps(exc_info.value))
    assert (copied.message, copied.code) == ("unknown option --bogus", 2)


def test_abbreviated_options_are_opt_in() -> None:
    doc = "Usage: tool [--verbose]"
    assert build_parser(doc, allow_abbrev=True).parse_args(["--verb"]).verbose is True
    with pytest.raises(UsageError, match="unknown option --verb"):
        build_parser(doc).parse_args(["--verb"])


def test_partial_parsing_is_not_available() -> None:
    with pytest.raises(NotImplementedError):
        build_parser("Usage: tool").parse_known_args([])


def test_string_is_not_a_list_of_arguments() -> None:
    with pytest.raises(TypeError):
        build_parser("Usage: tool").parse_args("a b")
