import json
from nanocompress import compress, detect_kind

PASS = "PASS"
FAIL = "FAIL"


def check(name, condition):
    print(f"[{PASS if condition else FAIL}] {name}")
    return condition


results = []

# --- Edge case: '#' inside a string must NOT be treated as a comment ---
src1 = '''
url = "http://example.com#fragment"
cmd = "grep -c '#' file.txt"  # this real comment should be removed
def f():
    return url
'''
r1 = compress(src1, kind="python", profile="balanced")
results.append(check(
    "'#' inside string literals preserved",
    'http://example.com#fragment' in r1.content and "grep -c '#' file.txt" in r1.content
))
results.append(check(
    "real trailing comment removed",
    "this real comment should be removed" not in r1.content
))

# --- Edge case: triple-quoted string assigned to a variable is NOT a docstring ---
src2 = '''
def f():
    """This is a real docstring."""
    template = """
    This is just a multi-line string, not a docstring.
    It should NOT be removed.
    """
    return template
'''
r2 = compress(src2, kind="python", profile="balanced")
results.append(check(
    "real docstring removed",
    "This is a real docstring." not in r2.content
))
results.append(check(
    "non-docstring triple-quoted string preserved",
    "This is just a multi-line string" in r2.content
))

# --- Edge case: module-level docstring ---
src3 = '''"""Module docstring."""
import os
print(os.getcwd())
'''
r3 = compress(src3, kind="python", profile="balanced")
results.append(check(
    "module-level docstring removed",
    "Module docstring." not in r3.content
))
results.append(check(
    "code after module docstring preserved",
    "import os" in r3.content and "print(os.getcwd())" in r3.content
))

# --- Edge case: syntactically invalid Python falls back safely ---
src4 = "def f(:\n    this is not valid python +++ ---"
r4 = compress(src4, kind="python", profile="balanced")
results.append(check(
    "invalid python returns unchanged with warning, not corrupted",
    r4.content == src4 and len(r4.warnings) > 0
))

# --- Edge case: malformed JSON returns unchanged, not crashes ---
src5 = '{"a": 1, "b": [1,2,3'  # truncated
r5 = compress(src5, kind="json", profile="balanced")
results.append(check(
    "malformed JSON returns unchanged with warning",
    r5.content == src5 and len(r5.warnings) > 0
))

# --- Edge case: valid JSON array pruning round-trips through real parser ---
src6 = json.dumps({"items": list(range(50)), "name": "test"})
r6 = compress(src6, kind="json", profile="balanced")
parsed6 = json.loads(r6.content)  # must still be valid JSON
results.append(check(
    "pruned JSON is still valid JSON",
    isinstance(parsed6, dict)
))
results.append(check(
    "JSON array was pruned",
    "json_array_items" in r6.removed and r6.removed["json_array_items"] == 47
))

# --- Edge case: empty logs / no matches ---
src7 = "INFO: server started\nINFO: request handled\nINFO: shutting down\n"
r7 = compress(src7, kind="logs", profile="balanced")
results.append(check(
    "logs with no errors get a clear summary, not empty string",
    "stripped" in r7.content and len(r7.content) > 0
))

# --- Edge case: logs with real errors keep them ---
src8 = "INFO: ok\nERROR: disk full\nINFO: ok\nTraceback (most recent call last):\n  File x\nValueError: bad\n"
r8 = compress(src8, kind="logs", profile="balanced")
results.append(check(
    "error and traceback lines preserved",
    "disk full" in r8.content and "ValueError" in r8.content
))
results.append(check(
    "generic info lines dropped",
    r8.content.count("INFO: ok") == 0
))

# --- Auto-detection ---
results.append(check("auto-detects JSON", detect_kind('{"a": 1}') == "json"))
results.append(check("auto-detects python", detect_kind("def f():\n    pass\n") == "python"))
results.append(check("auto-detects logs/text as fallback", detect_kind("just some plain text\nmore text") == "logs"))

# --- Empty input doesn't crash ---
r9 = compress("", kind="auto")
results.append(check("empty input handled gracefully", r9.content == ""))

# --- to_dict / to_text don't crash ---
d = r8.to_dict()
t = r8.to_text()
results.append(check("to_dict produces expected keys", set(d.keys()) == {"version", "content", "kind", "profile", "stats", "removed", "warnings"}))
results.append(check("to_text produces non-empty string", isinstance(t, str) and len(t) > 0))

# --- Regression: dict key colon must not be mistaken for a def/class colon ---
src10 = '''
def f():
    config = {
        "APPLICATION_ROOT": "/",
        "SESSION_COOKIE_NAME": "session",
    }
    return config
'''
r10 = compress(src10, kind="python", profile="balanced")
results.append(check(
    "dict string values after ':' are not stripped as false docstrings",
    '"/"' in r10.content and '"session"' in r10.content
))
import ast as _ast
results.append(check(
    "regression case still parses as valid AST",
    bool(_ast.parse(r10.content))
))
results.append(check(
    "regression case still compiles (compile-validity, not just AST-validity)",
    bool(compile(r10.content, "<compressed>", "exec"))
))



print()
print(f"{sum(results)}/{len(results)} checks passed")
if not all(results):
    raise SystemExit(1)

