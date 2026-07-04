# Claude Code integration (example, not officially maintained)

This is a `PostToolUse` hook that runs NanoCompress automatically on every
tool call, so you don't call `compress()` yourself.

## Setup

1. Copy `hook.py` somewhere stable, or leave it inside this cloned repo.
2. Add the hook to your project's `.claude/settings.json` (or your global
   `~/.claude/settings.json`), using `settings.json` in this folder as a
   template. Update the path to point at wherever `hook.py` actually lives
   on your machine.
3. Restart Claude Code (hook config is loaded at session start).

## What it does

- Runs after every tool call.
- Skips anything under 500 characters (not worth compressing).
- Skips anything NanoCompress can't confidently compress (invalid Python,
  malformed JSON) rather than risk altering it.
- Only replaces the tool's output if the reduction is at least 5% — otherwise
  it passes through untouched.
- Prints a short `additionalContext` note so you can see it's working:
  `[NanoCompress] reduced tool output by 97.0% (15674 -> 470 chars)`

## Known caveats — please read before relying on this

- **Version dependency**: rewriting tool output via `hookSpecificOutput.updatedToolOutput`
  for *all* tool types (not just MCP tools) requires a sufficiently recent
  Claude Code version. On older versions the hook will run without error,
  but Claude Code may ignore the rewrite and use the original output anyway.
- **Field-naming ambiguity**: Claude Code's own docs have an
  [open, acknowledged inconsistency](https://github.com/anthropics/claude-code/issues/19115)
  between `tool_output` and `tool_response` across doc versions. This hook
  checks both field names and a few common nested keys, but if your version
  uses a different shape entirely, the hook will simply no-op (see "fails
  safe" below) rather than error.
- **Not verified against a live Claude Code session** by the NanoCompress
  maintainers — only tested by feeding it the JSON shapes documented publicly.
  If it doesn't visibly compress anything in your setup, check the
  `additionalContext` output is appearing at all; if not, your version's
  field names likely differ from what's handled here — please open an issue
  with your Claude Code version and the actual JSON shape from
  `claude --debug`.

## Fails safe by design

Any error, unexpected input shape, or missing field causes the hook to exit
quietly with no output — it will never crash your session, block a tool
call, or corrupt tool output. Worst case, it's a no-op.
