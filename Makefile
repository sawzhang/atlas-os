.PHONY: install dev test lint run status skill-list

install:
	pip install -e ".[dev]"

dev:
	pip install -e ".[dev,web]"

test:
	pytest tests/ -v

lint:
	ruff check src/ tests/
	mypy src/atlasos/ --ignore-missing-imports

run:
	atlas run

status:
	atlas status

skill-list:
	atlas skill list

skill-new:
	atlas skill new

docker-up:
	docker-compose up -d

docker-logs:
	docker-compose logs -f atlas
