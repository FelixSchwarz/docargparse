# docargparse

Build argparse parsers from docopt-style docstrings.

The docstring of your program is the only description of its command line. docargparse translates it
to an `argparse.ArgumentParser`. There are no dependencies besides the Python standard library
(Python 3.9+).

```python
"""
Copy files into an archive.

Usage:
    archive [options] <file>...

Options:
    -v, --verbose  List copied files.
    --format=FMT   Archive format [default: zip].
"""

from docargparse import build_parser


def main() -> None:
    parser = build_parser(__doc__)
    args = parser.parse_args()
    print(args.file, args.format, args.verbose)


if __name__ == "__main__":
    main()
```

`--help` prints the docstring without reformatting it. Values are strings (or lists of
strings), flags are booleans. A missing value is `None` (or an empty list) unless the option has a
default.


## Migrating from docopt

`parse_argv()` returns the same dict as docopt, so only the import and the call have to change:

```python
from docargparse import parse_argv

arguments = parse_argv(__doc__)
```

|                                 | `build_parser(doc).parse_args(argv)` | `parse_argv(doc, argv)`                           |
| ------------------------------- | ------------------------------------ | ------------------------------------------------- |
| Result                          | `argparse.Namespace`                 | dict with the names from the docstring            |
| Command                         | `args.command == "upgrade"`          | `"upgrade": True`, `False` for all other commands |
| Names                           | `args.file`, `args.dry_run`          | `"<file>"`, `"--dry-run"`                         |
| Separator `--`                  | removed                              | kept as positional argument                       |
| Exit code for invalid arguments | 2                                    | 1                                                 |

The reference is docopt 0.6.2. These are the differences for the supported patterns:

- Invalid arguments raise a `UsageError` instead of `DocoptExit`. Both are a `SystemExit`.
- docopt assumes that a flag without description takes a value if other text follows in the next
  line. docargparse only looks at the line with the option.
- Abbreviated options like `--verb` are rejected unless you use `allow_abbrev=True`.
- `-h HOST` and `--version=V` are regular options if the docstring declares them with a value, docopt
  prints the help or version.
- All spellings of an option are accepted. For `--color, --colour` docopt only knows the last one.
- Options can be indented with tabs, docopt ignores these lines.
- A horizontal rule like `-----` does not declare an option.
- `--print-completion` is available in all programs (see below).

Both functions support these parameters:

- `options_first=True`: Everything after the first positional argument is positional as well. Use
  this to pass the remaining arguments to another parser.
- `allow_abbrev=True`: Accept unique abbreviations of long options.
- `help=False`: Do not handle `-h` and `--help`.
- `version="1.0"`: `--version` prints this value.
- `completion=False`: Do not handle `--print-completion`.


## Tab completion

Each program can print a completion script for bash. Add this line to your `~/.bashrc`:

```bash
eval "$(mytool --print-completion bash)"
```

It suggests commands and the options of the selected command, for everything else bash completes
file names. The script is registered for the program name in the docstring, so the program must be
installed with that name. `--help` does not mention the option unless you add it to the docstring.


## Supported usage patterns

| Pattern                                      | Meaning                                                                 |
| -------------------------------------------- | ----------------------------------------------------------------------- |
| `<file>`, `FILE`                             | positional argument                                                     |
| `[<file>]`                                   | optional argument                                                       |
| `<file>...`, `[<file>...]`                   | list, only for the last argument                                        |
| `--all`, `--size=N`                          | option, required unless it is in brackets                               |
| `[--all --size=N]`                           | two independent optional options                                        |
| `[--all \| --size=N]`, `(--all \| --size=N)` | at most one, exactly one                                                |
| `[options]`                                  | all declared options which are not mentioned in any usage pattern       |
| `tool add <x>`, `tool list`                  | multiple usage lines which start with different commands                |
| `tool -h \| --help`                          | only shows the help (or version), requires `help=True` (or a `version`) |

Everything else raises an `UnsupportedPattern` when the parser is built, for example `[(<a> <b>)]`,
`(<src> <dst>)...`, `[<a> | <b>]`, `-v...` or nested commands. A docstring which is invalid or
ambiguous raises a `SpecError`. Both show the position in the docstring
if the problem is related to a specific one:

```text
line 2, column 10
    tool (<src> <dst>)...
         ^^^^^^^^^^^^^^^^
Only a single positional argument can be repeated.
```

Some details which are easy to get wrong:

- Declare each option in its own line and separate it from its description by at least two spaces.
- The usage section ends at the first blank line.
- `[<config>] <file>` always requires both arguments, just like in docopt.
- `[-v | --verbose]` are two different options unless you declare them as `-v, --verbose`.
- Python removes docstrings when running with `-OO`. Pass a string constant in that case.


## Testing your docstring

`build_parser()` rejects invalid docstrings but a typo can also result in a valid docstring with a
different meaning. `check_docstring()` finds common mistakes, for example declared options which are
missing in the usage, `[--size N]` instead of `[--size=N]` or `[-v | --verbose]` without a
declaration. It also raises the same errors as `build_parser()`, so one test is sufficient:

```python
from docargparse import check_docstring

import mytool


def test_docstring():
    assert check_docstring(mytool.__doc__, prog="mytool") == ()
```

`prog` is the name of the installed program. If your package declares its programs in
`[project.scripts]`, you can check all of them without repeating the names:

```python
import importlib
from importlib.metadata import distribution

import pytest

from docargparse import check_docstring

SCRIPTS = [e for e in distribution("mypackage").entry_points if e.group == "console_scripts"]


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda script: script.name)
def test_docstring(script):
    module = importlib.import_module(script.value.partition(":")[0])
    assert check_docstring(module.__doc__, prog=script.name) == ()
```

Use the parser to test specific arguments. A `UsageError` contains the error message:

```python
import pytest

from docargparse import UsageError, build_parser

import mytool


def test_json_is_only_available_for_status():
    parser = build_parser(mytool.__doc__)
    assert parser.parse_args(["--json", "status"]).json
    with pytest.raises(UsageError, match="--json is only allowed with status"):
        parser.parse_args(["--json", "upgrade"])
```


## Using the syntax tree

`parse_spec(doc)` returns the immutable syntax tree without looking at any arguments. You can use it
to generate documentation or to write your own parser. It also contains patterns
which `build_parser()` does not support.

```python
from docargparse import build_parser, parse_spec
from docargparse.ast import Command

spec = parse_spec(__doc__)
commands = [node.name for node in spec.walk() if isinstance(node, Command)]
parser = build_parser(spec)
```

Each node has a `span`: `spec.source[node.span.start:node.span.end]` is the original text.


## License

MIT. The grammar is derived from [docopt](https://github.com/docopt/docopt) 0.6.2 by Vladimir
Keleshev (MIT license, see `LICENSE.txt`).
