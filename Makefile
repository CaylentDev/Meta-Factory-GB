.PHONY: verify test opa-check clean

PYTHON := .venv/bin/python
OPA := ./tools/bin/opa

verify:
	./verify.sh

opa-check:
	$(OPA) check --strict policy-sim/rego/

test: opa-check
	$(PYTHON) -m pytest tests/

clean:
	rm -rf staging/* production/current/* production/shadow/* releases/* remotes/* reports/verify-report.json
