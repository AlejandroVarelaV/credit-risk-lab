# Credit Risk Lab - Phase 1. PROFILE=real uses data/raw zips; PROFILE=fixture uses the synthetic fixture (no network).
PY      ?= .venv/bin/python
PROFILE ?= real
export PYTHONPATH := src:.

.PHONY: fixture ingest macro dbt dbt-test test lint figures explain all all-steps ci negative-control clean-fixture

fixture:            ## synthetic, seeded fixture (raw zips + macro series) in data/fixture
	$(PY) -m crl.fixture.generate

ingest:             ## zip -> Parquet, one vintage at a time
	$(PY) -m ingest.ingest --profile $(PROFILE)

macro:              ## FRED pull (real); the fixture macro series are written by `make fixture`
ifeq ($(PROFILE),real)
	$(PY) -m ingest.fred --profile real
else
	@echo "fixture macro series already generated"
endif

dbt:                ## persisted models vintage by vintage, then views for all vintages
	$(PY) -m crl.dbt_run --profile $(PROFILE) --all-vintages --

dbt-test:           ## dbt tests on the complete marts
	$(PY) -m crl.dbt_run --profile $(PROFILE) -- test

lint:
	.venv/bin/ruff check .

test: lint          ## ruff + pytest (fixture based)
	.venv/bin/pytest -q

figures:            ## Phase 1 step 4 (not built yet)
	@echo "figures: NOT IMPLEMENTED in the synthetic stage" && exit 1

explain:            ## Phase 1 step 4 (not built yet)
	@echo "explain: NOT IMPLEMENTED in the synthetic stage" && exit 1

all-steps: ingest macro dbt dbt-test figures explain

all:                ## rebuild everything from the raw zips, recording peak memory and run time
	/usr/bin/time -v -o data/make_all.time $(MAKE) PROFILE=real all-steps

ci:                 ## same pipeline on the fixture, no network access
	$(MAKE) PROFILE=fixture fixture ingest macro dbt dbt-test

negative-control:   ## the truncation test failing on a leaky copy of the dbt project
	.venv/bin/pytest -q -s tests/test_leakage.py -k negative
