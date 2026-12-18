import dataclasses
from typing import Union

import pytest

from docargparse import SpecError, UnsupportedPattern, parse_spec
from docargparse.ast import (
    Argument,
    Choice,
    Command,
    Group,
    Node,
    OneOrMore,
    OptionRef,
    OptionSpec,
    OptionsShortcut,
    Sequence,
    Spec,
)


def outline(node: Node) -> Union[str, tuple]:
    if isinstance(node, (Command, Argument)):
        return node.name
    if isinstance(node, OptionRef):
        return node.key
    if isinstance(node, OptionsShortcut):
        return "[options]"
    if isinstance(node, Sequence):
        return ("seq", *map(outline, node.items))
    if isinstance(node, Choice):
        return ("|", *map(outline, node.alternatives))
    if isinstance(node, OneOrMore):
        return ("...", outline(node.body))
    return ("()" if isinstance(node, Group) else "[]", outline(node.body))


def usage_outline(doc: str) -> list[Union[str, tuple]]:
    return [outline(pattern) for pattern in parse_spec(doc).usage]


def option(doc: str) -> OptionSpec:
    (declared,) = parse_spec(doc).options
    return declared


def error(doc: str) -> SpecError:
    with pytest.raises(SpecError) as exc_info:
        parse_spec(doc)
    return exc_info.value


@pytest.mark.parametrize(
    "pattern, expected",
    [
        ("", ("seq",)),
        ("copy <src> DEST", ("seq", "copy", "<src>", "DEST")),
        ("[A B]", ("seq", ("[]", ("seq", "A", "B")))),
        ("[(A B)]", ("seq", ("[]", ("seq", ("()", ("seq", "A", "B")))))),
        ("FILE...", ("seq", ("...", "FILE"))),
        ("(A B) ...", ("seq", ("...", ("()", ("seq", "A", "B"))))),
        ("[--all | <id>]", ("seq", ("[]", ("|", ("seq", "--all"), ("seq", "<id>"))))),
        ("a | b c", ("seq", ("|", ("seq", "a"), ("seq", "b", "c")))),
        ("[options] -ab --size=N", ("seq", "[options]", "-a", "-b", "--size")),
        ("[--] -", ("seq", ("[]", ("seq", "--")), "-")),
    ],
)
def test_usage_pattern(pattern: str, expected: tuple) -> None:
    assert usage_outline(f"Usage: tool {pattern}") == [expected]


@pytest.mark.parametrize(
    "doc",
    [
        "Usage: tool a\n       tool b",
        "Usage:\n  tool a\n  tool b\n\nText",
        "usage:\ntool a\ntool b\n \nText",
        "Intro\n\n    USAGE:\n        tool\n            a\n        tool b\n    ",
        "Usage: tool a\r\n       tool b\r\n\r\nText\r\n",
    ],
)
def test_usage_section_layouts(doc: str) -> None:
    spec = parse_spec(doc)
    assert spec.prog == "tool"
    assert [outline(pattern) for pattern in spec.usage] == [("seq", "a"), ("seq", "b")]


def test_nodes_refer_to_the_original_text() -> None:
    doc = """
    Usage:
        tool [options] (add|rm) -xf OUT
            [--name=<n>] <f>...

    Options:
        -f, --file <path>   Output
    """
    spec = parse_spec(doc)
    excerpts = [doc[node.span.start : node.span.end] for node in spec.walk()]
    assert excerpts[1:] == [
        "[options]",
        "(add|rm)",
        "add|rm",
        "add",
        "add",
        "rm",
        "rm",
        "-x",
        "f OUT",
        "[--name=<n>]",
        "--name=<n>",
        "--name=<n>",
        "<f>...",
        "<f>",
    ]
    assert [doc[o.span.start : o.span.end] for o in spec.options] == [
        "-f, --file <path>",
        "-x",
        "--name=<n>",
    ]


def test_tree_is_immutable() -> None:
    spec = parse_spec("Usage: tool <file>")
    assert hash(spec) == hash(parse_spec(spec.source))
    with pytest.raises(dataclasses.FrozenInstanceError):
        spec.prog = "other"  # ty: ignore[invalid-assignment]


@pytest.mark.parametrize(
    "signature, spellings, metavar",
    [
        ("-v", ("-v",), None),
        ("-v, --verbose", ("-v", "--verbose"), None),
        ("--verbose -v", ("--verbose", "-v"), None),
        ("-f FILE, --file=FILE", ("-f", "--file"), "FILE"),
        ("-f, --file <path>", ("-f", "--file"), "<path>"),
        ("-f FILE, --file=<path>", ("-f", "--file"), "<path>"),
        ("--file=<some path>", ("--file",), "<some path>"),
        ("--range=<a>,<b>", ("--range",), "<a>,<b>"),
        ("--set=KEY=VALUE", ("--set",), "KEY=VALUE"),
        ("-?", ("-?",), None),
    ],
)
def test_option_signature(signature: str, spellings: tuple[str, ...], metavar: str) -> None:
    declared = option(f"Usage: tool [options]\n\n  {signature}  Some text.")
    assert (declared.spellings, declared.metavar) == (spellings, metavar)
    assert declared.takes_value == (metavar is not None)
    assert declared.description == "Some text."


