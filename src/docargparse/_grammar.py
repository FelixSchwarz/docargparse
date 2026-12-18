"""
Read a docopt-style docstring.

The grammar is derived from docopt 0.6.2, see LICENSE.txt for the license.
https://github.com/docopt/docopt/blob/0.6.2/docopt.py
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass, replace
from typing import NoReturn, Optional, Union

from docargparse._errors import SpecError, describe_position
from docargparse.ast import (
    Argument,
    Choice,
    Command,
    Group,
    Node,
    OneOrMore,
    OptionalGroup,
    OptionRef,
    OptionSpec,
    OptionsShortcut,
    Sequence,
    Span,
    Spec,
)


__all__ = ["parse_spec"]


_USAGE_TITLE = re.compile(r"^[ \t]*(usage:)", re.IGNORECASE | re.MULTILINE)
_BLANK_LINE = re.compile(r"\n[ \t\r]*(?=\n|\Z)")
_LINE = re.compile(r"[^\n]+")
_USAGE_TOKEN = re.compile(r"\.\.\.|[\[\]()|]|(?:(?!\.\.\.)[^\s\[\]()|])+")

# A bullet point ("- text") or a horizontal rule ("-----") does not declare an option.
_OPTION_LINE = re.compile(r"[ \t]*(?=-[\w?#@]|-[+!%$&*/:.^~](?:,| {2}|\s*$)|--\w)", re.MULTILINE)
# docopt also ends a description at "<file>  Text" and at a horizontal rule.
_END_OF_DESCRIPTION = re.compile(r"[ \t]*(?:<\S+?>|-\S)")
_DOCOPT_DECLARATION = re.compile(r"\n *(?:<\S+?>|-\S)")
_END_OF_SIGNATURE = re.compile(r"\s*(?: {2}|\r|$)")
# The comma in "--range=<a>,<b>" is part of the metavar, the one in "--file=FILE, -f" is not.
_SIGNATURE_WORD = re.compile(r"[\s,]*(=?)((?:<[^<>]*>|[^\s,=<]|<|=(?!\Z)|,(?=[^\s,-]))+)")
# This is greedy like in docopt, so a default value may contain "]".
_DEFAULT = re.compile(r"\[default: (.*)\]", re.IGNORECASE)


def parse_spec(doc: str) -> Spec:
    """
    Return the syntax tree for a docstring.
    """
    if doc is None:
        raise SpecError(
            'There is no docstring. Python removes docstrings when running with "-OO", pass the usage text as a string constant in that case.'  # noqa: E501 (line too long)
        )
    if not isinstance(doc, str):
        raise TypeError(f"expected a docstring, got {type(doc).__name__}")

    usage_span = _find_usage(doc)
    options = _OptionTable(doc)
    for option in _read_declarations(doc, usage_span):
        options.add(option)
    prog, alternatives = _split_alternatives(doc, usage_span)
    usage = tuple(_UsageReader(doc, span, options).read() for span in alternatives)
    spec = Spec(
        source=doc,
        prog=prog,
        usage=usage,
        usage_span=usage_span,
        options=options.all(),
        shortcut_options=(),
    )
    used_keys = {node.key for node in spec.walk() if isinstance(node, OptionRef)}
    shortcut_options = tuple(option for option in spec.options if option.key not in used_keys)
    return replace(spec, shortcut_options=shortcut_options)


class _OptionTable:
    def __init__(self, source: str) -> None:
        self._source = source
        self._options: list[OptionSpec] = []
        self._by_spelling: dict[str, OptionSpec] = {}

    def add(self, option: OptionSpec) -> None:
        for spelling in option.spellings:
            existing = self._by_spelling.get(spelling)
            if existing is not None:
                position = describe_position(self._source, existing.span)
                reason = f"{spelling} is already declared at {position}."
                raise SpecError(reason, self._source, option.span)
        self._options.append(option)
        self._by_spelling.update(dict.fromkeys(option.spellings, option))

    def get(self, spelling: str) -> Optional[OptionSpec]:
        return self._by_spelling.get(spelling)

    def all(self) -> tuple[OptionSpec, ...]:
        return tuple(self._options)


def _read_declarations(source: str, usage_span: Span) -> Iterator[OptionSpec]:
    declarations = []
    boundaries = []
    for line in _LINE.finditer(source):
        if _END_OF_DESCRIPTION.match(source, *line.span()):
            boundaries.append(line.start())
        match = _OPTION_LINE.match(source, *line.span())
        if match is not None and not (usage_span.start <= match.end() < usage_span.end):
            declarations.append((match, line.end()))
    for index, (match, line_end) in enumerate(declarations):
        is_last = index == len(declarations) - 1
        text_end = len(source) if is_last else declarations[index + 1][0].start()
        text_end = min(
            (start for start in boundaries if line_end < start < text_end), default=text_end
        )
        signature = _END_OF_SIGNATURE.search(source, match.end(), line_end)
        span = Span(match.end(), signature.start() if signature else line_end)
        indent = match.end() - match.start()
        description_end = _end_of_description(source, Span(line_end, text_end), indent, usage_span)
        option = _read_declaration(source, span, source[span.end : description_end])
        # docopt does not know options which are indented with tabs.
        if option.takes_value and "\t" not in match.group():
            following = _DOCOPT_DECLARATION.search(source, line_end)
            docopt_end = following.start() if following else len(source)
            _check_default(source, option, Span(span.start, docopt_end))
        yield option


def _end_of_description(source: str, following: Span, indent: int, usage_span: Span) -> int:
    end = following.start
    after_blank_line = False
    for line in _LINE.finditer(source, following.start, following.end):
        text = line.group()
        after_blank_line = after_blank_line or "\n\n" in source[end : line.start()]
        if not text.strip():
            after_blank_line = True
            continue
        text_indent = len(text) - len(text.lstrip())
        if line.start() + text_indent == usage_span.start or text_indent < indent:
            break
        if after_blank_line and text_indent == indent:
            break
        end, after_blank_line = line.end(), False
    return end


def _check_default(source: str, option: OptionSpec, span: Span) -> None:
    """
    Ensure that docopt would use the same default value.

    docopt searches everything up to the next option or argument, even unrelated sections, but it
    ignores the text in front of the first double space.
    """
    _, _, docopt_description = source[span.start : span.end].strip().partition("  ")
    match = _DEFAULT.search(docopt_description)
    if (match.group(1) if match else None) != option.default:
        reason = f'It is unclear if the "[default: …]" in the following text belongs to {option.key}. The description must be separated by at least two spaces and must not contain unrelated text.'  # noqa: E501 (line too long)
        raise SpecError(reason, source, option.span)


def _read_declaration(source: str, span: Span, description: str) -> OptionSpec:
    signature = source[span.start : span.end]
    spellings: list[str] = []
    metavars: list[str] = []
    expects_value = False
    position = 0
    while position < len(signature):
        word = _SIGNATURE_WORD.match(signature, position)
        if word is None:
            raise SpecError("This is not a valid option declaration.", source, span)
        equals, text = word.groups()
        if text.startswith("-") and not equals:
            name, separator, value = text.partition("=")
            _check_spelling(name, source, span)
            spellings.append(name)
            expects_value = True
            if separator and not value:
                raise SpecError(f"The name for the value of {name} is missing.", source, span)
            if separator:
                metavars.append(value)
                expects_value = False
        elif expects_value:
            metavars.append(text)
            expects_value = False
            remainder = signature[word.end() :].lstrip(" ,")
            if remainder and not remainder.startswith("-") and not equals:
                raise SpecError(
                    "Separate the option and its description with at least two spaces.",
                    source,
                    span,
                )
        else:
            # "--file=FILE Some text": The metavar is explicit so the rest must be the description.
            prose = signature[word.start() :].strip(" ,")
            description = f"{prose}{description}"
            span = Span(span.start, span.start + len(signature[: word.start()].rstrip(" ,")))
            break
        position = word.end()

    if any(metavar.count("<") != metavar.count(">") for metavar in metavars):
        raise SpecError("The name of the value has unbalanced angle brackets.", source, span)
    default = _DEFAULT.search(description) if metavars else None
    return OptionSpec(
        key=_option_key(spellings),
        spellings=tuple(dict.fromkeys(spellings)),
        takes_value=bool(metavars),
        metavar=metavars[-1] if metavars else None,
        default=default.group(1) if default else None,
        description="\n".join(line.strip() for line in description.strip().split("\n")),
        span=span,
    )


def _check_spelling(name: str, source: str, span: Span) -> None:
    if not name.strip("-") or "," in name:
        raise SpecError(f'"{name}" is not a valid option name.', source, span)
    if "[" in name or "(" in name:
        raise SpecError("Options with an optional value are not supported.", source, span)
    if not name.startswith("--") and len(name) != 2:
        reason = f'{name} is ambiguous: A long option starts with "--", a short option has just one character ("-f FILE").'  # noqa: E501 (line too long)
        raise SpecError(reason, source, span)


def _option_key(spellings: list[str]) -> str:
    # docopt uses the last long name, existing programs rely on that key.
    long_names = [name for name in spellings if name.startswith("--")]
    return (long_names or spellings)[-1]


def _find_usage(source: str) -> Span:
    titles = list(_USAGE_TITLE.finditer(source))
    if not titles:
        raise SpecError('There is no line which starts with "Usage:".')
    if len(titles) > 1:
        position = describe_position(source, Span(*titles[0].span(1)))
        reason = f'There must be only one "Usage:" section, the first one is at {position}.'
        raise SpecError(reason, source, Span(*titles[1].span(1)))
    start, title_end = titles[0].span(1)
    blank_line = _BLANK_LINE.search(source, title_end)
    end = blank_line.start() if blank_line else len(source)
    end = start + len(source[start:end].rstrip())
    if end == title_end:
        reason = "The usage section is empty. The patterns must follow without a blank line."
        raise SpecError(reason, source, Span(start, end))
    return Span(start, end)


def _split_alternatives(source: str, usage_span: Span) -> tuple[str, list[Span]]:
    title_end = usage_span.start + len("usage:")
    usage_indent = usage_span.start - (source.rfind("\n", 0, usage_span.start) + 1)
    prog = None
    program_indent = 0
    starts: list[int] = []
    ends: list[int] = []
    for line in _LINE.finditer(source, title_end, usage_span.end):
        word = re.compile(r"\S+").search(source, line.start(), line.end())
        if word is None:
            continue
        span = Span(*word.span())
        if word.group() == prog:
            if starts:
                ends.append(line.start())
            starts.append(word.end())
        elif prog is None:
            prog = word.group()
            if line.start() > title_end:
                program_indent = word.start() - line.start()
            if re.search(r"[\[\]()|<>]|^[-=]|^\.\.\.|:$", prog):
                reason = "The usage pattern must start with the name of the program, followed by a space."  # noqa: E501 (line too long)
                raise SpecError(reason, source, span)
            starts.append(word.end())
        else:
            is_heading = source[word.start() : line.end()].rstrip().endswith(":")
            indent = word.start() - line.start()
            # "Usage:" in the first line of a function docstring does not have any indentation, so
            # compare with the program name as well (if that has its own line).
            if is_heading or indent <= usage_indent or indent < program_indent:
                reason = f'Expected "{prog}" or an indented continuation line. Add a blank line if the usage section should end here.'  # noqa: E501 (line too long)
                raise SpecError(reason, source, span)
        for other in re.compile(r"\S+").finditer(source, word.end(), line.end()):
            if other.group() == prog:
                reason = f'"{prog}" is the name of the program, it must only be used at the start of a usage pattern.'  # noqa: E501 (line too long)
                raise SpecError(reason, source, Span(*other.span()))
    ends.append(usage_span.end)
    return prog or "", [Span(start, end) for start, end in zip(starts, ends)]


@dataclass(frozen=True)
class _Token:
    text: str
    span: Span

    @property
    def is_word(self) -> bool:
        return self.text not in ("[", "]", "(", ")", "|", "...")


class _UsageReader:
    def __init__(self, source: str, span: Span, options: _OptionTable) -> None:
        self._source = source
        self._span = span
        self._options = options
        matches = _USAGE_TOKEN.finditer(source, span.start, span.end)
        self._tokens = [_Token(match.group(), Span(*match.span())) for match in matches]
        self._position = 0

    def read(self) -> Sequence:
        pattern = self._read_expression()
        token = self._current()
        if token is not None:
            self._fail(f'"{token.text}" does not have a matching opening bracket.', token.span)
        return pattern if isinstance(pattern, Sequence) else Sequence((pattern,), pattern.span)

    def _read_expression(self) -> Union[Sequence, Choice]:
        """
        expression ::= sequence ( '|' sequence )*
        """
        alternatives = [self._read_sequence()]
        token = self._current()
        if token is None or token.text != "|":
            return alternatives[0]
        while token is not None and token.text == "|":
            self._move()
            alternatives.append(self._read_sequence())
            if not (alternatives[-2].items and alternatives[-1].items):
                self._fail('There must be a pattern on both sides of "|".', token.span)
            token = self._current()
        span = Span(alternatives[0].span.start, alternatives[-1].span.end)
        return Choice(tuple(alternatives), span)

    def _read_sequence(self) -> Sequence:
        """
        sequence ::= ( atom [ '...' ] )*
        """
        items: list[Node] = []
        token = self._current()
        while token is not None and token.text not in ("]", ")", "|"):
            if token.text == "...":
                self._fail("There is nothing to repeat.", token.span)
            atoms = self._read_atom(token)
            ellipsis = self._current()
            if ellipsis is not None and ellipsis.text == "...":
                self._move()
                if len(atoms) > 1:
                    reason = "It is unclear which option should be repeated."
                    self._fail(reason, Span(atoms[0].span.start, ellipsis.span.end))
                span = Span(atoms[0].span.start, ellipsis.span.end)
                atoms = [OneOrMore(atoms[0], span)]
            items.extend(atoms)
            token = self._current()
        if items:
            return Sequence(tuple(items), Span(items[0].span.start, items[-1].span.end))
        position = self._span.start if token is None else token.span.start
        return Sequence((), Span(position, position))

    def _read_atom(self, token: _Token) -> list[Node]:
        """
        atom ::= '(' expression ')' | '[' expression ']' | '[options]'
               | long | shorts | argument | command
        """
        text = token.text
        if text in ("(", "["):
            return [self._read_group(token)]
        if text.startswith("--") and text != "--":
            return [self._read_long(token)]
        if text.startswith("-") and text not in ("-", "--"):
            return self._read_shorts(token)
        self._move()
        if text == "options":
            self._fail('"options" is only supported as "[options]".', token.span)
        if text.startswith("="):
            reason = '"=" must directly follow a long option. Optional values are not supported.'
            self._fail(reason, token.span)
        self._check_placeholder(token)
        if text.startswith("<") or text.isupper():
            return [Argument(text, token.span)]
        return [Command(text, token.span)]

    def _read_group(self, opening: _Token) -> Node:
        self._move()
        next_tokens = self._tokens[self._position : self._position + 2]
        if opening.text == "[" and [token.text for token in next_tokens] == ["options", "]"]:
            self._position += 2
            return OptionsShortcut(Span(opening.span.start, next_tokens[1].span.end))
        body = self._read_expression()
        closing = self._current()
        if closing is None or closing.text != {"(": ")", "[": "]"}[opening.text]:
            self._fail(f'"{opening.text}" is never closed.', opening.span)
        self._move()
        span = Span(opening.span.start, closing.span.end)
        if isinstance(body, Sequence) and not body.items:
            self._fail("This group is empty.", span)
        return Group(body, span) if opening.text == "(" else OptionalGroup(body, span)

    def _read_long(self, token: _Token) -> OptionRef:
        self._move()
        name, separator, value = token.text.partition("=")
        _check_spelling(name, self._source, token.span)
        if separator and not value:
            self._fail(f"The name for the value of {name} is missing.", token.span)
        if value:
            self._check_placeholder(_Token(value, token.span))
        option = self._options.get(name)
        if option is None:
            if not value:
                self._check_separate_value(token)
            option = self._introduce_option(name, value or None, token.span)
        elif separator and not option.takes_value:
            self._fail_with_definition(f"{name} does not take a value", option, token.span)
        end = token.span.end
        if option.takes_value and not separator:
            end = self._read_value(name, option, token.span)
        return OptionRef(name, option.key, Span(token.span.start, end))

    def _read_shorts(self, token: _Token) -> list[Node]:
        self._move()
        references: list[Node] = []
        start = token.span.start
        for position in range(1, len(token.text)):
            name = f"-{token.text[position]}"
            remainder = token.text[position + 1 :]
            end = token.span.start + position + 1
            _check_spelling(name, self._source, token.span)
            option = self._options.get(name)
            if option is None:
                if remainder.startswith("="):
                    reason = f"Declare {name} in a separate line to use it with a value."
                    self._fail(reason, token.span)
                if len(token.text) == 2:
                    self._check_separate_value(token)
                option = self._introduce_option(name, None, Span(start, end))
            elif option.takes_value:
                end = token.span.end
                if remainder == "=":
                    self._fail(f"The name for the value of {name} is missing.", token.span)
                if remainder:
                    self._check_placeholder(_Token(remainder.lstrip("="), token.span))
                else:
                    end = self._read_value(name, option, token.span)
                references.append(OptionRef(name, option.key, Span(start, end)))
                break
            elif remainder.startswith("="):
                self._fail_with_definition(f"{name} does not take a value", option, token.span)
            references.append(OptionRef(name, option.key, Span(start, end)))
            start = end
        return references

    def _read_value(self, name: str, option: OptionSpec, span: Span) -> int:
        token = self._current()
        if token is None or not token.is_word or token.text.startswith("-"):
            self._fail_with_definition(f"{name} requires a value", option, span)
        self._check_placeholder(token)
        self._move()
        return token.span.end

    def _check_separate_value(self, option: _Token) -> None:
        """
        docopt also reads a continuation line which starts with an option as declaration, so the
        next word would be the option's value.
        """
        line_start = self._source.rfind("\n", 0, option.span.start) + 1
        value = self._current()
        declaration = re.compile(r" *-(?:(?!  )[^\n])*").match(self._source, line_start)
        if declaration is None or value is None or value.span.start >= declaration.end():
            return
        if value.is_word and not value.text.startswith("-"):
            reason = f"It is unclear if {value.text} is the value of {option.text}. Declare {option.text} in a separate line below the usage section."  # noqa: E501 (line too long)
            self._fail(reason, option.span)

    def _introduce_option(self, name: str, metavar: Optional[str], span: Span) -> OptionSpec:
        option = OptionSpec(
            key=name,
            spellings=(name,),
            takes_value=metavar is not None,
            metavar=metavar,
            default=None,
            description="",
            span=span,
        )
        self._options.add(option)
        return option

    def _check_placeholder(self, token: _Token) -> None:
        if token.text.startswith("<") != token.text.endswith(">"):
            reason = f'"{token.text}" is incomplete. Names in angle brackets must not contain spaces, "|" or other brackets.'  # noqa: E501 (line too long)
            self._fail(reason, token.span)

    def _fail_with_definition(self, problem: str, option: OptionSpec, span: Span) -> NoReturn:
        position = describe_position(self._source, option.span)
        self._fail(f"{problem} according to its definition at {position}.", span)

    def _fail(self, reason: str, span: Span) -> NoReturn:
        raise SpecError(reason, self._source, span)

    def _current(self) -> Optional[_Token]:
        return self._tokens[self._position] if self._position < len(self._tokens) else None

    def _move(self) -> None:
        self._position += 1
