0.4.0b1 (2026-12-18)
--------------------

- `build_parser()` translates a docopt-style docstring to an `argparse.ArgumentParser`
- `parse_argv()` returns the same results as docopt 0.6.2 to simplify migrations
- `parse_spec()` returns the syntax tree of a docstring
- `check_docstring()` finds probable mistakes in valid docstrings
- `--print-completion bash` prints a completion script (disable with `completion=False`)
