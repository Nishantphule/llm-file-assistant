# LLM File Assistant

An agentic file assistant that combines Google Gemini function-calling with local file-system tools, enabling natural-language queries over files such as resumes, documents, and PDFs.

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

2. Set your Gemini API key

    Windows PowerShell:

        $env:GEMINI_API_KEY = "AIza..."

    Linux / macOS:

        export GEMINI_API_KEY=AIza...

3. (Optional) Regenerate the real PDF resume after reportlab is installed:

        python resumes/create_pdf_resume.py

---

## Usage

Run all three demo queries back-to-back:

    python llm_file_assistant.py

Or call run_agent directly in your own code:

    from llm_file_assistant import run_agent
    run_agent("Which candidates have experience with Kubernetes?")

---

## How It Works

1. llm_file_assistant.py sends the user query plus four tool definitions to Gemini (gemini-2.0-flash).
2. Gemini decides which tools to call: list_files, read_file, search_in_file, or write_file.
3. The agent dispatches each tool call to the corresponding function in fs_tools.py.
4. Results are fed back to Gemini as function_response parts in the conversation.
5. The agentic loop repeats until Gemini returns a final text-only response.

---

## Example Output

### Query 1 — List all resume files

    Query: List all resume files in the resumes folder.

    [Tool call] list_files({"directory": ".../resumes"})
    [Tool result] [
      {"name": "create_pdf_resume.py",    "size_bytes": 2651},
      {"name": "resume_alice_kumar.pdf",  "size_bytes": 1842},
      {"name": "resume_bob_chen.txt",     "size_bytes": 1980},
      {"name": "resume_carlos_lima.txt",  "size_bytes": 2103},
      {"name": "resume_jane_smith.txt",   "size_bytes": 1753},
      {"name": "resume_john_doe.txt",     "size_bytes": 1874},
      {"name": "resume_priya_nair.txt",   "size_bytes": 1692}
    ]

    Assistant: The resumes folder contains 7 files. The 6 resume files are:
      1. resume_alice_kumar.pdf  (1,842 bytes)
      2. resume_bob_chen.txt     (1,980 bytes)
      3. resume_carlos_lima.txt  (2,103 bytes)
      4. resume_jane_smith.txt   (1,753 bytes)
      5. resume_john_doe.txt     (1,874 bytes)
      6. resume_priya_nair.txt   (1,692 bytes)
    (create_pdf_resume.py is a helper script, not a resume.)

### Query 2 — Find resumes that mention Python

    Query: Find resumes that mention Python.

    [Tool call] search_in_file({"filepath": "...resume_john_doe.txt",    "keyword": "Python"})
    [Tool call] search_in_file({"filepath": "...resume_jane_smith.txt",  "keyword": "Python"})
    ... (one call per file)

    Assistant: The following resumes mention Python:
      - resume_john_doe.txt    (mentions Python in skills, ETL pipeline, automation scripts)
      - resume_jane_smith.txt  (mentions Python in ML workflows, automation)
      - resume_alice_kumar.pdf (mentions Python in SaaS platform, fraud detection, data migration)
      - resume_carlos_lima.txt (mentions Python in infrastructure tooling, automation scripts)

    resume_bob_chen.txt and resume_priya_nair.txt do not mention Python.

### Query 3 — Summarise John Doe and write to file

    Query: Read resume_john_doe.txt and write a one-paragraph summary to resumes/summary_john_doe.txt.

    [Tool call] read_file({"filepath": "...resume_john_doe.txt"})
    [Tool result] {"success": true, "content": "John Doe\nEmail: ...", ...}

    [Tool call] write_file({"filepath": "...summary_john_doe.txt", "content": "John Doe is ..."})
    [Tool result] {"success": true, "bytes_written": 412}

    Assistant: I've read John Doe's resume and written a one-paragraph summary to
    resumes/summary_john_doe.txt. The summary highlights his 7 years of full-stack
    experience, Python expertise, and achievements at Acme Analytics and BrightSoft Solutions.

---

## fs_tools Reference

| Function | Description | Key Return Fields |
|---|---|---|
| read_file(filepath) | Read .txt / .pdf / .docx | success, content, metadata |
| list_files(directory, extension) | List files, optional filter | list of name/path/size/modified |
| write_file(filepath, content) | Write text, auto-create dirs | success, bytes_written |
| search_in_file(filepath, keyword) | Case-insensitive search | matches (line_number, line, context), total_matches |