def test_option_key_is_the_last_long_name() -> None:
    assert option("Usage: tool [options]\n\n-c, --color, --colour  Text").key == "--colour"
    assert option("Usage: tool [options]\n\n-c, -C  Text").key == "-C"


@pytest.mark.parametrize(
    "description, default",
    [
        ("[default: zip]", "zip"),
        ("Text [DEFAULT: a b ]", "a b "),
        ('Text [default: "x"]', '"x"'),
        ("Text\n    continued [default: [1]]", "[1]"),
        ("[default: ]", ""),
        ("[fallback: zip]", None),
        ("Text\n\n        indented [default: zip]", "zip"),
        ("Text\n\n  Unrelated text", None),
    ],
)
def test_option_default(description: str, default: str) -> None:
    assert option(f"Usage: tool [options]\n\n  --format=FMT  {description}").default == default


def test_default_of_an_argument_does_not_belong_to_the_previous_option() -> None:
    spec = parse_spec("Usage: tool [options] [<x>]\n\n--out=F  Text\n<x>  Text [default: a]")
    assert spec.options[0].default is None


def test_default_of_an_option_which_is_indented_with_tabs() -> None:
    spec = parse_spec("Usage: tool [options]\n\n\t--out=F\n\t\tText [default: a]\n\nText")
    assert spec.options[0].default == "a"


def test_default_below_a_horizontal_rule_does_not_belong_to_the_previous_option() -> None:
    spec = parse_spec("Usage: tool [options]\n\n--out=F  Text\n\nNotes\n-----\n[default: a]")
    assert [(option.key, option.default) for option in spec.options] == [("--out", None)]


@pytest.mark.parametrize(
    "doc",
    [
        "Usage: tool\n  --force  <x>",
        "Usage: tool\n\t--force <x>",
        "Usage: tool\n  --force\n  <x>",
        "Usage:    tool\n  --force\n  <x>",
        "Usage: tool --force <x>",
        "Usage: tool\n  --force <x>\n\n--force  Text",
    ],
)
def test_continuation_line_with_flag_and_argument(doc: str) -> None:
    spec = parse_spec(doc)
    assert [type(node) for node in spec.usage[0].items] == [OptionRef, Argument]


def test_punctuation_as_short_option() -> None:
    spec = parse_spec("Usage: tool [options]\n\n-+, --add  Add\n-> text")
    assert [option.spellings for option in spec.options] == [("-+", "--add")]


def test_flags_do_not_have_a_default() -> None:
    assert option("Usage: tool [options]\n\n  --quiet  Be quiet [default: no]").default is None


def test_text_which_does_not_declare_an_option() -> None:
    doc = """
    Use "--force" with care.

    Usage:
        tool [options]
            --used=N

    - bullet point
    -----
    --
    """
    assert [o.key for o in parse_spec(doc).options] == ["--used"]


@pytest.mark.parametrize("text", ["Notes:\n    Text", "\n  Text", "\nText"])
def test_unrelated_text_is_not_part_of_the_description(text: str) -> None:
    doc = f"Usage: tool [options]\n\n  --format=FMT  Output format.\n{text}"
    assert option(doc).description == "Output format."


def test_accepts_single_space_before_description_after_explicit_value() -> None:
    declared = option("Usage: tool [options]\n\n  --config=<path> Use another file\n    if set")
    assert (declared.metavar, declared.description) == ("<path>", "Use another file\nif set")


def test_options_shortcut_excludes_options_used_in_any_alternative() -> None:
    spec = parse_spec("""
    Usage:
        tool [options] run
        tool -q stop

    Options:
        --force
        -q, --quiet
        --jobs=N
    """)
    assert [o.key for o in spec.shortcut_options] == ["--force", "--jobs"]


@pytest.mark.parametrize(
    "declaration, pattern, expected",
    [
        ("--out FILE", "--out X Y", ("seq", "--out", "Y")),
        ("--out", "--out X Y", ("seq", "--out", "X", "Y")),
        ("-o FILE", "-vo X Y", ("seq", "-v", "-o", "Y")),
        ("-o FILE", "-oX Y", ("seq", "-o", "Y")),
    ],
)
def test_declaration_decides_if_a_word_is_the_option_value(
    declaration: str, pattern: str, expected: tuple
) -> None:
    assert usage_outline(f"Usage: tool {pattern}\n\n{declaration}") == [expected]


def test_independent_choices_do_not_multiply() -> None:
    choices = " ".join(f"[--a{i} | --b{i}]" for i in range(20))
    spec = parse_spec(f"Usage: tool {choices}")
    assert sum(isinstance(node, Choice) for node in spec.walk()) == 20


