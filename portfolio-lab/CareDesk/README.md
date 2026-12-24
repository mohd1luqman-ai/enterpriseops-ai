# CareDesk 3.2 • synthetic healthcare IT service desk

Local Python 3.12 demonstration of ticket permissions, audit history, service levels and retrieval across 16 runbooks. No clinical use or compliance claim. Search returns cited snippets with no generative model. The API supports login, ticket lookup and runbook search.

## Reproduce in a fresh virtual environment
Run `python fixtures.py` inside CareDesk before testing a new clone. Only generated local test accounts and ticket events are used. Never replace this fixture with a real database.

    python -m pip install -r requirements.txt
    python -m unittest discover -s tests -v
    python evaluate.py

Evaluation checks a temporary backup and restore. The public fixture generates 120 creation events. Ticket counts use stored flags, elapsed minutes and redaction counts from synthetic exports. Resolution and first-contact rates use resolved or closed tickets. Snapshot figures include open tickets.

## Run locally

The locally generated database has inactive users and cleared authentication fields. Create a private database once, store the printed password privately and add the printed key to a TOTP authenticator. Keep local.db and terminal output private.

    python demo.py
    export CAREDESK_DB_PATH=data/local.db
    export CAREDESK_JWT_SECRET="$(python -c 'import secrets;print(secrets.token_urlsafe(48))')"
    export CAREDESK_ENV=development
    python -m uvicorn caredesk.api:app --host 127.0.0.1

Use /docs on port 8000. POST /auth/login accepts username, password and a six-digit totp_code string. Use the returned Bearer token in the Authorization header on GET /runbooks/search?q=DICOM or GET /tickets/CD-2026-0001. The optional dashboard reads the synthetic fixture directly and has no login. Launch with streamlit run streamlit_app.py --server.address 127.0.0.1. Do not expose it or use private data. The demo stores the local TOTP seed in SQLite. Production would require separate secrets management, independent review and deployment testing.

## Retrieval evidence

The 50 examples in data/challenge.json informed the evidence filter and vocabulary. before_filter.json uses positive overlap alone, filter_only.json adds topic filtering and results.json includes aliases. The additional 20 examples in check.json were written after freezing the rules. Both sets are synthetic and author-created. Compare rankings.json and check_rankings.json for errors. Null expectations mean the system should abstain. Recall and MRR use answerable cases only. Historical v3.1 numbers are retained separately. The old punctuation-only test now requires an empty result. HTTP tests use real password and TOTP verification on a temporary database.
