import json
import re
from pathlib import Path

import pytest
from usage_examples import EXAMPLES

from docargparse import SpecError, UnsupportedPattern, UsageError, build_parser, parse_argv


_TESTS_DIR = Path(__file__).parent
_REFERENCE = json.loads((_TESTS_DIR / "docopt_reference.json").read_text("utf-8"))

_UNSUPPORTED_TESTCASES = {
    "Usage: foo (--xx=x|--yy=y)...",
    "Usage: prog -v ...",
    "Usage: prog [-v -v]",
    "Usage: prog [-v | -vv | -vvv]",
    "usage: prog (<kind> --all | <name>)",
    "usage: prog (NAME | --foo NAME)",
    "usage: prog (NAME | --foo) [--bar | NAME]",
    "usage: prog (go <direction> --speed=<km/h>)...",
    "usage: prog --long=<arg> ...",
    "usage: prog <a> <b>\n           prog",
    "usage: prog [(-a -b)]",
    "usage: prog [(<name> <name>)]",
    "usage: prog [--ver --ver]",
    "usage: prog [-]",
    "usage: prog [-o <o>]...",
    "usage: prog [<kind> | <name> <type>]",
    "usage: prog [<name> <name>]",
    "usage: prog [NAME [NAME ...]]",
    "usage: prog [go go]",
    "usage: prog [go]",
    "usage: prog go...",
    "usage: prog\n           prog <a> <b>",
    "Usage:\n  prog ship new <name>...",
}


def typed(result: object) -> object:
    """
    Make `True` and `1` distinguishable.
    """
    if isinstance(result, dict):
        return {key: (type(value), value) for key, value in result.items()}
    return result


def run(
    capsys: pytest.CaptureFixture[str], doc: str, argv: list[str], options_first: bool = False
) -> object:
    try:
        return parse_argv(doc, argv, options_first=options_first, allow_abbrev=True)
    except SystemExit as e:
        captured = capsys.readouterr()
        if e.code == 0:
            assert captured.err == ""
            assert captured.out == doc.lstrip("\n").rstrip() + "\n"
            return "help"
        assert (e.code, captured.out) == (1, "")
        return "error"


@pytest.mark.parametrize(
    "name, call", [(name, call) for name, example in EXAMPLES.items() for call in example.calls]
)
def test_same_result_as_docopt(capsys: pytest.CaptureFixture[str], name: str, call: str) -> None:
    example = EXAMPLES[name]
    result = run(capsys, example.doc, call.split(), example.options_first)
    assert typed(result) == typed(_REFERENCE[name][call])


@pytest.mark.parametrize("name", EXAMPLES)
@pytest.mark.parametrize("argv", ["--help", "-h", "--bogus"])
def test_help_and_unknown_option(capsys: pytest.CaptureFixture[str], name: str, argv: str) -> None:
    example = EXAMPLES[name]
    expected = "error" if argv == "--bogus" else "help"
    assert run(capsys, example.doc, [argv], example.options_first) == expected


@pytest.mark.parametrize("name", EXAMPLES)
def test_build_parser_supports_all_examples(name: str) -> None:
    example = EXAMPLES[name]
    parser = build_parser(example.doc, options_first=example.options_first)
    assert parser.format_help().strip("\n") == example.doc.strip("\n").rstrip()


def read_testcases() -> list[tuple[str, str, object]]:
    text = (_TESTS_DIR / "docopt_testcases.docopt").read_text("utf-8")
    text = re.sub("#.*$", "", text, flags=re.MULTILINE)
    testcases = []
    for fixture in text.split('r"""')[1:]:
        doc, _, calls = fixture.partition('"""')
        for call in calls.split("$ prog")[1:]:
            argv, _, expected = call.partition("\n")
            testcases.append((doc, argv, json.loads(expected)))
    return testcases


@pytest.mark.parametrize("doc, argv, expected", read_testcases())
def test_original_testcases(
    capsys: pytest.CaptureFixture[str], doc: str, argv: str, expected: object
) -> None:
    usage = re.split(r"\n\s*\n", doc[doc.lower().index("usage:") :])[0].strip()
    if usage.startswith("Usage:\n  prog ship new"):
        usage = "Usage:\n  prog ship new <name>..."
    if usage in _UNSUPPORTED_TESTCASES:
        with pytest.raises(UnsupportedPattern):
            parse_argv(doc, argv.split())
        return
    result = run(capsys, doc, argv.split())
    assert typed(result) == typed("error" if expected == "user-error" else expected)


def test_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        parse_argv(
            "Usage: tool [options]\n\n--version", ["--vers"], version="1.2", allow_abbrev=True
        )
    assert (exc_info.value.code, capsys.readouterr().out) == (0, "1.2\n")


def test_empty_version_is_ignored() -> None:
    doc = "Usage: tool [options]\n\n--version"
    assert parse_argv(doc, ["--version"], version="") == {"--version": True}


def test_uses_sys_argv_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.argv", ["ignored", "a"])
    assert parse_argv("Usage: tool [<x>]") == {"<x>": "a"}
    assert parse_argv("Usage: tool [<x>]", []) == {"<x>": None}


def test_keys_may_have_the_same_python_name() -> None:
    doc = "Usage: tool [--dry-run] <dry_run>"
    assert parse_argv(doc, ["x"]) == {"--dry-run": False, "<dry_run>": "x"}
    with pytest.raises(SpecError):
        build_parser(doc)


def test_argument_is_a_list_if_any_command_repeats_it() -> None:
    doc = "Usage: tool add <f>...\n       tool show [<f>]\n       tool list"
    assert parse_argv(doc, ["show", "a"])["<f>"] == ["a"]
    assert parse_argv(doc, ["show"])["<f>"] == []
    assert parse_argv(doc, ["list"])["<f>"] == []


def test_two_parser_stages() -> None:
    main_doc = EXAMPLES["arguments for another parser"].doc
    main_args = parse_argv(main_doc, ["--test", "play", "--async", "a.ogg"], options_first=True)
    assert (main_args["--test"], main_args["<command>"]) == (True, "play")
    args = parse_argv(EXAMPLES["python keyword"].doc, main_args["<args>"])
    assert args == {"--async": True, "<FILE>": "a.ogg"}


def test_abbreviated_options_are_opt_in() -> None:
    doc = "Usage: tool [--verbose]"
    assert parse_argv(doc, ["--verb"], allow_abbrev=True) == {"--verbose": True}
    with pytest.raises(UsageError, match="unknown option --verb"):
        parse_argv(doc, ["--verb"])
