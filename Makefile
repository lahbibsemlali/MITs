.PHONY: install run launch clean reset report dev test lint build publish

VENV = .venv
PY   = $(VENV)/bin/python
PIP  = $(VENV)/bin/pip

install:
	python3 -m venv $(VENV)
	$(PIP) install -U pip
	$(PIP) install -e ".[dev]"

run: launch

launch:
	$(VENV)/bin/mits

dev:
	$(VENV)/bin/textual run --dev mits.app:ForgeApp

report:
	$(VENV)/bin/mits --report

test:
	$(VENV)/bin/pytest

lint:
	$(VENV)/bin/ruff check src tests

build:
	$(PY) -m pip install -q build
	rm -rf dist
	$(PY) -m build

# Upload to PyPI (requires TWINE_USERNAME / TWINE_PASSWORD or API token)
publish: build
	$(PY) -m pip install -q twine
	$(PY) -m twine check dist/*
	@echo "Run: $(PY) -m twine upload dist/*"

reset:
	rm -f ~/.local/share/mits/data.json ~/.config/mits/config.json ~/.local/share/mit/data.json ~/.config/mit/config.json ~/.forge/data.json

clean:
	rm -rf __pycache__ $(VENV) src/mits/__pycache__ src/mits/widgets/__pycache__ dist build *.egg-info src/*.egg-info .pytest_cache .ruff_cache
