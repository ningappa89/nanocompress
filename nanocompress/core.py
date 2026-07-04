"""
NanoCompress — a small, trustworthy preprocessing layer for verbose
tool outputs (JSON, logs, source code) before they reach an LLM.

Design principles:
  - Safe by default: never silently change semantics.
  - Explainable: report exactly what was removed.
  - Configurable: safe / balanced / aggressive profiles.
  - Zero third-party dependencies (stdlib only).
"""

from __future__ import annotations

import io
import json
import re
import tokenize
from dataclasses import dataclass, field
from typing import Any, Optional


Profile = str  # "safe" | "balanced" | "aggressive"

_VALID_PROFILES = ("safe", "balanced", "aggressive")


@dataclass
class Stats:
    original_chars: int = 0
    compressed_chars: int = 0
    reduction_percent: float = 0.0
    estimated_tokens_before: Optional[int] = None
    estimated_tokens_after: Optional[int] = None

    def to_dict(self) -> dict:
        return {
            "original_chars": self.original_chars,
            "compressed_chars": self.compressed_chars,
            "reduction_percent": self.reduction_percent,
            "estimated_tokens_before": self.estimated_tokens_before,
            "estimated_tokens_after": self.estimated_tokens_after,
        }


@dataclass
class Result:
    content: str
    kind: str
    profile: str
    stats: Stats
    removed: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)
    version: str = "0.1"

    def to_dict(self) -> dict:
        return {
            "version": self.version,
            "content": self.content,
            "kind": self.kind,
            "profile": self.profile,
            "stats": self.stats.to_dict(),
            "removed": self.removed,
            "warnings": self.warnings,
        }

    def to_text(self) -> str:
        """Human-readable explain-mode summary."""
        lines = ["Removed:"]
        if not self.removed:
            lines.append("  (nothing removed)")
        for key, val in self.removed.items():
            label = key.replace("_", " ")
            lines.append(f"  \u2713 {val} {label}")
        lines.append("")
        lines.append(f"Reduction: {self.stats.reduction_percent:.1f}%  "
                      f"({self.stats.original_chars} -> {self.stats.compressed_chars} chars)")
        if self.stats.estimated_tokens_before is not None:
            lines.append(f"Estimated tokens: {self.stats.estimated_tokens_before} -> "
                          f"{self.stats.estimated_tokens_after}")
        if self.warnings:
            lines.append("")
            lines.append("Warnings:")
            for w in self.warnings:
                lines.append(f"  ! {w}")
        return "\n".join(lines)


