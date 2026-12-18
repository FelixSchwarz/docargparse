import pytest

from docargparse import UnsupportedPattern, parse_spec
from docargparse._plan import ExclusiveGroup, ParserPlan, Positional, compile_plan


def plan(usage: str) -> ParserPlan:
    return compile_plan(parse_spec(f"Text\n\nUsage: {usage}\n\n-a, --all\n-n, --dry-run"))


@pytest.mark.parametrize(
    "pattern, nargs",
    [
        ("<a> B", [None, None]),
        ("<a> [B]", [None, "?"]),
        ("[<a> B]", ["?", "?"]),
        ("([<a>]) (B)", [None, None]),
        ("<a> B...", [None, "+"]),
        ("<a> [B...]", [None, "*"]),
        ("<a> [B]...", [None, "*"]),
        ("[<a>] [B...]", ["?", "*"]),
    ],
)
def test_positionals(pattern: str, nargs: list) -> None:
    (branch,) = plan(f"tool {pattern}").branches
    assert branch.positionals == (Positional("<a>", nargs[0]), Positional("B", nargs[1]))


@pytest.mark.parametrize(
    "pattern, nargs",
    [
        ("[<a>] <b>", [None, None]),
        ("[<a>] <b>...", [None, "+"]),
        ("[<a>] [<b>] <c>", [None, None, None]),
        ("[<a>] <b> [<c>]", [None, None, "?"]),
    ],
)
def test_optional_argument_before_required_one_is_always_required(
    pattern: str, nargs: list
) -> None:
    spec = parse_spec(f"Text\n\nUsage: tool {pattern}")
    result = compile_plan(spec)
    assert [positional.nargs for positional in result.branches[0].positionals] == nargs
    notes = [spec.source[note.span.start : note.span.end] for note in result.notes]
    assert notes == ["<a>", "<b>"][: pattern.count("[") - nargs.count("?")]


@pytest.mark.parametrize(
    "pattern, required, groups",
    [
        ("[-a -n]", (), ()),
        ("-a [-n]", ("--all",), ()),
        ("[options]", (), ()),
        ("[--all | -n]", (), (ExclusiveGroup(("--all", "--dry-run"), required=False),)),
        ("(-a | (-n))", (), (ExclusiveGroup(("--all", "--dry-run"), required=True),)),
        ("-a | -n", (), (ExclusiveGroup(("--all", "--dry-run"), required=True),)),
        ("(-a | --all) [-n]", ("--all",), ()),
        ("[-a | --all] [-n]", (), ()),
    ],
)
def test_options(pattern: str, required: tuple, groups: tuple) -> None:
    (branch,) = plan(f"tool {pattern}").branches
    assert branch.allowed == {"--all", "--dry-run"}
    assert (branch.required, branch.groups) == (required, groups)


def test_each_command_has_its_own_rules() -> None:
    add, show = plan("tool [-a] add <f>...\n       tool show -n [<f>]").branches
    assert (add.command, add.allowed, add.required) == ("add", {"--all"}, ())
    assert (show.command, show.allowed, show.required) == ("show", {"--dry-run"}, ("--dry-run",))
    assert (add.positionals[0].nargs, show.positionals[0].nargs) == ("+", "?")


@pytest.mark.parametrize(
    "pattern, reason",
    [
        ("[(-a -n)]", "must be used together"),
        ("[(<a> <b>)]", "must be used together"),
        ("(<a> <b>)...", "Only a single positional argument can be repeated"),
        ("-a...", "Only a single positional argument can be repeated"),
        ("go...", "Only a single positional argument can be repeated"),
        ("<a>... <b>", "Only the last positional argument"),
        ("[<a>...] <b>", "Only the last positional argument"),
        ("<a> <a>", 'use "<a>..." for a list'),
        ("-a --all", "--all is used more than once"),
        ("-a [-a | -n]", "--all is used more than once"),
        ("[options] [options]", "used more than once"),
        ("(<a> | <b>)", "Only single options can be mutually exclusive"),
        ("[-a | <b>]", "Only single options can be mutually exclusive"),
        ("[-a | [-n]]", "Only single options can be mutually exclusive"),
        ("[-a | -n -x]", "Only single options can be mutually exclusive"),
        ("(copy <x> | <path>)", "Only single options can be mutually exclusive"),
        ("(add | rm) <a>", "separate usage line for each command"),
        ("[add]", "Optional commands"),
        ("remote add", "Nested commands"),
        ("<a> add", "must be the first positional"),
        ("[--] <a>", '"--" is not supported'),
        ("-", '"-" is not supported'),
        ("<a>\n       tool -a", "each one starts with a command"),
        ("add\n       tool <a>", "each one starts with a command"),
        ("add <a>\n       tool add -n", 'already a pattern for "add" at line 3, column 13'),
    ],
)
def test_rejects_patterns_which_can_not_be_enforced(pattern: str, reason: str) -> None:
    with pytest.raises(UnsupportedPattern) as exc_info:
        plan(f"tool {pattern}")
    assert reason in exc_info.value.reason
    assert exc_info.value.line is not None


def test_independent_choices_do_not_multiply() -> None:
    choices = " ".join(f"[--x{i} | --y{i}]" for i in range(20))
    (branch,) = plan(f"tool {choices}").branches
    assert len(branch.groups) == 20