@pytest.mark.parametrize(
    "doc, reason",
    [
        ("Some text", 'no line which starts with "Usage:"'),
        ("Usage: a\n\nUsage: b", 'only one "Usage:" section'),
        ("Usage:\n\n  tool", "usage section is empty"),
        ("Usage: [options]", "must start with the name of the program"),
        ("Usage: tool[options]", "must start with the name of the program"),
        ("Usage: tool a\nOptions:\n  --foo", "Add a blank line"),
        ("Usage: tool a\nSome text", "Add a blank line"),
        ("Usage:\n        tool a\n    Some text", "Add a blank line"),
        ("Usage:\nOptions:\n  --foo", "must start with the name of the program"),
        ("Usage: ...", "must start with the name of the program"),
        ("Usage: =foo", "must start with the name of the program"),
        ("Usage: tool (a", '"(" is never closed'),
        ("Usage: tool [a)", '"[" is never closed'),
        ("Usage: tool a)", "matching opening bracket"),
        ("Usage: tool []", "group is empty"),
        ("Usage: tool [a|]", 'both sides of "|"'),
        ("Usage: tool ...", "nothing to repeat"),
        ("Usage: tool -ab...", "unclear which option"),
        ("Usage: tool options", 'only supported as "[options]"'),
        ("Usage: tool <some file>", "is incomplete"),
        ("Usage: tool --size=", "name for the value of --size is missing"),
        ("Usage: tool --color[=WHEN]", "Optional values are not supported"),
        ("Usage: tool -o=FILE", "Declare -o"),
        ("Usage: tool -o=\n\n-o FILE", "name for the value of -o is missing"),
        ("Usage: tool -o<x\n\n-o FILE", "is incomplete"),
        ("Usage: tool [---]", '"---" is not a valid option name'),
        ("Usage: tool -x-", '"--" is not a valid option name'),
        ("Usage: tool [options]\n\n-v, --  Text", '"--" is not a valid option name'),
        ("Usage: tool [options]\n\n-a, --all,=N  Text", '"--all," is not a valid option name'),
        ("Usage: tool [options]\n\n--file=<x  Text", "unbalanced angle brackets"),
        ("Usage: tool --all=N\n\n--all  Text", "--all does not take a value"),
        ("Usage: tool --all --all=N", "--all does not take a value"),
        ("Usage: tool [--size]\n\n--size=N  Text", "--size requires a value"),
        ("Usage: tool --size -v\n\n--size=N  Text", "--size requires a value"),
        ("Usage: tool\n\n-v, --verbose\n-v, --version", "-v is already declared at line 3"),
        ("Usage: tool\n\n--color[=WHEN]  Text", "optional value are not supported"),
        ("Usage: tool\n\n-foo  Text", "-foo is ambiguous"),
        ("Usage: tool\n\n--quiet Print less text", "at least two spaces"),
        ("Usage: tool\n\n--quiet\tPrint less text", "at least two spaces"),
        # docopt ignores these default values
        ("Usage: tool\n\n--format=F Text [default: zip]", "It is unclear"),
        ("Usage: tool\n\n--format=F Text\n [default: zip]", "It is unclear"),
        # docopt uses these default values
        ("Usage: tool\n\n  --format=F  Text\n\nText [default: zip]", "It is unclear"),
        ("Usage: tool\n\n  --format=F  Text\nNotes: [default: zip]", "It is unclear"),
        ("Usage: tool\n\n  --format=F  Text\n\t\t<x> [default: zip]", "It is unclear"),
        ("Usage: tool\n  --size N", "It is unclear if N is the value of --size"),
        ("Usage: tool\n  -s N", "It is unclear if N is the value of -s"),
        ("Usage: tool\n  --quiet --force <x>", "It is unclear if <x> is the value of --force"),
        ("Usage: tool copy tool", '"tool" is the name of the program'),
        ("Usage: tool\n  copy tool", '"tool" is the name of the program'),
        ("Usage: tool\n\n--size= N", "name for the value of --size is missing"),
    ],
)
def test_rejects_invalid_docstring(doc: str, reason: str) -> None:
    exc = error(doc)
    assert reason in exc.reason
    assert not isinstance(exc, UnsupportedPattern)


def test_error_shows_the_position() -> None:
    exc = error("Copy files.\n\nUsage:\n\ttool (<src>\n")
    assert (exc.line, exc.column) == (4, 7)
    assert str(exc) == 'line 4, column 7\n\ttool (<src>\n\t     ^\n"(" is never closed.'


def test_missing_docstring() -> None:
    with pytest.raises(SpecError, match="-OO"):
        parse_spec(None)  # ty: ignore[invalid-argument-type]


def test_custom_parser_can_use_patterns_which_argparse_does_not_support() -> None:
    def parse_rows(spec: Spec, argv: list[str]) -> list[dict[str, str]]:
        keys = [node.name for node in spec.walk() if isinstance(node, Argument)]
        width = len(keys)
        return [dict(zip(keys, argv[i : i + width])) for i in range(0, len(argv), width)]

    spec = parse_spec("Usage: copy (<src> <dst>)...")
    rows = parse_rows(spec, ["a", "b", "c", "d"])
    assert rows == [{"<src>": "a", "<dst>": "b"}, {"<src>": "c", "<dst>": "d"}]
