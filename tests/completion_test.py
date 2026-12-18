import re
import shlex
import shutil
import subprocess
from typing import Any

import pytest

from docargparse import UnsupportedPattern, build_parser, parse_argv


_SCHEMA = """
Usage:
    db-schema [--quiet | --json] status <cfg>
    db-schema [--quiet] [--format=NAME] upgrade <cfg> [<revision>]

Options:
    --quiet            Print less
    --json             Print JSON
    -f, --format=NAME  Output format
"""

requires_bash = pytest.mark.skipif(shutil.which("bash") is None, reason="requires bash")


def script(capsys: pytest.CaptureFixture[str], doc: str, **kwargs: Any) -> str:
    with pytest.raises(SystemExit) as exc_info:
        build_parser(doc, **kwargs).parse_args(["--print-completion", "bash"])
    assert exc_info.value.code == 0
    return capsys.readouterr().out


def complete(script: str, *words: str) -> list[str]:
    line = re.sub(" ?([=:]) ?", r"\1", " ".join(words))
    replaced = words[-1].strip("=:")
    commands = f"""
        set -eu
        {script}
        COMP_WORDS=("$@")
        COMP_CWORD=$(($# - 1))
        COMP_LINE={shlex.quote(line)}
        "$(complete -p -- "$1" | sed 's/.*-F \\([^ ]*\\) .*/\\1/')" "$1" {shlex.quote(replaced)}
        printf '%s\\n' ${{COMPREPLY[@]+"${{COMPREPLY[@]}}"}}
    """
    argv = ["bash", "--norc", "-c", commands, "bash", *words]
    result = subprocess.run(argv, capture_output=True, text=True, check=True)
    assert result.stderr == ""
    return result.stdout.split()


@requires_bash
@pytest.mark.parametrize(
    "words, expected",
    [
        ([""], ["status", "upgrade"]),
        (["up"], ["upgrade"]),
        (["--quiet", "st"], ["status"]),
        (["--format", "zip", ""], ["status", "upgrade"]),
        (["--format", "=", "zip", "st"], ["status"]),
        (["--j"], ["--json"]),
        (["status", "--"], ["--quiet", "--json", "--help"]),
        (["upgrade", "cfg", "--"], ["--quiet", "--format", "--help"]),
        (["upgrade", "-"], ["--quiet", "-f", "--format", "-h", "--help"]),
        (["--format", "=", "a", ":", "b", "st"], ["status"]),
        (["-ffoo", "st"], ["status"]),
        (["-f", "zip", "st"], ["status"]),
        (["--form", "zip", "st"], []),
        (["--format", ""], []),
        (["--format", "="], []),
        (["-f", "--"], []),
        (["status", ""], []),
        (["status", "--", "--"], []),
    ],
)
def test_candidates(
    capsys: pytest.CaptureFixture[str], words: list[str], expected: list[str]
) -> None:
    assert complete(script(capsys, _SCHEMA), "db-schema", *words) == expected


@requires_bash
def test_options_first(capsys: pytest.CaptureFixture[str]) -> None:
    output = script(capsys, _SCHEMA, options_first=True)
    assert complete(output, "db-schema", "--q") == ["--quiet"]
    assert complete(output, "db-schema", "status", "--q") == []


@requires_bash
def test_help_is_only_suggested_if_it_is_available(capsys: pytest.CaptureFixture[str]) -> None:
    usage = "Usage: tool [options]\n\n-a, --all"
    assert complete(script(capsys, usage), "tool", "-") == ["-a", "--all", "-h", "--help"]
    assert complete(script(capsys, usage, help=False), "tool", "-") == ["-a", "--all"]
    host = "Usage: tool [options]\n\n-h HOST"
    assert complete(script(capsys, host), "tool", "-") == ["-h", "--help"]


@requires_bash
def test_names_are_not_evaluated_by_bash(capsys: pytest.CaptureFixture[str]) -> None:
    output = script(capsys, "Usage:\n  ./`id`.py $home\n  ./`id`.py b`id`*\n")
    assert complete(output, "./`id`.py", "") == [r"\$home", r"b\`id\`\*"]


@requires_bash
def test_reserved_word_as_command(capsys: pytest.CaptureFixture[str]) -> None:
    output = script(capsys, "Usage:\n  tool esac [--all]\n  tool list")
    assert complete(output, "tool", "esac", "--a") == ["--all"]


@requires_bash
def test_command_with_colon(capsys: pytest.CaptureFixture[str]) -> None:
    output = script(capsys, "Usage:\n  tool db:load\n  tool db:save")
    assert complete(output, "tool", "db", ":") == ["load", "save"]
    assert complete(output, "tool", "db", ":", "s") == ["save"]
    # without ":" in COMP_WORDBREAKS
    assert complete(output, "tool", "db:s") == ["db:save"]


@requires_bash
def test_quoted_command(capsys: pytest.CaptureFixture[str]) -> None:
    output = script(capsys, "Usage:\n  tool add [--all]\n  tool list [--long]")
    assert complete(output, "tool", '"add"', "--") == ["--all", "--help"]


@requires_bash
def test_value_after_clustered_short_options(capsys: pytest.CaptureFixture[str]) -> None:
    output = script(capsys, "Usage: tool [options] run\n\n-v  Verbose\n-f FILE  File")
    assert complete(output, "tool", "-vf", "a", "r") == ["run"]
    assert complete(output, "tool", "-vf", "r") == []
    assert complete(output, "tool", "-fv", "r") == ["run"]


@requires_bash
def test_value_after_abbreviated_option(capsys: pytest.CaptureFixture[str]) -> None:
    output = script(capsys, _SCHEMA, allow_abbrev=True)
    assert complete(output, "db-schema", "--form", "zip", "st") == ["status"]
    assert complete(output, "db-schema", "--js", "st") == ["status"]


@requires_bash
def test_all_spellings_of_exit_options(capsys: pytest.CaptureFixture[str]) -> None:
    output = script(capsys, "Usage: tool run\n\n-V, --version  Version", version="1")
    assert complete(output, "tool", "-") == ["-h", "--help", "-V", "--version"]


def test_similar_program_names_use_different_functions(capsys: pytest.CaptureFixture[str]) -> None:
    functions = {script(capsys, f"Usage: {prog}").split("()")[0] for prog in ("a-b", "a_b", "a.b")}
    assert len(functions) == 3


def test_parse_argv(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        parse_argv(_SCHEMA, ["--print-completion=bash"])
    assert exc_info.value.code == 0
    assert capsys.readouterr().out == script(capsys, _SCHEMA)


def test_unknown_shell(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        build_parser(_SCHEMA).parse_args(["--print-completion", "tcsh"])
    assert exc_info.value.code == 2
    assert "--print-completion only supports bash" in capsys.readouterr().err


def test_opt_out(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        build_parser(_SCHEMA, completion=False).parse_args(["--print-completion", "bash"])
    assert exc_info.value.code == 2
    assert "unknown option --print-completion" in capsys.readouterr().err


def test_option_can_be_documented(capsys: pytest.CaptureFixture[str]) -> None:
    usage = "Usage:\n  tool add <x>\n  tool --print-completion=SHELL"
    assert "tool" in script(capsys, usage)
    with pytest.raises(UnsupportedPattern):
        build_parser(usage, completion=False)


def test_flag_with_the_same_name_belongs_to_the_program() -> None:
    args = build_parser("Usage: tool [--print-completion]").parse_args(["--print-completion"])
    assert args.print_completion is True
