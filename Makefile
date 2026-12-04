.PHONY: install lint format test eval web run docker-build

install:
	uv sync

lint:
	uv run ruff check .

format:
	uv run ruff format .

test:
	uv run pytest -v

eval:
	uv run adk eval voyager_concierge evals/trip_planning.evalset.json --config_file_path=evals/test_config.json

web:
	uv run adk web --session_service_uri=$${SESSION_DB_URL:-sqlite+aiosqlite:///./.adk/voyager_sessions.db} .

run:
	uv run adk run voyager_concierge

docker-build:
	docker build -t voyager-concierge:local .
