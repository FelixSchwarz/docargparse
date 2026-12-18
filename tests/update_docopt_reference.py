"""
Write the results of docopt 0.6.2 for all examples to "docopt_reference.json".

Usage:
    uv run --no-project --with docopt==0.6.2 python tests/update_docopt_reference.py
"""

import contextlib
import io
import json
from importlib.metadata import version
from pathlib import Path

import docopt  # ty: ignore[import-not-found]
from usage_examples import EXAMPLES, Example


def main() -> None:
    if version("docopt") != "0.6.2":
        raise SystemExit("This script requires docopt 0.6.2.")
    results = {
        name: {call: run_docopt(example, call) for call in example.calls}
        for name, example in EXAMPLES.items()
    }
    path = Path(__file__).with_name("docopt_reference.json")
    path.write_text(json.dumps(results, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def run_docopt(example: Example, call: str) -> object:
    with contextlib.redirect_stdout(io.StringIO()) as stdout:
        try:
            return docopt.docopt(example.doc, call.split(), options_first=example.options_first)
        except docopt.DocoptExit:
            return "error"
        except SystemExit:
            return "help" if stdout.getvalue() else "unknown"


if __name__ == "__main__":
    main()
