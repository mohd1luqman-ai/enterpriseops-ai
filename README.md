# EnterpriseOps AI

EnterpriseOps AI is a Python prototype that combines a FastAPI service, a separate FastMCP server, a SQLAlchemy-backed lead and approval workflow, ChromaDB retrieval, and JSONL audit logging.

## What this repository demonstrates

- REST endpoints for knowledge-base ingestion and search, lead creation, and approval requests
- A ChromaDB knowledge base with chunking, vector similarity, keyword overlap, relevance thresholds, and source metadata
- FastMCP tools for searching/listing knowledge-base documents and listing high-priority CRM leads
- Analyst, manager, and admin role checks, plus a self-approval block
- JSONL audit records with action status and latency
- A small evaluation script and pytest suite

This supplied version does **not** include a LangGraph runtime or an LLM reasoning loop. Describe it as an API/MCP/RAG workflow prototype, not as a complete autonomous agent.

## Requirements

- Python 3.10 or newer
- Git
- Internet access for installing packages and for the first ChromaDB embedding-model download

## Run on Windows PowerShell

Open PowerShell in this project folder and paste:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

Start the API:

```powershell
uvicorn app.main:app --reload
```

FastAPI documentation: <http://127.0.0.1:8000/docs>

Open a second PowerShell window in the same project folder, activate the environment, then start the MCP server:

```powershell
.\.venv\Scripts\Activate.ps1
python -m app.mcp_server
```

The MCP server uses stdio transport and is intended to be launched by a compatible MCP client. Starting it in a terminal by itself is useful for seeing startup behavior, but it does not create a web page.

## Run on macOS or Linux

From the project folder:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload
```

In a second terminal, from the same folder:

```bash
source .venv/bin/activate
python -m app.mcp_server
```

## Demo access tokens

The code uses a hard-coded in-memory token registry for local demonstration. These tokens are public in the source and are **not real authentication**:

| Demo role | Bearer token |
| --- | --- |
| Analyst | `tok-analyst-001` |
| Manager | `tok-manager-001` |
| Admin | `tok-admin-001` |

Do not use this authentication setup with real users, data, or an internet-facing deployment. The MCP tool's `actor_id` is also a demo parameter, not a verified identity.

## Evaluation and tests

Run the supplied evaluation script:

```bash
python -m eval.run_eval
```

Run the supplied tests:

```bash
pytest -v
```

No benchmark numbers or test-pass claims are included here; run these commands and record the actual output before putting results on a resume.

## Local files and secrets

Copy `.env.example` to `.env` for local configuration. `.gitignore` excludes `.env`, local databases, ChromaDB files, logs, and Python environments. Never commit passwords, personal data, tokens intended to be private, or production data.

This is a learning and portfolio prototype. It is not a production-ready or security-certified enterprise system.

## Separate HR workflow reference

See [HR_REFERENCE.md](HR_REFERENCE.md) for the separately implemented JWT/BM25/leave-approval FastAPI demo, Dockerfile and tested scope. Existing CRM/MCP implementation remains unchanged.


## Applied AI portfolio lab

[CareDesk and StrataChart](portfolio-lab/README.md) are separate Python reference projects. Explore [the interactive portfolio](https://mohammed-luqman-ai-lab.proudcamel8193.chatgpt.site) or run the 71 tests from `portfolio-lab` with Python 3.12. The demo builds its own fictional accounts and tickets locally. [Verification workflow](.github/workflows/portfolio-lab.yml).
