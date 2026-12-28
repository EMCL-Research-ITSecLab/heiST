PYTHON ?= python3
.PHONY: help test test-ci coverage-goal test-frontend check docs
help:
	@echo 'make test: portable Python/API tests; TEST_DATABASE_URL enables PostgreSQL regressions'
	@echo 'make coverage-goal: run the CI suite and require 100% Python coverage'
	@echo 'make test-ci: require PostgreSQL and all unprivileged Python tests'
	@echo 'make test-ui-browser: build and run browser regression tests'
	@echo 'make test-ui-database: build and run the real HTTPS/Flask/PostgreSQL browser tests'
	@echo 'Local OVA runner: docs/testing/LOCAL-APPLIANCE.md; update workflow: docs/administration/UPDATES.md'
	@echo 'make docs: build the documentation into build/docs'
test:
	$(PYTHON) tools/check.py
test-ci:
	$(PYTHON) tools/check.py --ci
coverage-goal:
	$(PYTHON) -m coverage erase
	$(PYTHON) -m coverage run tools/check.py --ci
	$(PYTHON) -m coverage combine
	$(PYTHON) -m coverage report --fail-under=100
test-frontend: test-ui
check: test
	git diff --check

.PHONY: test-ui build-ui test-ui-browser test-ui-database
test-ui:
	npm --prefix frontend run check
build-ui:
	npm --prefix frontend run build
test-ui-browser: build-ui
	$(PYTHON) tools/check.py --suite browser --fail-on-skip
test-ui-database: build-ui
	$(PYTHON) tools/check.py --suite browser-database --fail-on-skip

docs:
	$(PYTHON) -m sphinx -W --keep-going -b html docs build/docs
