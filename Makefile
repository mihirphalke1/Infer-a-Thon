PYTHON ?= python3
APP_PYTHON = $(if $(wildcard .venv/bin/python),.venv/bin/python,$(PYTHON))

.PHONY: setup dev test check benchmark mcp
setup:
	$(PYTHON) -m venv .venv
	.venv/bin/python -m pip install -r requirements.txt
	.venv/bin/python -m playwright install chromium

dev:
	$(APP_PYTHON) -m landmark.server

test:
	$(APP_PYTHON) -m unittest discover -s tests -v

# Everything: all tests in real Chromium, then the whole interface with axe.
check:
	LANDMARK_TEST_CHROMIUM=1 $(APP_PYTHON) -m unittest discover -s tests
	$(APP_PYTHON) -m scripts.check_ui

benchmark:
	$(APP_PYTHON) -m landmark.benchmark

mcp:
	$(APP_PYTHON) -m landmark.mcp_server
