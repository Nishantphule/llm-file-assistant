"""
llm_file_assistant.py — Agentic file assistant powered by Google Gemini.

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

from google import genai
from google.genai import types
from google.genai.errors import ClientError

from fs_tools import list_files, read_file, search_in_file, write_file

# ---------------------------------------------------------------------------
# Gemini function declarations
# ---------------------------------------------------------------------------

TOOLS = [
    types.Tool(
        function_declarations=[
            types.FunctionDeclaration(
                name="read_file",
                description=(
                    "Read the full text content of a file. "
                    "Supports .txt, .pdf, and .docx formats. "
                    "Returns the content and metadata (filename, size, modified date, extension)."
                ),
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "filepath": types.Schema(
                            type=types.Type.STRING,
                            description="Absolute or relative path to the file to read.",
                        )
                    },
                    required=["filepath"],
                ),
            ),
            types.FunctionDeclaration(
                name="list_files",
                description=(
                    "List all files inside a directory. "
                    "Optionally filter by file extension (e.g. '.pdf', '.txt'). "
                    "Returns a list of file info objects with name, path, size, and modified date."
                ),
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "directory": types.Schema(
                            type=types.Type.STRING,
                            description="Path to the directory to list.",
                        ),
                        "extension": types.Schema(
                            type=types.Type.STRING,
                            description=(
                                "Optional file extension filter (e.g. '.pdf'). "
                                "Omit to list all files."
                            ),
                        ),
                    },
                    required=["directory"],
                ),
            ),
            types.FunctionDeclaration(
                name="write_file",
                description=(
                    "Write text content to a file at the specified path. "
                    "Creates parent directories automatically if they do not exist. "
                    "Returns a success flag and the number of bytes written."
                ),
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "filepath": types.Schema(
                            type=types.Type.STRING,
                            description="Destination file path (relative or absolute).",
                        ),
                        "content": types.Schema(
                            type=types.Type.STRING,
                            description="Text content to write to the file.",
                        ),
                    },
                    required=["filepath", "content"],
                ),
            ),
            types.FunctionDeclaration(
                name="search_in_file",
                description=(
                    "Search for a keyword inside a file (case-insensitive). "
                    "Returns all matching lines with their line numbers and 40-character context "
                    "snippets on each side of the match."
                ),
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "filepath": types.Schema(
                            type=types.Type.STRING,
                            description="Path to the file to search in.",
                        ),
                        "keyword": types.Schema(
                            type=types.Type.STRING,
                            description="Keyword or phrase to search for (case-insensitive).",
                        ),
                    },
                    required=["filepath", "keyword"],
                ),
            ),
        ]
    )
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


def _handle_api_error(exc: ClientError) -> None:
    """Print a user-friendly message for common Gemini API errors."""
    err_str = str(exc)
    if "429" in err_str or "RESOURCE_EXHAUSTED" in err_str:
        print(
            "\nERROR: Gemini API rate limit reached (429 RESOURCE_EXHAUSTED).\n"
            "Free-tier quota may be exhausted. Wait a minute and retry, or check:\n"
            "  https://ai.dev/rate-limit",
            file=sys.stderr,
        )
    elif "401" in err_str or "403" in err_str or "PERMISSION_DENIED" in err_str:
        print(
            "\nERROR: API key rejected (401/403). "
            "Verify GEMINI_API_KEY is correct at https://aistudio.google.com/apikey",
            file=sys.stderr,
        )
    else:
        print(f"\nERROR: Gemini API error: {exc}", file=sys.stderr)


# ---------------------------------------------------------------------------
# Agentic loop
# ---------------------------------------------------------------------------

MODEL = "gemini-2.5-flash"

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

    1. Send the query and tool definitions to Gemini.
    2. If Gemini requests tool calls, dispatch them and feed results back.
    3. Repeat until Gemini returns a final text-only response.
    4. Print the final answer.

    Args:
        user_query: Natural-language question or instruction from the user.
    """
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        print(
            "ERROR: GEMINI_API_KEY environment variable is not set.\n"
            "Set it before running (PowerShell): $env:GEMINI_API_KEY = 'AIza...'",
            file=sys.stderr,
        )
        return

    client = genai.Client(api_key=api_key)
    chat = client.chats.create(
        model=MODEL,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            tools=TOOLS,
        ),
    )

    print(f"\n{'=' * 60}")
    print(f"Query: {user_query}")
    print("=" * 60)

    try:
        response = chat.send_message(user_query)
    except ClientError as exc:
        _handle_api_error(exc)
        return

    iteration = 0
    max_iterations = 20  # safety guard against infinite loops

    while iteration < max_iterations:
        iteration += 1

        function_calls: list[types.FunctionCall] = []
        text_parts: list[str] = []

        for part in response.candidates[0].content.parts:
            if part.function_call:
                function_calls.append(part.function_call)
            elif part.text:
                text_parts.append(part.text)

        # No tool calls — we have the final answer
        if not function_calls:
            print("\nAssistant:", "".join(text_parts).strip())
            return

        # Show any reasoning text the model emitted alongside tool calls
        if text_parts:
            print("\n[Thinking]:", " ".join(text_parts))

        # --- Execute each tool call and collect results ---
        response_parts: list[types.Part] = []

        for fc in function_calls:
            tool_name = fc.name
            tool_input = dict(fc.args)

            print(f"\n[Tool call] {tool_name}({json.dumps(tool_input, indent=2)})")

            result = _dispatch_tool(tool_name, tool_input)

            print(f"[Tool result] {json.dumps(result, indent=2, default=str)[:500]}...")

            response_parts.append(
                types.Part(
                    function_response=types.FunctionResponse(
                        name=tool_name,
                        response={"result": json.dumps(result, default=str)},
                    )
                )
            )

        # --- Feed all tool results back in a single turn ---
        try:
            response = chat.send_message(response_parts)
        except ClientError as exc:
            _handle_api_error(exc)
            return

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
            print("Waiting 30s before next query to respect rate limits...")
            time.sleep(30)
