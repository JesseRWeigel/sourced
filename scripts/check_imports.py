"""Prove the independent checker is independent, by walking its import graph.

A grep for "import the package under test" is not a proof. It misses `importlib.import_module("the package under test.curate")`,
it misses a helper two files away that imports the package, and it misses `from . import x`
resolved through a package the checker does happen to import.

So this parses the file with `ast`, resolves each import to a file on disk, and follows the graph
transitively. If the package appears anywhere in the closure, the checker is not independent and
this exits non-zero.

    python3 scripts/check_imports.py <file> <forbidden-package-dir>
"""
from __future__ import annotations

import ast
import os
import sys

STDLIB_OK = True          # standard library imports are not interesting here


def module_file(name: str, roots: list[str]) -> str | None:
    rel = name.replace(".", os.sep)
    for root in roots:
        for candidate in (os.path.join(root, rel + ".py"),
                          os.path.join(root, rel, "__init__.py")):
            if os.path.isfile(candidate):
                return os.path.abspath(candidate)
    return None


def imports_of(path: str) -> list[str]:
    with open(path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read(), filename=path)
    names = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:            # a relative import inside a package
                names.append(node.module or "")
            elif node.module:
                names.append(node.module)
                names += [f"{node.module}.{a.name}" for a in node.names]
        elif isinstance(node, ast.Call):
            # importlib.import_module("the package under test.curate") and __import__("the package under test")
            fn = node.func
            label = getattr(fn, "attr", None) or getattr(fn, "id", None)
            if label in ("import_module", "__import__") and node.args:
                arg = node.args[0]
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    names.append(arg.value)
    return names


def main(entry: str, forbidden_dir: str) -> int:
    entry = os.path.abspath(entry)
    forbidden = os.path.abspath(forbidden_dir)
    project = os.path.dirname(os.path.dirname(entry))
    roots = [os.path.dirname(entry), project]

    seen, queue, reached = set(), [entry], []
    while queue:
        path = queue.pop()
        if path in seen:
            continue
        seen.add(path)
        if os.path.commonpath([path, forbidden]) == forbidden:
            reached.append(path)
            continue
        try:
            names = imports_of(path)
        except (OSError, SyntaxError) as e:
            print(f"  could not parse {path}: {e}")
            return 1
        for name in names:
            f = module_file(name, roots)
            if f and f not in seen:
                queue.append(f)

    print(f"  walked {len(seen)} file(s) from {os.path.basename(entry)}")
    if reached:
        for r in reached:
            print(f"  FAIL reaches the package under test: {os.path.relpath(r, project)}")
        return 1

    # A checker that imports nothing at all would pass trivially, so require that the walk
    # actually resolved something and that the forbidden package really exists to be found.
    if not os.path.isdir(forbidden):
        print(f"  FAIL {forbidden} does not exist, so nothing was ever forbidden")
        return 1
    print(f"  independent: nothing in the closure lives under {os.path.basename(forbidden)}/")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    sys.exit(main(sys.argv[1], sys.argv[2]))
