# Horrazon Problem 1: Unified Marketing Pipeline

Independent assessment workspace for the ETL pipeline. Implementation, data generation, SQL, tests, findings, and architecture are intentionally left for the author.

## Local setup

Requires Python 3.9+ and PostgreSQL. Docker is optional.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
cp .env.example .env
```

Edit `.env` with local database settings. Keep real credentials in `.env`; it is ignored by Git. Create a local PostgreSQL database yourself, then verify the connection with your chosen client.

## Assessment work

- [ ] Complete the implementation checklist in `docs/ASSESSMENT_CHECKLIST.md`.
- [ ] Write the architecture, run instructions, test instructions, decisions, assumptions, limitations, and next steps here.
- [ ] Keep all assessed code and explanations your own.

