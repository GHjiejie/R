RUN := uv run --locked --project .. python demo.py

.PHONY: run step test
run:
	$(RUN)

step:
	$(RUN) --step

test: run
