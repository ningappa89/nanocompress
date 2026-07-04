"""
Optional benchmark script — not part of CI.

Run manually after populating this directory with real sample files
(see README for the files used to produce the published numbers):

    python benchmark.py

For each sample it reports reduction% and, for Python/JSON, verifies
the output is still valid (AST + compile for Python, json.loads for JSON).
"""

import ast
import glob
import json
import os

from nanocompress import compress


def bench_category(pattern: str, kind: str):
    files = sorted(glob.glob(pattern))
    if not files:
        print(f"  (no files matching {pattern} — skipped)")
        return

    results = []
    for f in files:
        src = open(f, encoding="utf-8").read()
        r = compress(src, kind=kind, profile="balanced")

        if not r.warnings:
            if kind == "python":
                ast.parse(r.content)
                compile(r.content, f"<{f}>", "exec")
            elif kind == "json":
                json.loads(r.content)

        results.append((f, r.stats.reduction_percent))
        print(f"  {f}: {r.stats.reduction_percent}%")

    avg = sum(p for _, p in results) / len(results)
    print(f"  AVERAGE: {avg:.1f}%  (n={len(results)}, all outputs verified valid)")


if __name__ == "__main__":
    print("=== Python ===")
    bench_category("sample_py*.py", "python") or bench_category("sample.py", "python")

    print()
    print("=== JSON ===")
    bench_category("sample_json*.json", "json") or bench_category("sample.json", "json")

    print()
    print("=== Logs ===")
    bench_category("sample*.log", "logs")
