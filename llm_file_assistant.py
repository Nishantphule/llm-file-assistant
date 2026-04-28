"""
llm_file_assistant.py — Agentic file assistant powered by OpenRouter (OpenAI-compatible API).

The assistant is given four file-system tools (read_file, list_files,
write_file, search_in_file) and autonomously decides which tools to call
to fulfil a natural-language query.
"""

import json
import os
import sys
import time
from pathlib import Path
from typing import Any

# Ensure Unicode characters print safely on all terminals (e.g. Windows cp1252)
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from openai import APIError, OpenAI, RateLimitError

from fs_tools import list_files, read_file, search_in_file, write_file

# ---------------------------------------------------------------------------
# Tool definitions (OpenAI function-calling format)
# ---------------------------------------------------------------------------

TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": (
                "Read the full text content of a file. "
                "Supports .txt, .pdf, and .docx formats. "
                "Returns the content and metadata (filename, size, modified date, extension)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "filepath": {
                        "type": "string",
                        "description": "Absolute or relative path to the file to read.",
                    }
                },
                "required": ["filepath"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_files",
            "description": (
                "List all files inside a directory. "
                "Optionally filter by file extension (e.g. '.pdf', '.txt'). "
                "Returns a list of file info objects with name, path, size, and modified date."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "directory": {
                        "type": "string",
                        "description": "Path to the directory to list.",
                    },
                    "extension": {
                        "type": "string",
                        "description": (
                            "Optional file extension filter (e.g. '.pdf'). "
                            "Omit to list all files."
                        ),
                    },
                },
                "required": ["directory"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": (
                "Write text content to a file at the specified path. "
                "Creates parent directories automatically if they do not exist. "
                "Returns a success flag and the number of bytes written."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "filepath": {
                        "type": "string",
                        "description": "Destination file path (relative or absolute).",
                    },
                    "content": {
                        "type": "string",
                        "description": "Text content to write to the file.",
                    },
                },
                "required": ["filepath", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_in_file",
            "description": (
                "Search for a keyword inside a file (case-insensitive). "
                "Returns all matching lines with their line numbers and 40-character context "
                "snippets on each side of the match."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "filepath": {
                        "type": "string",
                        "description": "Path to the file to search in.",
                    },
                    "keyword": {
                        "type": "string",
                        "description": "Keyword or phrase to search for (case-insensitive).",
                    },
                },
                "required": ["filepath", "keyword"],
            },
        },
    },
]

# ---------------------------------------------------------------------------
# Tool dispatcher
# ---------------------------------------------------------------------------


def _dispatch_tool(tool_name: str, tool_input: dict[str, Any]) -> Any:
    """
    Call the appropriate fs_tools function and return its result.
    Returns a JSON-serialisable value.
    """
    if tool_name == "read_file":
        return read_file(**tool_input)

    if tool_name == "list_files":
        return list_files(**tool_input)

    if tool_name == "write_file":
        return write_file(**tool_input)

    if tool_name == "search_in_file":
        return search_in_file(**tool_input)

    return {"error": f"Unknown tool: {tool_name}"}


def _call_with_retry(fn, retries: int = 3, base_delay: float = 20.0):
    """
    Call fn(), retrying on transient errors (429, 503) with linear backoff.
    Raises immediately on permanent errors (401, 403, 404).
    """
    for attempt in range(1, retries + 1):
        try:
            return fn()
        except RateLimitError as exc:
            if attempt < retries:
                delay = base_delay * attempt
                print(
                    f"\n[Retry {attempt}/{retries - 1}] Rate limited, "
                    f"waiting {delay:.0f}s before retry...",
                    file=sys.stderr,
                )
                time.sleep(delay)
            else:
                raise
        except APIError as exc:
            err_str = str(exc)
            is_transient = "503" in err_str or "unavailable" in err_str.lower()
            if is_transient and attempt < retries:
                delay = base_delay * attempt
                print(
                    f"\n[Retry {attempt}/{retries - 1}] Server error, "
                    f"waiting {delay:.0f}s before retry...",
                    file=sys.stderr,
                )
                time.sleep(delay)
            else:
                raise


