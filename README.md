# LLM File Assistant

An agentic file assistant that combines an LLM (via OpenRouter) with local file-system tools, enabling natural-language queries over files such as resumes, documents, and PDFs.

---

## Project Structure

    llm_file_assistant/
    ├── fs_tools.py              # Four file-system tool functions
    ├── llm_file_assistant.py    # Agentic loop + demo queries
    ├── requirements.txt
    ├── README.md
    └── resumes/
        ├── resume_john_doe.txt
        ├── resume_jane_smith.txt
        ├── resume_alice_kumar.pdf
        ├── resume_bob_chen.txt
        ├── resume_priya_nair.txt
        ├── resume_carlos_lima.txt
        └── create_pdf_resume.py

---

## Setup

1. Install dependencies

        pip install -r requirements.txt

2. Get a free API key from [OpenRouter](https://openrouter.ai/keys)

3. Set your OpenRouter API key

    Windows PowerShell:

        $env:OPENROUTER_API_KEY = "sk-or-v1-..."

    Linux / macOS:

        export OPENROUTER_API_KEY=sk-or-v1-...

4. (Optional) Regenerate the real PDF resume after reportlab is installed:

        python resumes/create_pdf_resume.py

---

## Usage

Run all three demo queries back-to-back:

    python llm_file_assistant.py

Or call `run_agent` directly in your own code:

    from llm_file_assistant import run_agent
    run_agent("Which candidates have experience with Kubernetes?")

---

## How It Works

1. `llm_file_assistant.py` sends the user query plus four tool definitions to the model (`openai/gpt-oss-120b:free`) via the OpenRouter API.
2. The model decides which tools to call: `list_files`, `read_file`, `search_in_file`, or `write_file`.
3. The agent dispatches each tool call to the corresponding function in `fs_tools.py`.
4. Results are fed back as `tool` role messages in the conversation.
5. The agentic loop repeats until the model returns a final text-only response.

---

## Example Output

### Query 1 — List all resume files

    Query: List all resume files in the resumes folder.

    [Tool call] list_files({"directory": ".../resumes"})
    [Tool result] [
      {"name": "resume_alice_kumar.pdf",  "size_bytes": 3677},
      {"name": "resume_bob_chen.txt",     "size_bytes": 2109},
      {"name": "resume_carlos_lima.txt",  "size_bytes": 2365},
      {"name": "resume_jane_smith.txt",   "size_bytes": 2034},
      {"name": "resume_john_doe.txt",     "size_bytes": 2109},
      {"name": "resume_priya_nair.txt",   "size_bytes": 2164}
    ]

    Assistant: The resumes folder contains 6 resume files:
      1. resume_alice_kumar.pdf
      2. resume_bob_chen.txt
      3. resume_carlos_lima.txt
      4. resume_jane_smith.txt
      5. resume_john_doe.txt
      6. resume_priya_nair.txt

### Query 2 — Find resumes that mention Python

    Query: Find resumes that mention Python.

    [Tool call] list_files({"directory": ".../resumes"})
    [Tool call] search_in_file({"filepath": "...resume_john_doe.txt",    "keyword": "Python"})
    [Tool call] search_in_file({"filepath": "...resume_jane_smith.txt",  "keyword": "Python"})
    ... (one call per file)

    Assistant: The following resumes mention Python:
      - resume_alice_kumar.pdf (skills, SaaS platform, fraud detection, data migration)
      - resume_carlos_lima.txt (infrastructure tooling, automation scripts)
      - resume_jane_smith.txt  (ML workflows, automation)
      - resume_john_doe.txt    (ETL pipeline, automation scripts, skills)

    resume_bob_chen.txt and resume_priya_nair.txt do not mention Python.

### Query 3 — Summarise John Doe and write to file

    Query: Read resume_john_doe.txt and write a one-paragraph summary to resumes/summary_john_doe.txt.

    [Tool call] read_file({"filepath": "...resume_john_doe.txt"})
    [Tool result] {"success": true, "content": "John Doe\nEmail: ...", ...}

    [Tool call] write_file({"filepath": "...summary_john_doe.txt", "content": "John Doe is ..."})
    [Tool result] {"success": true, "bytes_written": 898}

    Assistant: I've read John Doe's resume and written a one-paragraph summary to
    resumes/summary_john_doe.txt. The summary highlights his 7 years of full-stack
    experience, Python expertise, and achievements at Acme Analytics and BrightSoft Solutions.

---

## fs_tools Reference

| Function | Description | Key Return Fields |
|---|---|---|
| `read_file(filepath)` | Read `.txt` / `.pdf` / `.docx` | `success`, `content`, `metadata` |
| `list_files(directory, extension)` | List files, optional filter | list of `name`/`path`/`size_bytes`/`modified` |
| `write_file(filepath, content)` | Write text, auto-create dirs | `success`, `bytes_written` |
| `search_in_file(filepath, keyword)` | Case-insensitive search | `matches` (`line_number`, `line`, `context`), `total_matches` |
