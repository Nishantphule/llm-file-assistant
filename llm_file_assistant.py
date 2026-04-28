"""
llm_file_assistant.py — Agentic file assistant powered by OpenRouter (OpenAI-compatible API).

The assistant is given four file-system tools (read_file, list_files,
write_file, search_in_file) and autonomously decides which tools to call
to fulfil a natural-language query.
"""

import io
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

from openai import APIError, OpenAI, RateLimitError
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.rule import Rule
from rich.syntax import Syntax

from fs_tools import list_files, read_file, search_in_file, write_file

# ---------------------------------------------------------------------------
# Wrap stdout with UTF-8 so emojis and Unicode work on Windows cp1252 terminals
# ---------------------------------------------------------------------------

if hasattr(sys.stdout, "buffer"):
    sys.stdout = io.TextIOWrapper(
        sys.stdout.buffer, encoding="utf-8", errors="replace", line_buffering=True
    )

# ---------------------------------------------------------------------------
# Rich console
# ---------------------------------------------------------------------------

console = Console(highlight=False, legacy_windows=False)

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
    """Call the appropriate fs_tools function and return its result."""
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
    """Call fn(), retrying on transient errors (429, 503) with linear backoff."""
    for attempt in range(1, retries + 1):
        try:
            return fn()
        except RateLimitError as exc:
            if attempt < retries:
                delay = base_delay * attempt
                console.print(
                    f"\n  [bold yellow]⚠  Rate limited.[/] "
                    f"Retrying in [cyan]{delay:.0f}s[/] "
                    f"[dim](attempt {attempt}/{retries - 1})[/]"
                )
                time.sleep(delay)
            else:
                raise
        except APIError as exc:
            err_str = str(exc)
            is_transient = "503" in err_str or "unavailable" in err_str.lower()
            if is_transient and attempt < retries:
                delay = base_delay * attempt
                console.print(
                    f"\n  [bold yellow]⚠  Server error.[/] "
                    f"Retrying in [cyan]{delay:.0f}s[/] "
                    f"[dim](attempt {attempt}/{retries - 1})[/]"
                )
                time.sleep(delay)
            else:
                raise


def _handle_api_error(exc: APIError) -> None:
    """Print a styled error panel for common API errors."""
    err_str = str(exc)
    if isinstance(exc, RateLimitError) or "429" in err_str:
        msg = (
            "[bold]Rate limit reached (429).[/]\n"
            "Free-tier quota may be exhausted. Wait a moment and retry.\n"
            "[dim]https://openrouter.ai/keys[/]"
        )
    elif "401" in err_str or "403" in err_str:
        msg = (
            "[bold]API key rejected (401/403).[/]\n"
            "Verify [cyan]OPENROUTER_API_KEY[/] is correct.\n"
            "[dim]https://openrouter.ai/keys[/]"
        )
    elif "503" in err_str or "unavailable" in err_str.lower():
        msg = "[bold]Model temporarily unavailable (503).[/]\nPlease try again shortly."
    else:
        msg = f"[bold]API error:[/]\n{exc}"
    console.print(Panel(msg, title="[bold red]✗  Error[/]", border_style="red", padding=(0, 1)))


# ---------------------------------------------------------------------------
# Agentic loop
# ---------------------------------------------------------------------------

MODEL = "openai/gpt-oss-120b:free"

RESUMES_DIR = str(Path(__file__).parent / "resumes")

SYSTEM_PROMPT = (
    "You are a helpful file assistant. You have access to four tools that let "
    "you interact with the local file system: read_file, list_files, write_file, "
    "and search_in_file.\n\n"
    f"The resume files you should work with are stored in: {RESUMES_DIR}\n"
    "Unless the user specifies a different location, always look for files in that directory.\n\n"
    "When answering questions about files:\n"
    "- Always use the tools to retrieve real information rather than guessing.\n"
    "- When listing or searching resumes, use the resumes directory path above.\n"
    "- When searching for keywords, search each resume file individually.\n"
    "- Provide clear, concise answers citing the specific file names and content you found."
)

# Icon map for tool names
_TOOL_ICON = {
    "read_file": "📄",
    "list_files": "📂",
    "write_file": "✏️ ",
    "search_in_file": "🔍",
}


