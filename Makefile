PYTHON ?= python3
APP_PYTHON = $(if $(wildcard .venv/bin/python),.venv/bin/python,$(PYTHON))

.PHONY: setup dev test mcp
setup:
	$(PYTHON) -m venv .venv
	.venv/bin/python -m pip install -r requirements.txt
	.venv/bin/python -m playwright install chromium

dev:
	$(APP_PYTHON) -m landmark.server

test:
	$(APP_PYTHON) -m unittest discover -s tests -v

mcp:
	$(APP_PYTHON) -m landmark.mcp_server
