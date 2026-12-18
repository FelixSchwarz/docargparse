import re
import shlex
from collections.abc import Iterable

from docargparse._argv import ArgvError, OptionTable
from docargparse._plan import Option, ParserPlan


__all__ = ["bash_completion"]

_TEMPLATE = """\
@function@() {
    local command="" expects_value="" only_words="" line=$COMP_LINE cur prefix rest word i j
    local -a candidates=() words=()
    COMPREPLY=()
    # bash also splits words at "=" and ":"
    for ((i = 0; i <= COMP_CWORD; i++)); do
        word=${COMP_WORDS[i]}
        rest=${line#"${line%%[![:space:]]*}"}
        if [[ $i == 0 || $rest != "$line" ]]; then
            words+=("$word")
        else
            words[${#words[@]}-1]+=$word
        fi
        line=${rest#"$word"}
    done
    cur=${words[${#words[@]}-1]}
    for ((i = 1; i < ${#words[@]} - 1; i++)); do
        word=${words[i]//[\\"\\'\\\\]/}
        if [[ -n $expects_value ]]; then
            expects_value=""
        elif [[ -z $only_words && $word == -- ]]; then
            only_words=1
        elif [[ -z $only_words && $word == --* ]]; then
            case $word in
                @long_value_options@) expects_value=1 ;;
            esac
        elif [[ -z $only_words && $word == -?* ]]; then
            for ((j = 1; j < ${#word}; j++)); do
                case -${word:j:1} in
                    @short_value_options@)
                        [[ -n ${word:j+1} ]] || expects_value=1
                        break
                        ;;
                esac
            done
        else
            command=${command:-$word}@options_first@
        fi
    done
    [[ -z $expects_value ]] || return 0

    if [[ -z $only_words && $cur == -* ]]; then
        case $command in
@options@
        esac
    elif [[ -z $command ]]; then
        candidates=(@commands@)
    fi
    # bash only replaces "$2" which is empty after "=" or ":"
    [[ $cur == *"$2" ]] || return 0
    prefix=${cur%"$2"}
    for word in ${candidates[@]+"${candidates[@]}"}; do
        if [[ $word == "$cur"* ]]; then
            printf -v word %q "${word#"$prefix"}"
            COMPREPLY+=("$word")
        fi
    done
}
complete -o bashdefault -o default -F @function@ @prog@
"""


def bash_completion(
    plan: ParserPlan, exit_options: Iterable[Option], *, options_first: bool, allow_abbrev: bool
) -> str:
    exit_options = tuple(exit_options)
    exit_spellings = _exit_spellings(plan, exit_options)
    cases = []
    for command in plan.commands:
        allowed = {key for b in plan.branches if b.command == command for key in b.allowed}
        cases.append((_pattern([command]), _spellings(plan, allowed) + exit_spellings))
    allowed = {key for branch in plan.branches for key in branch.allowed}
    cases.append(("*", _spellings(plan, allowed) + exit_spellings))

    value_options = _value_options(plan, OptionTable(plan.options, exit_options), allow_abbrev)
    values = {
        "function": f"_{re.sub('[^A-Za-z0-9]', _encode, plan.prog)}_completion",
        "prog": shlex.quote(plan.prog),
        "long_value_options": _pattern(name for name in value_options if name.startswith("--")),
        "short_value_options": _pattern(name for name in value_options if len(name) == 2),
        "options_first": "\n            only_words=1" if options_first else "",
        "options": "\n".join(
            f"            {pattern}) candidates=({_words(names)}) ;;" for pattern, names in cases
        ),
        "commands": _words(plan.commands),
    }
    return re.sub("@([a-z_]+)@", lambda match: values[match.group(1)], _TEMPLATE)


def _spellings(plan: ParserPlan, keys: Iterable[str]) -> list[str]:
    return [name for option in plan.options if option.key in keys for name in option.spellings]


def _exit_spellings(plan: ParserPlan, exit_options: Iterable[Option]) -> list[str]:
    declared = {name: option for option in plan.options for name in option.spellings}
    flags = [option.key for option in exit_options if not option.takes_value]
    spellings: list[str] = []
    for name in flags:
        option = declared.get(name)
        if option is None:
            spellings.append(name)
        elif option.key in flags and not option.takes_value:
            spellings.extend(option.spellings)
    return spellings


def _value_options(plan: ParserPlan, table: OptionTable, allow_abbrev: bool) -> list[str]:
    names = [name for o in plan.options if o.takes_value for name in o.spellings]
    if not allow_abbrev:
        return names
    abbreviations = {name[:end]: None for name in names for end in range(3, len(name))}
    return names + [name for name in abbreviations if _takes_value(table, name)]


def _takes_value(table: OptionTable, name: str) -> bool:
    try:
        option = table.find(name, allow_abbrev=True)
    except ArgvError:
        return False
    return option is not None and option.takes_value


def _encode(match: re.Match[str]) -> str:
    return "__" if match.group() == "_" else f"_{ord(match.group()):x}_"


def _pattern(words: Iterable[str]) -> str:
    # `shlex.quote()` is not sufficient for reserved words like "esac".
    quoted = ("'" + word.replace("'", "'\\''") + "'" for word in words)
    return "|".join(quoted) or "''"


def _words(words: Iterable[str]) -> str:
    return " ".join(shlex.quote(word) for word in dict.fromkeys(words))
