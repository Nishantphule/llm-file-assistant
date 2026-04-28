# LLM File Assistant

An agentic file assistant that combines an LLM (via OpenRouter) with local file-system tools, enabling natural-language queries over files such as resumes, documents, and PDFs.

---

## Project Structure

    llm_file_assistant/
    ├── fs_tools.py              # Four file-system tool functions
    ├── llm_file_assistant.py    # Agentic loop, CLI entry point
    ├── requirements.txt
    ├── README.md
    ├── .gitignore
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

### Interactive mode (type any query live)

    python llm_file_assistant.py -i

You will see a `You >` prompt. Type a question and press Enter. Type `exit` to quit.

### Single query

    python llm_file_assistant.py -q "Which candidates have experience with Kubernetes?"

### Demo mode (runs 3 preset queries)

    python llm_file_assistant.py

### Programmatic use

    from llm_file_assistant import run_agent
    run_agent("Who has AWS certifications?")

---

## How It Works

1. `llm_file_assistant.py` sends the user query plus four tool definitions to the model (`openai/gpt-oss-120b:free`) via the OpenRouter API.
2. The model decides which tools to call: `list_files`, `read_file`, `search_in_file`, or `write_file`.
3. The agent dispatches each tool call to the corresponding function in `fs_tools.py`.
4. Results are fed back as `tool` role messages in the conversation.
5. The agentic loop repeats until the model returns a final text-only response.

---

## Example Output

    $ python llm_file_assistant.py -q "Who has AWS certifications?"

    ╭── >> Query ──────────────────────────────╮
    │ Who has AWS certifications?              │
    ╰──────────────────────────────────────────╯
      📂  Listing files in resumes/
         ✓ 8 item(s) found
      🔍  Searching resume_alice_kumar.pdf for "AWS"
         ✓ done
      🔍  Searching resume_bob_chen.txt for "AWS"
         ✓ done
      🔍  Searching resume_carlos_lima.txt for "AWS Certified"
         ✓ done

    ╭── >> Assistant ──────────────────────────╮
    │  Candidate    Certification              │
    │  Bob Chen     AWS Certified Solutions    │
    │               Architect – Associate      │
    │  Carlos Lima  AWS Certified DevOps       │
    │               Engineer – Professional    │
    ╰──────────────────────────────────────────╯

---

## fs_tools Reference

| Function | Description | Key Return Fields |
|---|---|---|
| `read_file(filepath)` | Read `.txt` / `.pdf` / `.docx` | `success`, `content`, `metadata` |
| `list_files(directory, extension)` | List files, optional filter | list of `name`/`path`/`size_bytes`/`modified` |
| `write_file(filepath, content)` | Write text, auto-create dirs | `success`, `bytes_written` |
| `search_in_file(filepath, keyword)` | Case-insensitive search | `matches` (`line_number`, `line`, `context`), `total_matches` |
