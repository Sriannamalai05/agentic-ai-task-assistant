# Agentic AI Task Assistant

A Streamlit study assistant that can chat about uploaded documents, manage
tasks and deadlines, plan study sessions, and optionally sync events to Google
Calendar.

## Features

- Chat with an OpenAI model (`gpt-4o-mini`) or a local Ollama model.
- Answer questions about PDF, DOCX, TXT, and Markdown documents with a
  retrieval-augmented generation (RAG) pipeline; analyze uploaded images.
- Split document text into overlapping chunks, rank relevant passages with
  BM25 sparse retrieval, and ground model answers in cited source passages.
- Use voice recording or attach an audio recording for transcription.
- Create and update typed tasks with priorities and due dates; review overdue
  and upcoming tasks in the task board.
- Preview a daily study plan and add approved sessions to the app schedule.
- Optionally sync app calendar events to the connected Google Calendar.
- Store tasks, events, and execution logs in a local SQLite database.

## Requirements

- Python 3.11 or newer
- An OpenAI API key for the default model, or Ollama installed for local models
- A supported desktop browser for Streamlit; allow microphone access to use
  live voice recording

## Install and run on Windows

Open PowerShell in the extracted `agentic-task-assistant` folder:

```powershell
py -3 -m venv .venv
Copy-Item .env.example .env
notepad .env
```

Add your own `OPENAI_API_KEY` to `.env` and save it. Then install and run:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

If the `py` launcher is unavailable, use `python` instead. For Ollama, set
`LLM_PROVIDER=ollama` in `.env`, start Ollama, and ensure the configured model
is available locally.

## Optional Google Calendar setup

Google Calendar integration is optional. To enable it:

1. Create a Google Cloud project and enable the Google Calendar API.
2. Configure the OAuth consent screen and add your Google account as a test
   user if the app is in testing mode.
3. Create a **Desktop app** OAuth client and download its JSON file.
4. Put the file at `data/google_oauth_client.json`.
5. Run the app and select **Connect Google Calendar** in the sidebar.

OAuth tokens are stored locally in `data/google_calendar_token.json`. Calendar
events created by the app sync to the primary calendar when connected. Events
created directly in Google Calendar are not imported into the app's schedule.

## Demo walkthrough

1. Start the app and upload a PDF in the **Documents** section of the sidebar.
2. Ask the assistant to summarize the selected PDF or explain a topic from it;
   answers use retrieved passages and include filename/page or chunk citations.
3. Ask it to create a task with a priority and due date.
4. Open **Tasks** to review deadline counts, filter tasks, edit a deadline, or
   mark a task complete.
5. Open **Daily plan**, choose working hours, preview the proposed sessions,
   and select **Add sessions to calendar** to save them.
6. If Google Calendar is connected, confirm the new sessions appear there.

## Architecture

```text
Browser
  └── Streamlit app (app.py)
       ├── LangChain agent (agent/)
       │    └── Tools (tools/): BM25 RAG, documents, images, tasks, calendar
       ├── SQLite database (db/): tasks, events, execution logs
       └── Optional Google Calendar integration (integrations/)

LLM provider: OpenAI API or local Ollama
```

## Document retrieval

The RAG flow extracts text from uploaded PDF, DOCX, TXT, or Markdown files,
splits it into overlapping chunks, ranks question-specific chunks with BM25,
and passes the retrieved context to the configured OpenAI or Ollama model.
Summary requests sample passages across the document. Answers cite the source
filename and page or chunk. Retrieval is sparse and keyword-based; the app does
not use embeddings or a vector database, so semantic matches that use different
wording may be missed. Scanned PDFs need OCR, which is not included. The `eval/`
folder remains a scaffold rather than a completed benchmark suite.

## Private files

Never share your `.env`, OpenAI API key, Google OAuth client file, Google token,
local database, or personal documents. The ZIP distribution should contain
`.env.example` only; each user creates their own `.env` and credentials.
