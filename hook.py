#!/usr/bin/env python3
"""
NanoCompress hook for Claude Code (PostToolUse).

Reads the PostToolUse JSON payload from stdin, compresses the tool's
output with NanoCompress, and returns it via hookSpecificOutput.updatedToolOutput
so Claude sees the compressed version instead of the raw one.

Version note: `updatedToolOutput` being honored for *all* tools (not just
MCP tools) was only extended to all tools in a specific recent Claude Code
version. On older versions this hook will run harmlessly but Claude Code
may ignore the rewrite. Field naming for the tool's result has also been
inconsistent across doc versions (`tool_output` vs `tool_response`) — see
https://github.com/anthropics/claude-code/issues/19115 — so this script
checks both.

Fails safe: any error, missing field, or unexpected shape results in the
hook exiting quietly with no output, so it can never break your session,
corrupt tool output, or block Claude — worst case it's a no-op.
"""

import json
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/../..")

try:
    from nanocompress import compress
except ImportError:
    # NanoCompress isn't importable from here — fail silently rather than
    # break the user's Claude Code session.
    sys.exit(0)


def extract_output_text(payload: dict):
    """Try the known field names/shapes for the tool's result. Returns
    (text, was_dict) or (None, None) if nothing recognizable was found."""
    for field in ("tool_output", "tool_response"):
        value = payload.get(field)
        if value is None:
            continue
        if isinstance(value, str):
            return value, False
        if isinstance(value, dict):
            for key in ("output", "stdout", "content", "text"):
                if isinstance(value.get(key), str):
                    return value[key], False
            # Unknown dict shape: compress its JSON form as a whole.
            return json.dumps(value), True
    return None, None


def main():
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        sys.exit(0)

    text, was_dict = extract_output_text(payload)
    if not text or len(text) < 500:
        # Too small to bother, or nothing recognizable found — pass through.
        sys.exit(0)

    try:
        result = compress(text, kind="auto", profile="balanced")
    except Exception:
        # Never let a compression bug break the session.
        sys.exit(0)

    if result.warnings or result.stats.reduction_percent < 5:
        # Compression declined to touch it (unparseable input, or not
        # worth it) — pass through unchanged rather than risk noise.
        sys.exit(0)

    output = {
        "hookSpecificOutput": {
            "hookEventName": "PostToolUse",
            "updatedToolOutput": result.content,
            "additionalContext": (
                f"[NanoCompress] reduced tool output by "
                f"{result.stats.reduction_percent}% "
                f"({result.stats.original_chars} -> {result.stats.compressed_chars} chars)"
            ),
        }
    }
    print(json.dumps(output))
    sys.exit(0)


if __name__ == "__main__":
    main()
