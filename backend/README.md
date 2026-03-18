# JianChat Backend

## Environment

1. Copy `.env.example` to `.env`
2. Adjust `DATABASE_URL`, `REDIS_URL`, and the third-party LLM variables:
   - `LLM_PROVIDER=openai-compatible`
   - `LLM_BASE_URL`
   - `LLM_API_KEY`
   - `LLM_MODEL`

## Install

```bash
uv sync
```

## Run

```bash
uv run -- uvicorn app.main:app --reload
```