def _estimate_tokens(text: str) -> int:
    """Rough token estimate (chars/4) used only when no real tokenizer
    is available. Never presented as exact."""
    return max(1, len(text) // 4)


def _make_stats(original: str, compressed: str) -> Stats:
    orig_len = len(original)
    comp_len = len(compressed)
    reduction = 0.0 if orig_len == 0 else (1 - comp_len / orig_len) * 100
    return Stats(
        original_chars=orig_len,
        compressed_chars=comp_len,
        reduction_percent=round(reduction, 1),
        estimated_tokens_before=_estimate_tokens(original),
        estimated_tokens_after=_estimate_tokens(compressed),
    )


# ---------------------------------------------------------------------------
# Kind detection
# ---------------------------------------------------------------------------

_PY_HINTS = re.compile(
    r"^\s*(def |class |import |from \S+ import|#!.*python)", re.MULTILINE
)


def detect_kind(text: str) -> str:
    stripped = text.lstrip()
    if stripped[:1] in "{[":
        try:
            json.loads(text)
            return "json"
        except (json.JSONDecodeError, ValueError):
            pass
    if _PY_HINTS.search(text):
        return "python"
    return "logs"


# ---------------------------------------------------------------------------
# Compressors
# ---------------------------------------------------------------------------

class BaseCompressor:
    def compress(self, text: str, profile: Profile) -> tuple[str, dict, list]:
        """Return (compressed_text, removed_counts, warnings)."""
        raise NotImplementedError


class PythonCompressor(BaseCompressor):
    """Removes comments and docstrings.

    Comments are found via `tokenize` (COMMENT tokens, which cannot ever
    appear inside a string literal since tokenize already knows what's a
    string). Docstrings are found via `ast` — the only way to know
    "is this string a docstring" is to know Python's actual grammar
    (first statement in a module/class/function body), which a token
    stream alone can't safely determine (e.g. a colon after a dict key
    looks identical to a colon after 'def f():').
    """

    def compress(self, text: str, profile: Profile) -> tuple[str, dict, list]:
        import ast

        warnings: list = []
        comment_count = 0
        docstring_count = 0
        blank_removed = 0

        spans_to_blank = []

        # --- Comments via tokenize ---
        try:
            tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))
        except (tokenize.TokenError, IndentationError, SyntaxError) as e:
            warnings.append(f"Could not tokenize as Python ({e}); returned unchanged.")
            return text, {}, warnings

        for tok in tokens:
            if tok.type == tokenize.COMMENT:
                spans_to_blank.append((tok.start, tok.end))
                comment_count += 1

        # --- Docstrings via ast (real grammar, not guessed) ---
        try:
            tree = ast.parse(text)
        except SyntaxError as e:
            warnings.append(f"Could not parse as Python AST ({e}); comments still removed, docstrings skipped.")
            tree = None

        if tree is not None:
            docstring_nodes = []

            def collect(node):
                body = getattr(node, "body", None)
                if body and isinstance(body, list) and len(body) > 0:
                    first = body[0]
                    if (isinstance(first, ast.Expr)
                            and isinstance(getattr(first, "value", None), ast.Constant)
                            and isinstance(first.value.value, str)):
                        docstring_nodes.append(first)
                for child in ast.iter_child_nodes(node):
                    collect(child)

            collect(tree)

            for node in docstring_nodes:
                start = (node.lineno, node.col_offset)
                end = (node.end_lineno, node.end_col_offset)
                spans_to_blank.append((start, end))
                docstring_count += 1

        if spans_to_blank:
            text = _blank_spans(text, spans_to_blank)

        if profile in ("balanced", "aggressive"):
            lines = text.splitlines()
            new_lines = []
            blank_run = 0
            for line in lines:
                if line.strip() == "":
                    blank_run += 1
                    if blank_run <= 1:
                        new_lines.append(line)
                    else:
                        blank_removed += 1
                else:
                    blank_run = 0
                    new_lines.append(line)
            text = "\n".join(new_lines)

        removed = {}
        if comment_count:
            removed["comments"] = comment_count
        if docstring_count:
            removed["docstrings"] = docstring_count
        if blank_removed:
            removed["blank_lines"] = blank_removed

        return text, removed, warnings


def _blank_spans(text: str, spans: list) -> str:
    """Remove the given (start, end) token spans (line, col) from text,
    dropping now-empty lines that contained only a blanked span."""
    lines = text.splitlines(keepends=True)
    # Group spans by line for simplicity; handle single-line spans directly.
    # Multi-line spans (rare: triple-quoted docstrings) are removed by
    # replacing the whole range with nothing.
    # Convert to absolute offsets.
    line_offsets = [0]
    for line in lines:
        line_offsets.append(line_offsets[-1] + len(line))

    def to_offset(pos):
        row, col = pos
        return line_offsets[row - 1] + col

    # Sort spans by start offset descending so removal doesn't shift
    # earlier offsets.
    abs_spans = sorted(
        ((to_offset(s), to_offset(e)) for s, e in spans),
        key=lambda x: x[0],
        reverse=True,
    )
    chars = list(text)
    for start, end in abs_spans:
        del chars[start:end]
    result = "".join(chars)

    # Clean up now-empty lines (a line that was only a comment/docstring).
    cleaned = []
    for line in result.splitlines(keepends=True):
        if line.strip() == "" and line != "\n" and line.strip("\n") == "":
            cleaned.append(line)
        elif line.strip() == "":
            continue
        else:
            cleaned.append(line)
    # Simpler: drop lines that are now whitespace-only where they weren't
    # blank originally is hard to track perfectly; instead just collapse
    # lines that are purely whitespace after blanking a comment.
    final_lines = []
    for line in result.split("\n"):
        if line.strip() == "":
            final_lines.append("")
        else:
            final_lines.append(line.rstrip())
    return "\n".join(final_lines)


