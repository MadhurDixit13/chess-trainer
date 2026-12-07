.PHONY: install dev server web engines lichess puzzles openings lint typecheck test check

# Stockfish comes from Homebrew: brew install stockfish
# The Maia model matches MAIA_MODEL in server/chess_trainer/engines.py.
install:
	cd server && uv sync
	cd server && uv run maia3-cache --model maia3-5m
	cd web && npm install

# Runs both halves side by side. Ctrl-C stops both.
dev:
	$(MAKE) -j2 server web

# Not 8000: other local dev servers often hold it. vite.config.ts uses the same port.
server:
	cd server && uv run uvicorn chess_trainer.main:app --reload --port 8100

web:
	cd web && npm run dev

engines:
	cd server && uv run python -m scripts.check_engines

# The opening explorer needs LICHESS_TOKEN in .env. See .env.example.
lichess:
	cd server && uv run python -m scripts.check_lichess

# Needs zstd: brew install zstd
puzzles:
	cd server && uv run python -m scripts.import_puzzles

openings:
	cd server && uv run python -m scripts.import_openings

lint:
	cd server && uv run ruff check . && uv run ruff format --check .
	cd web && npm run lint

typecheck:
	cd server && uv run mypy
	cd web && npm run typecheck

test:
	cd server && uv run pytest
	cd web && npm test

check: lint typecheck test
