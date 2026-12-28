# Local test workflow

The complete acceptance plan, case catalogue, function inventory and evidence
workflow are in [TEST-CONCEPT.md](TEST-CONCEPT.md).

Start with a disposable virtual environment and the existing platform dependency
subset, then run from the repository root:

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements-test.txt
make test PYTHON=.venv/bin/python
```

The runner discovers locally defined `unittest` cases in `tests/test_*.py`.
Shared fixtures live under `tests/fixtures/`. PostgreSQL fixtures create a new
database and restricted roles per test class, apply the current migration chain
after initializing the base schema, and clean up even when fixture setup fails.
Set `TEST_DATABASE_URL` to a disposable PostgreSQL administrator connection.

`make test` permits prerequisite skips for local development. `make test-ci`
fails on missing prerequisites, with an exception for privileged tests the
runner did not opt into. The full workstation gate requires the privileged
tests too. Install `dnsmasq`, `qemu-img`, `tcpdump`, Wireshark CLI tools and
`zstd` for the unprivileged database and system contracts. Use the private
workstation described below for privileged tests.

Add `--report` with a new output path to preserve the result counts, source
revision and skip reasons. CI publishes these reports along with Python branch
coverage. To collect the same coverage locally, install `coverage==7.18.0` and run:

```sh
python -m coverage erase
python -m coverage run tools/check.py --ci
python -m coverage combine
python -m coverage report -m
```

The report includes Python subprocesses launched by the tests.
Use `make coverage-goal` to check the 100% statement-and-branch target.

Coverage shows which code ran. The assertions and acceptance cases record which
behavior was verified.

Run the strict workstation suite with the pinned disposable Docker PostgreSQL
image. The report directory must be private.

```sh
report_dir=$(mktemp -d)
sudo .venv/bin/python -B -m tools.testing.postgres --report "$report_dir/strict_tests.json"
```

The runner writes `strict_tests.json` and `strict_tests.log` in that directory.

## Web application

The maintained web application uses React and Flask. Run `make test-frontend`
(or `make test-ui`) for strict TypeScript and transport tests, then
`make test-ui-browser` for the production build and isolated browser fixtures.
Install `requirements-browser.txt`, then use `python -m playwright install`
for the matching engine. Set `HEIST_BROWSER` to `chromium`, `firefox`, or `webkit`. Run `make test-ui-database` with
`HEIST_BROWSER_DATABASE_TESTS=1` and a disposable `TEST_DATABASE_URL` to
exercise the real Chromium → HTTPS → Flask → PostgreSQL flow.
See [FRONTEND.md](../development/FRONTEND.md). The PHP tree, Composer dependencies and PHPUnit
CI job have been removed. Flask contract tests are part of `tools/check.py` and
include disposable PostgreSQL authorization/session/grading checks.

`tests/end-to-end/` contains the existing Playwright UI tests. They and
`tests/integration/platform/` perform live actions (including user/challenge deletion and
Proxmox calls); they are **integration tests**, despite older unit-test labels.
Run them only against the disposable [local appliance](LOCAL-APPLIANCE.md), with
its test credentials/configuration. They are intentionally excluded from the
portable unit discovery. `tests/performance/` remains opt-in load testing.

A release needs actual login/upload/create/launch/solve/grade/teardown checks,
two concurrent students with cross-instance denial checks, and an independent
cold import. Mocked API services, successful HTTP health checks and compilation
alone do not prove those behaviors. Retain failure logs as well as final results.

Recorded local results and remaining gaps: [LOCAL-VALIDATION.md](../validation/legacy-appliance.md).

## Audit an external production database dump

`tools/local/rehearse_migrations.py` can restore a private external custom-format
PostgreSQL dump into a new scratch database on the isolation-verified disposable
pilot. Use the source server's PostgreSQL major version to create and read the
dump. The runner requires a root-owned mode-0600 input, the reviewed SHA256 and
original source commit. It never migrates the installed or production database.

Supply `--baseline-dump`, `--baseline-sha256` and `--baseline-source` together with
the ordinary private fixture `--config` and new `--output` directory. A source
not declared by the release manifest additionally requires the explicit
`--audit-unsupported-source` flag. That flag permits only this scratch SQL audit:
it does not change the manifest or bypass installation/rollout admission.

The audit tests actual migration-body failure rollback, protected row/schema
preservation, restricted-role access, session invalidation, personalized flag generation against
the restored grader, and scratch database
restoration. Its receipt records whether the starting commit was declared
supported. Complete VM/host acceptance and review of local source changes remain
separate requirements.

The personalized-flag receipt records `tested` and `flags_checked`; an empty
fixture is explicitly untested. It checks one existing account and all stored
personalized flag definitions, without writing to guests, accepting a submission
or printing flag secrets. Cross-account denial and both legacy email and upstream
unique-ID graders also have disposable database integration tests.
