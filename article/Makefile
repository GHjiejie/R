PORT ?= 8010
UV_RUN = uv run --project .. --frozen --with 'markdown-it-py>=3,<5'

.PHONY: dev test

dev:
	$(UV_RUN) uvicorn backend.main:app --host 127.0.0.1 --port $(PORT)

test:
	$(UV_RUN) --with httpx==0.28.1 python -m unittest discover -s tests -v
