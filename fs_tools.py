"""
fs_tools.py — File system utility tools for the LLM File Assistant.

Provides four tools: read_file, list_files, write_file, search_in_file.
Each function handles exceptions gracefully and never raises uncaught errors.
"""

import os
import datetime
from pathlib import Path
from typing import Optional


# ---------------------------------------------------------------------------
# read_file
# ---------------------------------------------------------------------------

def read_file(filepath: str) -> dict:
    """
    Read the contents of a .txt, .pdf, or .docx file.

    Args:
        filepath: Absolute or relative path to the file.

    Returns:
        {
            "success": bool,
            "content": str,
            "metadata": {
                "filename": str,
                "size_bytes": int,
                "modified": str,   # ISO-8601
                "extension": str,
            },
            "error": str | None,
        }
    """
    result: dict = {
        "success": False,
        "content": "",
        "metadata": {},
        "error": None,
    }

    try:
        path = Path(filepath)

        if not path.exists():
            result["error"] = f"File not found: {filepath}"
            return result

        if not path.is_file():
            result["error"] = f"Path is not a file: {filepath}"
            return result

        stat = path.stat()
        ext = path.suffix.lower()

        result["metadata"] = {
            "filename": path.name,
            "size_bytes": stat.st_size,
            "modified": datetime.datetime.fromtimestamp(stat.st_mtime).isoformat(),
            "extension": ext,
        }

        # --- dispatch by extension ---
        if ext == ".txt":
            result["content"] = path.read_text(encoding="utf-8", errors="replace")
            result["success"] = True

        elif ext == ".pdf":
            content = _read_pdf(path)
            result["content"] = content
            result["success"] = True

        elif ext == ".docx":
            content = _read_docx(path)
            result["content"] = content
            result["success"] = True

        else:
            # Attempt plain-text fallback for unknown extensions
            try:
                result["content"] = path.read_text(encoding="utf-8", errors="replace")
                result["success"] = True
            except Exception as exc:
                result["error"] = f"Unsupported file extension '{ext}': {exc}"

    except Exception as exc:
        result["error"] = str(exc)

    return result


def _read_pdf(path: Path) -> str:
    """Extract text from a PDF using pdfplumber (preferred) or pypdf as fallback."""
    try:
        import pdfplumber
        pages: list[str] = []
        with pdfplumber.open(path) as pdf:
            for page in pdf.pages:
                text = page.extract_text() or ""
                pages.append(text)
        return "\n".join(pages)
    except ImportError:
        pass  # fall through to pypdf

    try:
        from pypdf import PdfReader
        reader = PdfReader(str(path))
        return "\n".join(
            page.extract_text() or "" for page in reader.pages
        )
    except ImportError:
        # Last resort: read as raw text (works for text-based "fake" PDFs)
        return path.read_text(encoding="utf-8", errors="replace")


def _read_docx(path: Path) -> str:
    """Extract text from a .docx file using python-docx."""
    try:
        from docx import Document
        doc = Document(str(path))
        return "\n".join(para.text for para in doc.paragraphs)
    except ImportError:
        return path.read_text(encoding="utf-8", errors="replace")


# ---------------------------------------------------------------------------
# list_files
# ---------------------------------------------------------------------------

def list_files(directory: str, extension: Optional[str] = None) -> list[dict]:
    """
    List files in a directory, with an optional extension filter.

    Args:
        directory: Path to the directory to list.
        extension:  Optional extension filter, e.g. ".pdf" or "pdf".
                    Pass None to list all files.

    Returns:
        List of dicts, each with:
            {
                "name": str,
                "path": str,
                "size_bytes": int,
                "modified": str,   # ISO-8601
            }
        Returns an empty list on error (errors are silently swallowed to keep
        the tool safe for the LLM).
    """
    files: list[dict] = []

    try:
        dir_path = Path(directory)

        if not dir_path.exists():
            return files

        if not dir_path.is_dir():
            return files

        # Normalise the extension filter
        if extension is not None:
            if not extension.startswith("."):
                extension = "." + extension
            extension = extension.lower()

        for entry in dir_path.iterdir():
            if not entry.is_file():
                continue

            if extension is not None and entry.suffix.lower() != extension:
                continue

            stat = entry.stat()
            files.append(
                {
                    "name": entry.name,
                    "path": str(entry.resolve()),
                    "size_bytes": stat.st_size,
                    "modified": datetime.datetime.fromtimestamp(
                        stat.st_mtime
                    ).isoformat(),
                }
            )

    except Exception:
        pass  # return whatever we collected so far

    return files


# ---------------------------------------------------------------------------
# write_file
# ---------------------------------------------------------------------------

def write_file(filepath: str, content: str) -> dict:
    """
    Write text content to a file, creating parent directories as needed.

    Args:
        filepath: Destination path (relative or absolute).
        content:  Text content to write.

    Returns:
        {
            "success": bool,
            "filepath": str,
            "bytes_written": int,
            "error": str | None,
        }
    """
    result: dict = {
        "success": False,
        "filepath": filepath,
        "bytes_written": 0,
        "error": None,
    }

    try:
        path = Path(filepath)
        path.parent.mkdir(parents=True, exist_ok=True)

        encoded = content.encode("utf-8")
        path.write_bytes(encoded)

        result["success"] = True
        result["filepath"] = str(path.resolve())
        result["bytes_written"] = len(encoded)

    except Exception as exc:
        result["error"] = str(exc)

    return result


# ---------------------------------------------------------------------------
# search_in_file
# ---------------------------------------------------------------------------

def search_in_file(filepath: str, keyword: str) -> dict:
    """
    Case-insensitive keyword search inside a file.

    Each match includes 40 characters of context on either side.

    Args:
        filepath: Path to the file to search.
        keyword:  Keyword or phrase to search for.

    Returns:
        {
            "success": bool,
            "keyword": str,
            "matches": [
                {
                    "line_number": int,
                    "line": str,
                    "context": str,
                }
            ],
            "total_matches": int,
            "error": str | None,
        }
    """
    CONTEXT_CHARS = 40

    result: dict = {
        "success": False,
        "keyword": keyword,
        "matches": [],
        "total_matches": 0,
        "error": None,
    }

    try:
        # Obtain raw text via read_file (handles .pdf / .docx too)
        read_result = read_file(filepath)
        if not read_result["success"]:
            result["error"] = read_result.get("error") or "Could not read file"
            return result

        text = read_result["content"]
        keyword_lower = keyword.lower()
        lines = text.splitlines()

        for line_number, line in enumerate(lines, start=1):
            line_lower = line.lower()
            search_start = 0

            while True:
                idx = line_lower.find(keyword_lower, search_start)
                if idx == -1:
                    break

                # Build context snippet from the raw line
                context_start = max(0, idx - CONTEXT_CHARS)
                context_end = min(len(line), idx + len(keyword) + CONTEXT_CHARS)
                context = line[context_start:context_end]

                result["matches"].append(
                    {
                        "line_number": line_number,
                        "line": line.strip(),
                        "context": context,
                    }
                )

                search_start = idx + len(keyword_lower)  # advance past this match

        result["total_matches"] = len(result["matches"])
        result["success"] = True

    except Exception as exc:
        result["error"] = str(exc)

    return result
