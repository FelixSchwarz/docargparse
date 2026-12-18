import pytest

from docargparse import DocstringFinding, SpecError, check_docstring


def messages(doc: str, **kwargs: object) -> list[str]:
    return [finding.message for finding in check_docstring(doc, **kwargs)]  # ty: ignore[invalid-argument-type]


@pytest.mark.parametrize(
    "doc",
    [
        "Usage: tool",
        "Usage: tool [options] <x>\n\n-h, --help  Help\n--size=N  Size [default: 3]",
        "Usage:\n  tool [--all] add <x>\n  tool -h | --help\n\n-a, --all\n    All",
        "Usage: tool [--force <x>...]",
        "Usage: tool [-a | --quiet] --force <x>",
        "Usage: tool [options]\n\n--size=N\n--all\tAll",
        "Usage: tool [--size=N FILE]",
        "Usage: tool [-s | --source=FILE]\n\n-s  Read stdin\n--source=FILE  Read a file",
    ],
)
def test_no_findings(doc: str) -> None:
    assert check_docstring(doc) == ()


@pytest.mark.parametrize(
    "doc, message",
    [
        ("Usage: tool [<a>] <b>", "<a> can never be omitted because a required argument follows."),
        ("Usage: tool [options]", "There are no options for [options]."),
        (
            "Usage: tool [-a | --all]",
            '-a and --all are different options. Declare them as "-a, --all"',
        ),
        ("Usage: tool [--size N]", "--size is a flag and N is an independent argument."),
        ("Usage: tool [--quiet --size N]", "--size is a flag and N is an independent argument."),
        (
            "Usage: tool [-h HOST | --host=HOST]\n\n-h HOST  Host",
            "-h and --host are different options.",
        ),
        ("Usage: tool [--al]\n\n--all  All", "--all is declared but can not be used"),
        ("Usage: tool\n\n--help=TOPIC  Text", "--help is declared but can not be used"),
        ("Usage: tool [options]\n\n--all  All [default: yes]", "--all is a flag, so its default"),
        ("Usage: tool [options]\n\n--size=N Size", "Separate --size and its description"),
        ("Usage: tool [options]\n\n--size=N\tSize", "Separate --size and its description"),
    ],
)
def test_finding(doc: str, message: str) -> None:
    (finding,) = messages(doc)
    assert finding.startswith(message)


def test_findings_are_sorted_by_position() -> None:
    doc = "Text\n\nUsage:\n    tool [options] [<a>] <b>\n"
    assert check_docstring(doc, prog="my-tool") == (
        DocstringFinding('The program is called "my-tool" but the usage contains "tool".', 4, 5),
        DocstringFinding("There are no options for [options].", 4, 10),
        DocstringFinding(
            "<a> can never be omitted because a required argument follows.", line=4, column=21
        ),
    )


def test_position_within_a_group() -> None:
    (alias,) = check_docstring("Usage: tool [-q |\n  -v | --verbose]")
    assert (alias.line, alias.column) == (2, 3)
    (value,) = check_docstring("Usage: tool [--quiet --size N]")
    assert (value.line, value.column) == (1, 22)


def test_same_program_name() -> None:
    assert check_docstring("Usage: tool", prog="tool") == ()


def test_exit_options_depend_on_the_parameters() -> None:
    doc = "Usage: tool\n\n--version  Version\n-h, --help  Help"
    assert check_docstring(doc, version="1.0") == ()
    assert messages(doc) == ["--version is declared but can not be used with any usage pattern."]
    assert len(messages(doc, help=False)) == 2


def test_invalid_docstring() -> None:
    with pytest.raises(SpecError):
        check_docstring("Usage: tool (")
