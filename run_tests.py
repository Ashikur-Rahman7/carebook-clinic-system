import ast
import os
import sys
import trace
import unittest

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
APP_DIR = os.path.join(ROOT_DIR, "app")


def count_statements(filepath: str) -> set[int]:
    with open(filepath, "r", encoding="utf-8") as fh:
        tree = ast.parse(fh.read(), filename=filepath)
    lines: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.stmt) and not isinstance(
            node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
        ):
            if (
                isinstance(node, ast.Expr)
                and isinstance(node.value, ast.Constant)
                and isinstance(node.value.value, str)
            ):
                continue
            lines.add(node.lineno)
    return lines


def main() -> int:
    tracer = trace.Trace(count=1, trace=0)

    def _run():
        suite = unittest.TestLoader().discover(os.path.join(ROOT_DIR, "tests"))
        return unittest.TextTestRunner(verbosity=2).run(suite)

    result = tracer.runfunc(_run)
    counts = tracer.results().counts

    executed: dict[str, set[int]] = {}
    for (filename, lineno), hit in counts.items():
        if hit > 0:
            executed.setdefault(os.path.normcase(os.path.abspath(filename)), set()).add(lineno)

    print("\n=== Test Coverage Summary (app/) ===")
    print(f"{'Module':<28} {'Stmts':>6} {'Hit':>6} {'Cover':>8}")
    print("-" * 52)
    tot_s = tot_h = 0
    for fname in sorted(os.listdir(APP_DIR)):
        if not fname.endswith(".py"):
            continue
        full = os.path.normcase(os.path.abspath(os.path.join(APP_DIR, fname)))
        stmts = count_statements(full)
        hits = len(stmts & executed.get(full, set()))
        tot_s += len(stmts)
        tot_h += hits
        pct = (hits / len(stmts) * 100) if stmts else 100.0
        print(f"{'app/' + fname:<28} {len(stmts):>6} {hits:>6} {pct:>7.1f}%")
    overall = (tot_h / tot_s * 100) if tot_s else 100.0
    print("-" * 52)
    print(f"{'TOTAL':<28} {tot_s:>6} {tot_h:>6} {overall:>7.1f}%")
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
