import argparse
import sys
from collections.abc import Iterable, Mapping, Sequence
from typing import Any, NoReturn, Optional, TypeVar, overload

from docargparse._argv import (
    Arguments,
    ArgvError,
    Dialect,
    OptionTable,
    protect,
    read_argv,
    unprotect,
)
from docargparse._completion import bash_completion
from docargparse._errors import UsageError
from docargparse._plan import Option, ParserPlan, Positional
from docargparse._result import Value, complete_values, update_namespace


__all__ = ["UsageParser", "exit_options"]

_N = TypeVar("_N")
_HELP_OPTIONS = ("-h", "--help")
_VERSION_OPTION = "--version"
_COMPLETION_OPTION = "--print-completion"
# All other destinations are keys from the docstring which are never empty.
_COMMAND_DEST = ""


def exit_options(*, help: bool, version: Optional[object], completion: bool) -> tuple[Option, ...]:
    """
    Return the options which print something and end the program.
    """
    flags = (*(_HELP_OPTIONS if help else ()), *(() if version is None else (_VERSION_OPTION,)))
    options = [Option(name, (name,), takes_value=False) for name in flags]
    if completion:
        options.append(Option(_COMPLETION_OPTION, (_COMPLETION_OPTION,), takes_value=True))
    return tuple(options)


