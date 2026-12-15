SCENARIO ?= all
BUYERS ?= 2
STOCK ?= 1
PYTHON := uv run --locked --project .. python

.PHONY: run test
run:
	$(PYTHON) demo.py "$(SCENARIO)" --buyers "$(BUYERS)" --stock "$(STOCK)"

test:
	$(PYTHON) -m unittest -v test_demo
