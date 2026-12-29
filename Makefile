LEVEL ?= 3
SEED ?= 42
DATA = data/sim/level$(LEVEL)_seed$(SEED)

.PHONY: toy pipeline experiments load test demo

toy:
	python -m mulegraph.sim run --level 3 --seed 42 --toy

pipeline:
	python -m mulegraph.sim run --level $(LEVEL) --seed $(SEED)
	python -m mulegraph.features build --data $(DATA)
	python -m mulegraph.models train --level $(LEVEL) --seed $(SEED)
	python -m mulegraph.score --level $(LEVEL)

experiments: exp-E1 exp-E2 exp-E3 exp-E4 exp-E5 exp-E6

exp-%:
	python -m mulegraph.eval $*

load:
	docker compose run --rm api python -m api.app.loader --level $(LEVEL) --seed $(SEED)

test:
	ruff check .
	ruff format --check .
	pytest -m "not slow"
	npm --prefix web test

demo:
	docker compose up --build