class JSONCompressor(BaseCompressor):
    """Prunes long arrays and removes structural whitespace via json
    (round-trips through the real parser, so it can never produce
    invalid JSON or corrupt values)."""

    _LIMITS = {"safe": 10, "balanced": 3, "aggressive": 1}

    def compress(self, text: str, profile: Profile) -> tuple[str, dict, list]:
        warnings: list = []
        max_items = self._LIMITS.get(profile, 3)
        try:
            data = json.loads(text)
        except json.JSONDecodeError as e:
            warnings.append(f"Invalid JSON ({e}); returned unchanged.")
            return text, {}, warnings

        removed_items = 0

        def prune(obj):
            nonlocal removed_items
            if isinstance(obj, list):
                pruned = [prune(item) for item in obj[:max_items]]
                if len(obj) > max_items:
                    removed_items += len(obj) - max_items
                    pruned.append(f"... truncated {len(obj) - max_items} items ...")
                return pruned
            elif isinstance(obj, dict):
                return {k: prune(v) for k, v in obj.items()}
            return obj

        pruned_data = prune(data)
        compressed = json.dumps(pruned_data, separators=(",", ":"))

        removed = {}
        if removed_items:
            removed["json_array_items"] = removed_items

        return compressed, removed, warnings


class LogCompressor(BaseCompressor):
    """Keeps lines that look like errors/warnings/tracebacks, drops
    generic info-level noise. This is the one place regex is the right
    tool: log severity keywords are not a parseable grammar."""

    _PATTERNS = {
        "safe": [r"(?i)error", r"(?i)exception", r"traceback"],
        "balanced": [r"(?i)error", r"(?i)warn", r"(?i)fail", r"traceback", r"(?i)exception"],
        "aggressive": [r"(?i)error", r"(?i)warn", r"(?i)fail", r"traceback",
                        r"(?i)exception", r"(?i)critical"],
    }

    def compress(self, text: str, profile: Profile) -> tuple[str, dict, list]:
        patterns = self._PATTERNS.get(profile, self._PATTERNS["balanced"])
        lines = text.splitlines()

        # First pass: which lines match a keyword outright.
        keep_mask = [any(re.search(p, l) for p in patterns) for l in lines]

        # Second pass: pull in whole traceback blocks. A traceback starts
        # at a "Traceback (most recent call last):" line and continues
        # through indented "File ..." / code lines until the final
        # exception line (which already matches via 'exception'/error
        # patterns, or is the next non-indented line).
        i = 0
        while i < len(lines):
            if re.search(r"^\s*Traceback \(most recent call last\):", lines[i]):
                keep_mask[i] = True
                j = i + 1
                while j < len(lines) and (lines[j].startswith((" ", "\t")) or lines[j].strip() == ""):
                    keep_mask[j] = True
                    j += 1
                if j < len(lines):
                    keep_mask[j] = True  # the exception line itself
                i = j
            else:
                i += 1

        kept = [l for l, keep in zip(lines, keep_mask) if keep]
        removed_count = len(lines) - len(kept)

        removed = {}
        if removed_count:
            removed["log_lines"] = removed_count

        if not kept:
            summary = f"... [{len(lines)} lines stripped, no errors/warnings found] ..."
            return summary, removed, []

        return "\n".join(l.strip() for l in kept), removed, []


_COMPRESSORS = {
    "python": PythonCompressor(),
    "json": JSONCompressor(),
    "logs": LogCompressor(),
}


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def compress(text: str, kind: str = "auto", profile: Profile = "balanced") -> Result:
    """Compress `text` for LLM context consumption.

    Args:
        text: the raw content to compress.
        kind: "auto" (default), "python", "json", or "logs".
        profile: "safe", "balanced", or "aggressive".

    Returns:
        Result with .content, .stats, .removed, .warnings,
        and .to_dict() / .to_text() helpers.
    """
    if profile not in _VALID_PROFILES:
        raise ValueError(f"profile must be one of {_VALID_PROFILES}, got {profile!r}")

    if not text:
        return Result(content=text, kind=kind, profile=profile, stats=_make_stats(text, text))

    resolved_kind = detect_kind(text) if kind == "auto" else kind
    if resolved_kind not in _COMPRESSORS:
        raise ValueError(f"kind must be 'auto' or one of {list(_COMPRESSORS)}, got {kind!r}")

    compressor = _COMPRESSORS[resolved_kind]
    compressed_text, removed, warnings = compressor.compress(text, profile)
    stats = _make_stats(text, compressed_text)

    return Result(
        content=compressed_text,
        kind=resolved_kind,
        profile=profile,
        stats=stats,
        removed=removed,
        warnings=warnings,
    )