def _handle_api_error(exc: APIError) -> None:
    """Print a user-friendly message for common OpenRouter/OpenAI API errors."""
    err_str = str(exc)
    if isinstance(exc, RateLimitError) or "429" in err_str:
        print(
            "\nERROR: Rate limit reached (429). "
            "Free-tier quota may be exhausted. Wait a moment and retry.",
            file=sys.stderr,
        )
    elif "401" in err_str or "403" in err_str:
        print(
            "\nERROR: API key rejected (401/403). "
            "Verify OPENROUTER_API_KEY is correct at https://openrouter.ai/keys",
            file=sys.stderr,
        )
    elif "503" in err_str or "unavailable" in err_str.lower():
        print(
            "\nERROR: Model temporarily unavailable (503). Please try again shortly.",
            file=sys.stderr,
        )
    else:
        print(f"\nERROR: API error: {exc}", file=sys.stderr)


# ---------------------------------------------------------------------------
# Agentic loop
# ---------------------------------------------------------------------------

MODEL = "openai/gpt-oss-120b:free"

SYSTEM_PROMPT = (
    "You are a helpful file assistant. You have access to four tools that let "
    "you interact with the local file system: read_file, list_files, write_file, "
    "and search_in_file.\n\n"
    "When answering questions about files:\n"
    "- Always use the tools to retrieve real information rather than guessing.\n"
    "- When listing files, use the actual directory path provided by the user.\n"
    "- When searching for keywords, search each file individually.\n"
    "- Provide clear, concise answers citing the specific file names and content you found."
)


def run_agent(user_query: str) -> None:
    """
    Run the agentic loop for a single user query.

    1. Send the query and tool definitions to the model via OpenRouter.
    2. If the model requests tool calls, dispatch them and feed results back.
    3. Repeat until the model returns a final text-only response.
    4. Print the final answer.

    Args:
        user_query: Natural-language question or instruction from the user.
    """
    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        print(
            "ERROR: OPENROUTER_API_KEY environment variable is not set.\n"
            "Set it before running (PowerShell): $env:OPENROUTER_API_KEY = 'sk-or-v1-...'",
            file=sys.stderr,
        )
        return

    client = OpenAI(
        base_url="https://openrouter.ai/api/v1",
        api_key=api_key,
    )

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_query},
    ]

    print(f"\n{'=' * 60}")
    print(f"Query: {user_query}")
    print("=" * 60)

    max_iterations = 20

    for _ in range(max_iterations):
        try:
            response = _call_with_retry(
                lambda: client.chat.completions.create(
                    model=MODEL,
                    messages=messages,
                    tools=TOOLS,
                    tool_choice="auto",
                )
            )
        except (APIError, RateLimitError) as exc:
            _handle_api_error(exc)
            return

        message = response.choices[0].message

        # Append the assistant turn to the conversation history
        assistant_msg: dict[str, Any] = {
            "role": "assistant",
            "content": message.content or "",
        }
        if message.tool_calls:
            assistant_msg["tool_calls"] = [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {
                        "name": tc.function.name,
                        "arguments": tc.function.arguments,
                    },
                }
                for tc in message.tool_calls
            ]
        messages.append(assistant_msg)

        # No tool calls → we have the final answer
        if not message.tool_calls:
            print("\nAssistant:", (message.content or "").strip())
            return

        # Show any reasoning/text the model emitted alongside tool calls
        if message.content:
            print("\n[Thinking]:", message.content)

        # --- Execute each tool call and append results ---
        for tc in message.tool_calls:
            tool_name = tc.function.name
            try:
                tool_input = json.loads(tc.function.arguments)
            except json.JSONDecodeError:
                tool_input = {}

            print(f"\n[Tool call] {tool_name}({json.dumps(tool_input, indent=2)})")

            result = _dispatch_tool(tool_name, tool_input)

            print(f"[Tool result] {json.dumps(result, indent=2, default=str)[:500]}...")

            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": json.dumps(result, default=str),
                }
            )

    print("\n[Warning] Reached maximum iterations without a final text response.")


# ---------------------------------------------------------------------------
# Demo queries
# ---------------------------------------------------------------------------

RESUMES_DIR = str(Path(__file__).parent / "resumes")

DEMO_QUERIES: list[str] = [
    f"List all resume files in the '{RESUMES_DIR}' folder.",
    f"Search through all files in '{RESUMES_DIR}' and tell me which resumes mention Python.",
    (
        f"Read the file '{Path(RESUMES_DIR) / 'resume_john_doe.txt'}' and write a one-paragraph "
        f"summary of John Doe's career to '{Path(RESUMES_DIR) / 'summary_john_doe.txt'}'."
    ),
]


if __name__ == "__main__":
    for i, query in enumerate(DEMO_QUERIES):
        run_agent(query)
        print()
        if i < len(DEMO_QUERIES) - 1:
            time.sleep(5)
