.PHONY: test lint check package clean

test:
	python3 -m pytest -q

lint:
	ruff check oura_copilot tests

check: lint test

package:
	./scripts/package.sh

clean:
	rm -rf build dist .pytest_cache .ruff_cache
	find . -name '__pycache__' -type d -prune -exec rm -rf {} +