class UsageParser(argparse.ArgumentParser):
    """
    Do not add further arguments, the docstring is the only description of the command line.
    """

    def __init__(
        self,
        plan: ParserPlan,
        dialect: Dialect,
        *,
        attribute_names: Mapping[str, str],
        options_first: bool,
        allow_abbrev: bool,
        help: bool,
        version: Optional[object],
        completion: bool,
    ) -> None:
        super().__init__(prog=plan.prog, add_help=False, allow_abbrev=False)
        self._plan = plan
        self._dialect = dialect
        self._attribute_names = attribute_names
        self._options_first = options_first
        self._allow_abbrev = allow_abbrev
        self._help = help
        self._version = version
        self._completion = completion
        self._exit_options = exit_options(help=help, version=version, completion=completion)
        self._option_table = OptionTable(plan.options, self._exit_options)
        self._add_options()
        self._add_positionals()

    @overload
    def parse_args(
        self, args: Optional[Iterable[str]] = None, namespace: None = None
    ) -> argparse.Namespace: ...

    @overload
    def parse_args(self, args: Optional[Iterable[str]], namespace: _N) -> _N: ...

    @overload
    def parse_args(self, *, namespace: _N) -> _N: ...

    def parse_args(self, args: Optional[Iterable[str]] = None, namespace: Any = None) -> Any:
        """
        A given `namespace` is only modified after all checks passed. Existing attributes neither
        satisfy required arguments nor replace defaults.
        """
        command, values = self.parse_values(args)
        if namespace is None:
            namespace = argparse.Namespace()
        return update_namespace(namespace, self._attribute_names, values, command)

    def parse_values(
        self, args: Optional[Iterable[str]] = None
    ) -> tuple[Optional[str], dict[str, Value]]:
        arguments = self._read_argv(args)
        namespace, extras = super().parse_known_args(
            self._to_argparse(arguments), argparse.Namespace()
        )
        if extras:
            # Do not print the values, these might be passwords.
            noun = "argument" if len(extras) == 1 else "arguments"
            self.error(f"{len(extras)} unexpected {noun}")
        explicit = vars(namespace)
        command = explicit.pop(_COMMAND_DEST, None)
        self._check_options(command, [option.key for option, _ in arguments.options])
        return command, complete_values(self._plan, command, explicit)

    def parse_known_args(self, args: Any = None, namespace: Any = None) -> NoReturn:
        raise NotImplementedError("Partial parsing is not supported, use parse_args().")

    def parse_intermixed_args(self, args: Any = None, namespace: Any = None) -> NoReturn:
        raise NotImplementedError("Use parse_args(), it always supports intermixed arguments.")

    def parse_known_intermixed_args(self, args: Any = None, namespace: Any = None) -> NoReturn:
        raise NotImplementedError("Partial parsing is not supported, use parse_args().")

    def format_help(self) -> str:
        return self._plan.help_text

    def format_usage(self) -> str:
        return self._plan.usage_text

    def error(self, message: str) -> NoReturn:
        self.print_usage(sys.stderr)
        print(f"{self.prog}: error: {message}", file=sys.stderr)
        raise UsageError(message, self._dialect.error_status)

    def _add_options(self) -> None:
        options = {option.key: option for option in self._plan.options}
        fields = [field for field in self._plan.fields if field.key in options]
        # The main parser handles the options before the command is known, so it has to accept the
        # options of all commands. argparse can only enforce rules which apply to the whole program,
        # the rest is done by `_check_options()`.
        branch = self._plan.branches[0] if len(self._plan.branches) == 1 else None
        grouped: set[str] = set()
        for group in branch.groups if branch else ():
            argparse_group = self.add_mutually_exclusive_group(required=group.required)
            for key in group.keys:
                _add_option(argparse_group, options[key], required=False)
            grouped.update(group.keys)
        for field in fields:
            if field.key not in grouped:
                is_required = branch is not None and field.key in branch.required
                _add_option(self, options[field.key], required=is_required)

    def _add_positionals(self) -> None:
        if not self._plan.commands:
            _add_positionals(self, self._plan.branches[0].positionals)
            return
        subparsers = self.add_subparsers(
            dest=_COMMAND_DEST,
            metavar="command",
            required=True,
            prog=self.prog,
            parser_class=_CommandParser,
        )
        for branch in self._plan.branches:
            parser = subparsers.add_parser(
                str(branch.command), main_parser=self, add_help=False, allow_abbrev=False
            )
            _add_positionals(parser, branch.positionals)

    def _read_argv(self, args: Optional[Iterable[str]]) -> Arguments:
        if isinstance(args, str):
            raise TypeError("expected a list of arguments, not a string")
        argv = sys.argv[1:] if args is None else list(args)
        try:
            arguments = read_argv(
                argv,
                self._option_table,
                self._dialect,
                options_first=self._options_first,
                allow_abbrev=self._allow_abbrev,
            )
        except ArgvError as e:
            self.error(str(e))
        self._handle_exit_options(arguments)
        if arguments.unknown_option:
            self.error(f"unknown option {arguments.unknown_option}")

        seen: set[str] = set()
        for option, _ in arguments.options:
            if option.key in seen:
                self.error(f"{option.key} must not be used more than once")
            seen.add(option.key)
        commands = self._plan.commands
        if commands and arguments.words and arguments.words[0] not in commands:
            choices = ", ".join(commands)
            self.error(f"unknown command (choose from {choices})")
        return arguments

    def _handle_exit_options(self, arguments: Arguments) -> None:
        flags = {option.key for option, _ in arguments.options if not option.takes_value}
        if self._help and not flags.isdisjoint(_HELP_OPTIONS):
            self.print_help()
            self.exit()
        if self._version is not None and _VERSION_OPTION in flags:
            sys.stdout.write(f"{self._version}\n")
            self.exit()
        shells = [value for option, value in arguments.options if option.key == _COMPLETION_OPTION]
        if self._completion and shells and shells[0] is not None:
            if shells[0] != "bash":
                self.error(f"{_COMPLETION_OPTION} only supports bash")
            sys.stdout.write(
                bash_completion(
                    self._plan,
                    self._exit_options,
                    options_first=self._options_first,
                    allow_abbrev=self._allow_abbrev,
                )
            )
            self.exit()

    def _to_argparse(self, arguments: Arguments) -> list[str]:
        """
        Put all options first because subparsers do not know the options of the main parser.
        """
        supported = {field.key for field in self._plan.fields}
        argv = []
        for option, value in arguments.options:
            if option.key not in supported:
                self.error(f"{option.key} is not allowed")
            argv.append(option.key if value is None else f"{option.key}={protect(value)}")
        return argv + [protect(word) for word in arguments.words]

    def _check_options(self, command: Optional[str], seen: Sequence[str]) -> None:
        branch = next(b for b in self._plan.branches if b.command == command)
        for key in seen:
            if key not in branch.allowed:
                self.error(f"{key} is only allowed with {_commands_with_option(self._plan, key)}")
        for key in branch.required:
            if key not in seen:
                self.error(f"{key} is required for {command}")
        for group in branch.groups:
            used = [key for key in seen if key in group.keys]
            if len(used) > 1:
                self.error(f"{used[1]} is not allowed together with {used[0]}")
            if group.required and not used:
                self.error(f"one of {', '.join(group.keys)} is required")


class _CommandParser(argparse.ArgumentParser):
    def __init__(self, *, main_parser: UsageParser, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._main_parser = main_parser

    def error(self, message: str) -> NoReturn:
        self._main_parser.error(message)


def _commands_with_option(plan: ParserPlan, key: str) -> str:
    return ", ".join(str(branch.command) for branch in plan.branches if key in branch.allowed)


def _add_option(container: Any, option: Option, *, required: bool) -> None:
    # argparse applies %-formatting to help texts.
    kwargs: dict[str, Any] = {"help": option.description.replace("%", "%%")}
    if option.takes_value:
        kwargs.update(type=unprotect, metavar=option.metavar)
    else:
        kwargs.update(action="store_true")
    container.add_argument(
        *option.spellings,
        dest=option.key,
        default=argparse.SUPPRESS,
        required=required,
        **kwargs,
    )


def _add_positionals(parser: argparse.ArgumentParser, positionals: tuple[Positional, ...]) -> None:
    for positional in positionals:
        # No SUPPRESS here: argparse would pass that marker to `type` as if it was a value.
        parser.add_argument(positional.key, nargs=positional.nargs, type=unprotect)