def _tool_status(tool_name: str, tool_input: dict[str, Any]) -> str:
    """Return a compact human-readable status line for a tool call."""
    if tool_name == "list_files":
        d = Path(tool_input.get("directory", ".")).name or "."
        ext = tool_input.get("extension")
        suffix = f" ({ext} only)" if ext else ""
        return f"Listing files in {d}/{suffix}"
    if tool_name == "read_file":
        fname = Path(tool_input.get("filepath", "?")).name
        return f"Reading {fname}"
    if tool_name == "write_file":
        fname = Path(tool_input.get("filepath", "?")).name
        return f"Writing {fname}"
    if tool_name == "search_in_file":
        fname = Path(tool_input.get("filepath", "?")).name
        kw = tool_input.get("keyword", "?")
        return f'Searching {fname} for "{kw}"'
    return f"Calling {tool_name}"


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
        console.print(
            Panel(
                "[bold]OPENROUTER_API_KEY[/] is not set.\n"
                "Set it first (PowerShell):\n"
                "  [cyan]$env:OPENROUTER_API_KEY = 'sk-or-v1-...'[/]",
                title="[bold red]✗  Missing API Key[/]",
                border_style="red",
            )
        )
        return

    client = OpenAI(base_url="https://openrouter.ai/api/v1", api_key=api_key)

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_query},
    ]

    # ── Query header ──────────────────────────────────────────────────────
    console.print()
    console.print(
        Panel(
            f"[bold white]{user_query}[/]",
            title="[bold blue]>> Query[/]",
            border_style="blue",
            padding=(0, 1),
        )
    )

    max_iterations = 20

    for _ in range(max_iterations):

        # ── Call LLM with a spinner ────────────────────────────────────────
        try:
            with console.status(
                "[bold cyan]  Thinking…[/]", spinner="dots2", spinner_style="cyan"
            ):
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

        # Append assistant turn to history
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

        # ── No tool calls → final answer ───────────────────────────────────
        if not message.tool_calls:
            console.print()
            console.print(
                Panel(
                    Markdown(message.content or ""),
                    title="[bold green]>> Assistant[/]",
                    border_style="green",
                    padding=(0, 1),
                )
            )
            return

        # Show any reasoning text alongside tool calls
        if message.content:
            console.print(
                Panel(
                    message.content,
                    title="[bold cyan]💭  Thinking[/]",
                    border_style="cyan",
                    padding=(0, 1),
                )
            )

        # ── Execute tool calls ─────────────────────────────────────────────
        for tc in message.tool_calls:
            tool_name = tc.function.name
            icon = _TOOL_ICON.get(tool_name, "🔧")

            try:
                tool_input = json.loads(tc.function.arguments)
            except json.JSONDecodeError:
                tool_input = {}

            # Compact human-readable status line
            status_msg = _tool_status(tool_name, tool_input)
            console.print(f"  {icon}  [dim]{status_msg}[/]")

            result = _dispatch_tool(tool_name, tool_input)

            # Show a tiny success/failure indicator
            if isinstance(result, dict) and result.get("success") is False:
                err = result.get("error", "unknown error")
                console.print(f"     [red]✗ {err}[/]")
            elif isinstance(result, list):
                console.print(f"     [dim green]✓ {len(result)} item(s) found[/]")
            else:
                console.print(f"     [dim green]✓ done[/]")

            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": json.dumps(result, default=str),
                }
            )

    console.print(
        Panel(
            "Reached maximum iterations without a final response.",
            title="[bold yellow]⚠  Warning[/]",
            border_style="yellow",
        )
    )


# ---------------------------------------------------------------------------
# Demo queries
# ---------------------------------------------------------------------------

DEMO_QUERIES: list[str] = [
    f"List all resume files in the '{RESUMES_DIR}' folder.",
    f"Search through all files in '{RESUMES_DIR}' and tell me which resumes mention Python.",
    (
        f"Read the file '{Path(RESUMES_DIR) / 'resume_john_doe.txt'}' and write a one-paragraph "
        f"summary of John Doe's career to '{Path(RESUMES_DIR) / 'summary_john_doe.txt'}'."
    ),
]


def _print_banner() -> None:
    """Print the intro banner."""
    console.print()
    console.print(
        Panel(
            "[bold cyan]LLM File Assistant[/]\n"
            "[dim]Agentic tool-calling demo  ·  Model: [/][italic]openai/gpt-oss-120b:free[/][dim]  ·  Via OpenRouter[/]",
            border_style="cyan",
            padding=(1, 4),
            expand=False,
        )
    )


def _run_interactive() -> None:
    """Interactive REPL — type any query, press Enter to run, Ctrl-C / 'exit' to quit."""
    _print_banner()
    console.print(
        f"  [dim]Working directory: [bold white]{RESUMES_DIR}[/][/]\n"
        f"  [dim]Type your query and press [bold white]Enter[/]. "
        f"Type [bold white]exit[/] or press [bold white]Ctrl-C[/] to quit.[/]"
    )

    while True:
        console.print()
        try:
            query = console.input("[bold magenta]You >[/] ").strip()
        except (KeyboardInterrupt, EOFError):
            break

        if not query:
            continue
        if query.lower() in {"exit", "quit", "q"}:
            break

        run_agent(query)

    console.print()
    console.print(Rule("[bold cyan]Session ended[/]", style="cyan"))
    console.print()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="LLM File Assistant")
    parser.add_argument(
        "-i", "--interactive",
        action="store_true",
        help="Start an interactive prompt instead of running demo queries.",
    )
    parser.add_argument(
        "-q", "--query",
        metavar="QUERY",
        help="Run a single custom query and exit.",
    )
    args = parser.parse_args()

    if args.interactive:
        _run_interactive()

    elif args.query:
        _print_banner()
        run_agent(args.query)
        console.print()

    else:
        # ── Demo mode ─────────────────────────────────────────────────────
        _print_banner()
        console.print(
            f"  [dim]Running [bold white]{len(DEMO_QUERIES)}[/] demo queries against "
            f"[bold white]{len(list(Path(RESUMES_DIR).iterdir()))}[/] files in "
            f"[bold white]{RESUMES_DIR}[/][/]"
        )

        for i, query in enumerate(DEMO_QUERIES):
            run_agent(query)
            console.print()
            if i < len(DEMO_QUERIES) - 1:
                time.sleep(5)

        console.print(Rule("[bold cyan]Demo complete[/]", style="cyan"))
        console.print()
