import argparse
import re
from collections.abc import Mapping
from keyword import iskeyword
from typing import Optional, TypeVar, Union

from docargparse._errors import SpecError, describe_position
from docargparse._plan import Field, FieldKind, ParserPlan


__all__ = ["Value", "attribute_names", "complete_values", "update_namespace"]

Value = Union[bool, str, list[str], None]
_N = TypeVar("_N")


def complete_values(
    plan: ParserPlan, command: Optional[str], explicit: Mapping[str, Value]
) -> dict[str, Value]:
    return {field.key: _value(field, command, explicit.get(field.key)) for field in plan.fields}


def _value(field: Field, command: Optional[str], value: Value) -> Value:
    if field.kind is FieldKind.COMMAND:
        return field.key == command
    if field.kind is FieldKind.FLAG:
        return bool(value)
    if field.kind is FieldKind.POSITIONAL_LIST:
        if isinstance(value, list):
            return list(value)
        return [value] if isinstance(value, str) else []
    return field.default if value is None else value


def attribute_names(plan: ParserPlan, source: str) -> dict[str, str]:
    names: dict[str, str] = {}
    used: dict[str, Field] = {}
    for field in plan.fields:
        if field.kind is FieldKind.COMMAND:
            continue
        name = re.sub(r"^-+|[<>]", "", field.key).lower().replace("-", "_")
        if iskeyword(name):
            name += "_"
        if not name.isidentifier() or hasattr(argparse.Namespace, name):
            reason = f"{field.key} can not be used as attribute name."
            raise SpecError(reason, source, field.span)
        if name == "command" and plan.commands:
            reason = (
                f'{field.key} conflicts with "args.command" which contains the selected command.'
            )
            raise SpecError(reason, source, field.span)
        if name in used:
            other = used[name]
            position = describe_position(source, other.span)
            reason = (
                f'{field.key} and {other.key} at {position} would both be stored as "args.{name}".'
            )
            raise SpecError(reason, source, field.span)
        names[field.key] = name
        used[name] = field
    return names


def update_namespace(
    namespace: _N, names: Mapping[str, str], values: Mapping[str, Value], command: Optional[str]
) -> _N:
    for key, name in names.items():
        setattr(namespace, name, values[key])
    if command is not None:
        setattr(namespace, "command", command)
    return namespace
