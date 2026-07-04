# NanoCompress

**Status: experimental / alpha (v0.1.0-alpha).** Core logic is tested and benchmarked against real files, but this hasn't been used in production yet. Feedback and issues welcome.

Reduces verbose tool output before it reaches an LLM, while preserving the information developers actually need.

Zero dependencies. Under 300 lines. One MCP tool.

## When should I use this?

✓ CI / build logs
✓ pytest / test-runner output
✓ GitHub Actions logs
✓ verbose CLI output
✓ tool responses before they're added to LLM context

Not intended for:

✗ semantic summarization (nothing is rewritten, only removed)
✗ arbitrary document compression
✗ source code minification for deployment
✗ dict-heavy JSON (see benchmarks below — minimal gains today)

## The problem

Agent tool calls — running tests, hitting an API, reading a file — often return far more text than an LLM needs to act on it. A 2,000-line pytest run might contain three lines that matter. A JSON API response might repeat the same object shape 200 times. That's wasted context and wasted tokens on every turn.

## Before / after

**pytest output, 355 lines:**
```
Run pytest --tb=short -v
============================================================ test session starts ============================================================
platform linux -- Python 3.11.6, pytest-7.4.3
collected 342 items

test_models.py::test_case_0 PASSED [  0%]
test_sessions.py::test_case_1 PASSED [  0%]
... (300 more PASSED lines) ...

FAILED test_sessions.py::test_redirect_loop - AssertionError: expected 3 redirects, got 5
Traceback (most recent call last):
  File "test_sessions.py", line 142, in test_redirect_loop
    assert resp.history == 3
AssertionError: assert 5 == 3
... (40 more PASSED lines) ...
```

**After `compress(text, kind="logs")`:**
```
FAILED test_sessions.py::test_redirect_loop - AssertionError: expected 3 redirects, got 5
Traceback (most recent call last):
File "test_sessions.py", line 142, in test_redirect_loop
assert resp.history == 3
AssertionError: assert 5 == 3
WARNING: urllib3 InsecureRequestWarning: Unverified HTTPS request
ERROR test_auth.py::test_token_refresh - ConnectionError: could not reach auth server
==================== 341 passed, 1 failed, 1 error in 12.34s ====================
```
97% smaller. The failure, its full traceback, and the warning all survive.

## Why trust it

Design principles, not slogans:

- **Never modifies executable Python code.** Only comments and docstrings are removed.
- **Docstring detection uses `ast`, not regex or heuristics** — it knows the difference between `def f():` and a dict key followed by `:` because it parses real Python grammar, not guessed token patterns.
- **Output is verified to remain valid.** Every Python output in our test suite and benchmark corpus still passes `ast.parse()` and `compile()`.
- **Invalid input fails safe.** Unparseable Python or malformed JSON is returned unchanged, with a warning — never partially corrupted, never a crash.
- **JSON output is always re-validated JSON.** Pruning goes through `json.loads`/`json.dumps`, so it's structurally impossible to emit broken JSON.
- **Traceback blocks are kept intact**, not filtered line-by-line — an error and the frames that led to it stay together.

## Install

Not yet published to PyPI. Install from source:

```bash
git clone https://github.com/PLACEHOLDER_USERNAME/nanocompress.git
cd nanocompress
pip install -e .
```

*(PyPI release planned once the project has real usage feedback.)*

## Usage

```python
from nanocompress import compress

result = compress(raw_tool_output)  # kind="auto" by default

result.content   # the compressed text
result.stats     # {"original_chars": ..., "compressed_chars": ..., "reduction_percent": ..., ...}
result.removed   # {"comments": 12, "docstrings": 2, ...}
result.warnings  # [] unless something couldn't be safely processed

print(result.to_text())  # human-readable explain-mode summary
```

Options:

```python
compress(text, kind="auto")       # "auto" | "python" | "json" | "logs"
compress(text, profile="balanced") # "safe" | "balanced" | "aggressive"
```

## Examples

- [`examples/manual_use/`](examples/manual_use/) — calling `compress()` directly in your own script, no integration needed.
- [`examples/claude_code/`](examples/claude_code/) — a `PostToolUse` hook that runs NanoCompress automatically on every tool call. **Not officially maintained** — it's a working starting point with known caveats documented in its README (Claude Code's hook schema for rewriting tool output has some version- and field-naming inconsistencies; the hook is written to fail safe if anything doesn't match).

Other integrations (LangChain, OpenAI Agents SDK, etc.) aren't built yet. If you need one, open an issue — that's what decides what gets added next, not speculation about what might be popular.

## MCP

A single tool, `compress_context`, is exposed via `mcp_server.py`. No adapters, no plugin system, no configuration beyond `kind` and `profile`.

```json
{
  "text": "...",
  "kind": "auto",
  "profile": "balanced"
}
```

returns

```json
{
  "version": "0.1",
  "content": "...",
  "kind": "logs",
  "profile": "balanced",
  "stats": {"original_chars": 15674, "compressed_chars": 470, "reduction_percent": 97.0},
  "removed": {"log_lines": 347},
  "warnings": []
}
```

## Benchmarks

Measured against real, unmodified files — not synthetic best cases.

| Input | Files tested | Typical reduction | Notes |
|---|---|---|---|
| Python | requests/models.py, requests/sessions.py, flask/app.py | ~39–56% (avg 47%) | Comments/docstrings only; every output verified as valid AST and compilable |
| CI / build logs | pytest run, npm install | ~97–99% (avg 98%) | Errors, warnings, and full traceback blocks preserved |
| Dict-heavy JSON | PyPI API, npm registry API | ~0–6% | Little to prune when data lives in nested objects, not arrays |
| Array-heavy JSON | paginated list response | ~98% | Large arrays truncated with a count of what was cut |

**The honest takeaway on JSON: it's shape-dependent, not a flat number.** If your tool output is mostly long arrays of similar objects (paginated lists, search results), expect large reductions. If it's mostly nested key/value config (most REST API metadata responses), expect little — NanoCompress doesn't currently touch string values or object structure, only array length.

Logs are the strongest use case by a wide margin.

## What this is not

- Not an LLM summarizer — nothing is rewritten or paraphrased, only removed.
- Not a semantic/vector compressor.
- Not a code formatter or linter.
- Not a general-purpose compression tool (no ZIP-like byte-level compression).
- Not (yet) an optimizer for dict-heavy JSON — see benchmarks above.

## Roadmap

**v0.1** (this release): core library, MCP tool.

**Future, only if there's demonstrated demand:** additional input kinds, dict-heavy JSON optimization, community-contributed adapters for other agent frameworks.

No adapters or plugin architecture are planned speculatively. If you need one, open an issue — that's the signal we're using to prioritize.

## License

MIT
