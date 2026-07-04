"""
Manual usage example — no integration, no hooks, no MCP.

If you're writing your own script or agent that calls an LLM API directly,
this is the simplest way to use NanoCompress: call compress() yourself
right before sending tool output to the model.
"""

from nanocompress import compress


def run_tool_and_get_output() -> str:
    """Stand-in for whatever actually produces your tool output —
    a subprocess call, an HTTP request, reading a log file, etc."""
    return "\n".join(f"INFO: step {i}" for i in range(200)) + "\nERROR: something failed"


if __name__ == "__main__":
    raw_output = run_tool_and_get_output()

    result = compress(raw_output)  # kind="auto" detects logs/json/python

    print(f"Original: {result.stats.original_chars} chars")
    print(f"Compressed: {result.stats.compressed_chars} chars "
          f"({result.stats.reduction_percent}% smaller)")
    print()
    print("--- what you'd actually send to the LLM ---")
    print(result.content)

    # In a real integration this would instead be:
    #
    #   messages.append({"role": "user", "content": result.content})
    #   response = client.messages.create(..., messages=messages)
