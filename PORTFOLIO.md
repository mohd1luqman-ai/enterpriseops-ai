# Portfolio evidence and roadmap

This branch contains the documented API/MCP/RAG lead-operations prototype. It differs from the separate enterprise HR workflow versions described in the author's master project notes.

## Architecture
FastAPI endpoints → SQLAlchemy/SQLite lead and approval records; ChromaDB hybrid retrieval → evidence snippets; separate FastMCP server → allowed knowledge tools; JSONL audit trail.

## Changes in this maintenance pass
- Corrected the self-approval regression test to stage the request as the same manager who attempts approval, with a separate analyst authorization check.
- Added empty-collection abstention and capped requested vector neighbors at available records; reject invalid chunk bounds.
- Original application still uses local demonstration authentication and should not be exposed to real users.
- Full suite execution requires ChromaDB, its embedding model, SQLAlchemy and FastMCP. No new pass-rate claims until tests run.

## Next steps
Recover the separate LangGraph/HR source before publishing those capabilities; use verified identity and durable secrets, add transactional approval dispatch, document threat model, and record repeatable retrieval evaluations.
