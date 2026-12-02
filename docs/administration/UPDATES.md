# Scheduled maintenance updates

Routine updates of the installed Flask application take a verified PostgreSQL
dump, deploy the pinned frontend and backend, apply migrations, and check
readiness before reopening writes. Application workers pause briefly during
maintenance. The VMs, VPN, and ready challenge pools continue running, and
the backup directory receives only the database backup. The rollout has no
clone receipt requirement.

## Deploy committed changes from dev

From a workstation with Node.js 24+ and the pinned offline wheel cache, run:

```sh
python3 -m tools.build.release deploy --ref dev \
  --wheel-source "$HEIST_WHEELS" --output "$NEW_RELEASE_DIR"
```

The command reads the installed Git revision over SSH, creates an immutable
build of the requested commit in a temporary checkout, and starts the rollout.
It leaves the `dev` branch and local edits intact. `--host` and
`--deployment-config` select the installation. `--plan-only` stages the build
and plan for review. To apply a staged build, use `rollout --release-dir
"$NEW_RELEASE_DIR" --apply` with the same host and configuration. Check an
in-progress or finished deployment with:

```sh
python3 -m tools.build.release status --release-dir "$NEW_RELEASE_DIR"
```

A failed backup reopens the previous release. A failure during deployment or
migration keeps the application in maintenance and records the database backup
and failure in the transaction journal. After completed migrations, `upgrade
resume` can recheck readiness and open the application. Database restores are
explicit and require compatible application code.

## Roll out a built release over SSH

Configure the `heist-prod` host alias in `~/.ssh/config` with a root login,
key-based authentication and a verified host key. The Proxmox host uses its
existing reviewed `/root/heist-deployment.json` and `/root/heiST/.venv/bin/python`.
Use `--host`, `--deployment-config` or `--remote-python` for different settings.
The rollout command checks that configuration exists and the installed Git
commit is declared by the release before transferring files.

From the workstation, point the release tool at the artifacts produced by
[`tools.build.release build`](OFFLINE-RUNTIME.md). It transfers the verified bundles
and exact source commit, creates a separate runner on the host, and saves a plan.

```sh
python3 -m tools.build.release rollout --release-dir "$RELEASE_DIR"
```

The `--apply` command refreshes the plan and starts the existing launcher in the
background. Check its result using `status`.

```sh
python3 -m tools.build.release rollout --release-dir "$RELEASE_DIR" --apply
python3 -m tools.build.release status --release-dir "$RELEASE_DIR"
```

The host stores the staged release under `/root/heist-VERSION` by default.
Use `copy` to transfer the release without planning. An identical staged
release can be reused. An apply request is recorded once per staged directory.
For a failed or disconnected apply, inspect launcher status and the transaction
journal before using the existing recovery procedure.

## Running an update with nohup

The operator can start a prepared, immutable release without keeping an SSH
terminal open. Use a **separate target-release checkout**, a reviewed deployment
configuration and a plan from `upgrade plan`. The launcher uses the staged
source, plan and deployment configuration and records a single update attempt.

```sh
cd /root/heist-release-runner-TARGET
umask 077
nohup /root/heiST/.venv/bin/python -u -m heist.rollout.launcher \
  --config /root/heist-rollout-TARGET/deployment.json \
  --plan /root/heist-rollout-TARGET/plan.json \
  --logs /root/heist-rollout-TARGET/logs \
  > /root/heist-rollout-TARGET/nohup.log 2>&1 < /dev/null &
```

`logs/latest.json` identifies the newest private run directory. It contains a
timestamped `rollout.log`, atomic `status.json`, and the config/plan hashes in
`request.json`. `status.json` records the real child exit code and PID. The
launcher also saves `platform-status.json` after the child exits; transaction
`failure-*.log` files remain in the normal platform state directory. Startup
failures retain `launcher-error.log`. The outer `nohup.log` captures failures
that happen before a private run directory can be created. Keep logs private;
they may contain operational details.

Use `--check-only` to validate runner/config/plan integrity before starting
maintenance. This leaves platform health and available
backup storage. An exit code of zero from the background shell only confirms
process launch; check the run status for the actual deployment result. Do not
start a second apply after an error. Inspect the transaction first; the existing
`upgrade resume` recovery is available through `--action resume` after review.

## Full-platform checkpoints and historical recovery

The following checkpoint options and clone rehearsals apply to the historical
full-platform controller and its existing recovery journals.

For a full-platform rollout that deliberately omits **challenge VM/template archives**, set
`backup_challenge_templates: false` in the reviewed deployment JSON **before
planning**. The default remains true. This policy is included in the admission
fingerprint and recorded in the checkpoint. Infrastructure VMs (web, database,
monitoring), the PostgreSQL dump, source images, code and host configuration are
still backed up. Existing normal admission and mounted-backup-volume requirements
remain in effect. Student instances are drained under the existing lifecycle
rules, not archived. The launcher does not kill assigned student instances.

When template archives are omitted, rollback preserves the existing stopped
templates and verifies their complete recorded configuration identities. It
refuses before infrastructure replacement if a template is missing, running,
replaced or changed. Such templates require independent operator recovery;
there is no template disk recovery copy from this update.

An installation with separately corrected backend and browser versions may bind
`reviewed_browser_baseline: {"backend": "FULL_COMMIT", "browser": "FULL_COMMIT"}`
in its reviewed configuration. This mapping applies only to that exact backend
baseline, including its recovery verification, and is admission-bound. Other
source revisions still require matching browser source. Empty/default settings
preserve prior admission fingerprints.

An earlier production baseline was backend `c1cf81150b6e91373ceac39a26f6e682da059d29`
and browser `8568026fb430e3a5935ce414ecf9567b96b02d30`. Declaring compatibility in
the release manifest is not a passing production-clone rehearsal. An earlier
release-specific operator exception must never be reused for a new target.

The full-platform Flask rehearsal requires a private, checksum-bound
production-clone acceptance report. Fresh installer provisioning remains
unavailable through `bin/install`. The native browser-role rehearsal is
documented in [UI verification](../testing/UI-VERIFICATION.md).

The procedures below describe historical appliance upgrades and recovery. The
application update command is documented above.

## Scope and prerequisites

Release protocol 2 adds source-bound static UI bundles to backend/web source and transactional PostgreSQL
migrations together on Proxmox VE 9 / Python 3.12+. It checkpoints the complete
web, database and monitoring VMs. Python/system/Composer dependency upgrades,
external disks, passthrough devices and distributed deployments need a reviewed
release adapter; the planner refuses dependency changes it cannot handle.

Use a fetched, reviewed immutable Git revision and its `releases/*.json` manifest.
The manifest declares supported starting commits, migration checksums and protected
student/grade tables. An update from an undeclared commit is refused. This declaration
records compatibility intent; the deployment's acceptance report supplies evidence.

For a full-platform protocol 3 rehearsal, set `acceptance_receipt` and `acceptance_sha256` together in the
private deployment JSON after the complete isolated rehearsal passes. The receipt
binds the exact source/target commits, infrastructure VM UUIDs and all semantic
deployment settings. It references private, individually hashed JSON evidence for
baseline restoration, injected failure/recovery, committed upgrade, rollback with
newer data, reboot, exercise lifecycle, VPN/monitoring, legacy credential retirement,
strict tests with zero skips, and backup-transport recovery. Changed settings,
failed checks, modified receipts or a different release refuse admission. Recovery
of an existing journal remains available without issuing a new acceptance report.

After the checks have passed, put the receipts in one mode-0700 directory as
`CHECK.json` (for example, `strict_tests.json` and `precommit_recovery.json`).
Keep the files mode 0600 and owned by the account running admission. Assemble
the report with the original reviewed deployment settings and upgrade plan.

```sh
python3 -m tools.testing.acceptance assemble \
  --config "$DEPLOYMENT_JSON" --plan "$PLAN_JSON" --evidence-dir "$EVIDENCE_DIR" \
  --web-uuid "$CLONE_WEB_UUID" --database-uuid "$CLONE_DATABASE_UUID" \
  --monitoring-uuid "$CLONE_MONITORING_UUID"
```

Add the printed `acceptance_receipt` and `acceptance_sha256` values to the
deployment JSON and generate a new plan. The receipt path must be absolute on
the rollout host. See the [workstation strict test command](../testing/README.md)
for the Python and PostgreSQL receipt.

Start the precommit recovery check from the workstation once the disposable
pilot contains the restored baseline and its completed checkpoint. Stage the
built release and its clean `runner` checkout in the same private directory on
the pilot. Save the isolated deployment configuration there as
`pilot-deployment.json`.

```sh
sudo python3 -m tools.testing.acceptance clone \
  --work "$PILOT_WORKSPACE" --release-dir "$PILOT_RELEASE_DIR"
```

The command reruns the workstation isolation verifier, checks the staged
release, and selects the completed checkpoint for the installed baseline. If
more than one matches, pass `--checkpoint` with the transaction ID. Use
`--check-only` to check the inputs and checkpoint selection before starting.
The command saves `precommit_recovery.json` in `WORK/acceptance-evidence` by
default and lists the other receipt files still needed for assembly. This check
stages the exact candidate and deliberately rolls back before commit.

`reviewed_source_files` must be paired with `reviewed_source_commit`. The reviewed
legacy bytes apply only to that starting revision; their checkpointed contents and
modes remain available when rolling back from the new repository layout.

The host needs its existing Python environment, `git`, `pvesh`, `qm`, `vzdump`,
`zstd`, `vma`, root access and a private mounted backup filesystem separate from
its installation filesystem. Reserve all three VMs' virtual disk capacities plus
16 GiB. This conservative check allows recovery space even for incompressible data.
The web VM needs its existing Composer/vendor installation, Apache, Python 3,
iptables/ip6tables and their restore commands. SSH must work non-interactively
with previously verified host keys; agent forwarding is disabled. Monitoring
checks must describe the actual installation, not assumed service names.

Copy [deployment.example.json](../../config/deployment.example.json) into a private
administrator directory, replace every identity/path and review it. Credentials
remain in the existing backend `.env`, never in the deployment JSON. Match the
three VM IDs, names, SSH endpoints and users. The updater binds each SSH endpoint
to its Proxmox VM's DMI UUID. Use locally trusted installed TLS certificates;
health checks compare the exact certificate before sending authentication headers.

The installed checkout must retain Git history. A flattened OVA source directory
must first be associated with its verified source revision; do not blindly reset
or clean an installation containing private configuration or generated scripts.
The adapter recognizes only the original installer's exact generated service
wrappers and metadata. Unknown source modifications require review.

## Review and apply

Drain assigned/provisioning challenges and disable new catalog launches before
the maintenance window. Unassigned READY pool VMs may remain: the updater closes
public access, stops writers, tears down those pools through the existing backend,
and rechecks that no challenge instances or user running pointers remain.

Run the new release runner from a separate reviewed checkout, using the installed
Python environment. This keeps the running updater independent of the installation
whose Git checkout it replaces. It never fetches code itself.

Protocol 3 also migrates the standard `/etc/openvpn/server.conf` installation
managed by `openvpn@server`. During maintenance it stops that service, checkpoints
the server configuration and public CRL, refreshes the signed CRL with the existing
CA, and adds a root-only local management endpoint for account revocation. Existing
CA/server keys stay in place; only their fingerprints enter the journal. Conflicting
management directives, inline keys and nested configuration files require review.
Rollback restores the original server configuration and service policy. The public
CA CRL counter may advance; existing CA/client private keys are not replaced.

For the first PHP-to-Flask upgrade, the dedicated PHP database login is read
from the checkpointed installer settings. It must differ from the backend login
and must not be privileged or shared through role memberships. Migration commits
`NOLOGIN` and removes its password before terminating remaining PHP connections.
The new browser login retains only its explicit API function grants. The web agent
copies supported uploaded media and moves the old PHP tree, including `.env`, to
root-only `/var/lib/heist-retired-web`; neither serving account can traverse it.
Full VM rollback restores the original login, files and service configuration.

```sh
cd /root/heist-release-runner
/root/heiST/.venv/bin/python -m heist upgrade plan \
  --config /root/heist-deployment.json --target REVIEWED_COMMIT \
  --manifest releases/0.3.0.json --ui-bundle /root/frontend.tar.gz \
  --output /root/heist-update-plan.json

# Review the immutable commits, paths, migration digests and protected tables.
/root/heiST/.venv/bin/python -m heist upgrade apply \
  --config /root/heist-deployment.json --plan /root/heist-update-plan.json

/root/heiST/.venv/bin/python -m heist upgrade status \
  --config /root/heist-deployment.json
```

Plans are bound to the deployment file's checksum. Keep the runner, plan, journal
and backup files private. The CLI logs phase transitions; detailed VM archive
verification output is stored beside each checkpoint. Private `failure-*.log`
reports in the transaction directory retain the original exception and captured
stderr, while public phase messages contain only the failure class and report path.

For an interactive administrator session, `upgrade wizard --config CONFIG --target
REVIEWED_COMMIT --ui-bundle /root/frontend.tar.gz` displays the same immutable plan and requires the full target
commit before applying. It refuses non-interactive input; use plan/apply for CI.

## Transaction and recovery behavior

Browser-runtime upgrades enable Proxmox autostart for the database, monitoring
and web VMs, in that order, and disable the former `start-vm.service`. The backend
starts after `pve-guests.service`, which must already be enabled. Original guest
startup settings remain in the verified VM archives; recovery also restores the
original legacy service policy. Reboot acceptance must check all three guests.
The upgrade also provisions a dedicated `heist-image` system account for isolated
OVA conversion. It has no login or home directory; rollback retains this unused
account to avoid recycling an identity that may still own conversion files.
If a deliberate rollback fails before commit, recovery restores its newer safety
checkpoint and retains the original installed release identity. Administrators can
retry that rollback after resolving the failure, including after a recovery resume.

1. Preflight checks source identity, compatibility, VM identity, backup capacity,
   idle state and baseline health.
2. Quiescence records service policy, blocks public web ports over IPv4/IPv6,
   stops PHP workers/backend/pool writers and guards the prediction cron job.
   Persistent systemd guards keep writers blocked across reboots. SSH and web
   loopback probes remain available. Unrelated firewall chains are preserved.
3. Checkpointing captures a verified PostgreSQL custom-format dump, gracefully
   stops all three infrastructure VMs, verifies each compressed VMA archive and
   records its SHA256. It retains a source Git bundle and private host configuration.
4. Deployment switches backend Git HEAD and installs managed web files. Locally
   changed web source is refused. Uploads, credentials, certificates and vendor
   dependencies are preserved; managed test/mocks source files are excluded from the public document
   root. Existing Composer autoload metadata is regenerated without plugins/scripts. The legacy
   installer ran `composer update`, so its resolved `composer.lock` and vendor package
   metadata are preserved and fingerprinted as runtime dependency state. Protocol 1
   refuses dependency declarations/lock changes between source revisions; it does
   not silently reconcile an installed dependency set with a different Git lock.
5. Migrations run in one database transaction under an advisory lock. A ledger
   records each migration ID, checksum and release commit; altered migration
   history is refused. Database work is not blindly retried after transport failure.
6. Verification checks pinned HTTPS backend readiness, SQL connectivity, web login,
   declared monitoring checks, unchanged private configuration and protected data
   hashes. The commit boundary is journalled before any writer/public access resumes.
7. Services resume according to their captured policy. Public web access opens last.

Before commit, failure restores the verified original VM checkpoint and source,
checks old health/data, records recovery verification, then resumes service. A
failure before a complete checkpoint aborts without replacing VMs. Recovery
failure retains the active journal and maintenance gate. After commit or recovery
verification, resuming **never** restores older student data automatically.

```sh
# Inspect status/journal first. Resume uses the transaction's deployment config.
/root/heiST/.venv/bin/python -m heist upgrade resume \
  --config /root/heist-deployment.json
```

A process interruption before commit recovers the baseline; it does not replay
partially executed migrations. A postcommit interruption only finishes service
restoration. Keep console access available if SSH/host networking itself fails.
Host OS/network recovery remains the administrator's tested host backup process.

Proxmox task submission intent and UPID are journalled separately. If the process
loses the submission response, inspect the node task status/log and establish which
UPID belongs to that exact request. The updater will not guess or repost it:

```sh
python -m heist upgrade adopt-task --config /root/heist-deployment.json \
  --task restore-CHECKPOINT_ID-web --upid VERIFIED_UPID --confirm-request JOURNALLED_SHA256
# Only for a recorded stopped, failed restore after resolving its cause:
python -m heist upgrade retry-task --config /root/heist-deployment.json \
  --task restore-CHECKPOINT_ID-web --confirm-request JOURNALLED_SHA256
# Then use resume.
```

If no task identity can be established, keep maintenance closed and investigate
with the node's task history. Do not edit the journal to invent a successful task.

## Deliberate rollback after a successful release

Rollback reverts database contents as well as source: grades/accounts written
since the release will disappear from the restored platform. The command requires
the current release version as explicit confirmation and creates a **new complete
safety checkpoint first**, retaining that newer data for recovery. Only the currently
installed completed transaction can be rolled back.

```sh
python -m heist upgrade rollback --config /root/heist-deployment.json \
  --transaction COMPLETED_TRANSACTION_ID --confirm-version 0.3.0
```

No checkpoints are automatically deleted. Retention is an administrator decision:
keep the checkpoints needed by the current rollback policy and verified off-host
copies before removing local generations. A mounted local backup disk protects
against an update failure; it is not an off-host disaster recovery copy.

## Database-only maintenance and installer limits

`bin/heist db backup` and `bin/heist db restore --help` provide verified custom-format
dumps and a safety backup before restore. Database-only `pg_restore --clean` does
not remove arbitrary new objects absent from its archive; it is not a substitute
for the whole-VM schema rollback above. Use the shared maintenance lock and schedule
all restore work while application writers are stopped.

The fresh installer has no transactional host rollback or resume journal yet.
The former destructive uninstall script is retired. Use disposable appliance
checkpoints to rehearse installation; do not interpret the rollout mechanism as
permission to rerun installation over production.

Build the UI artifact on a workstation from the exact reviewed commit. See
[frontend release artifacts](../development/FRONTEND.md). Use the older manifest explicitly when
rehearsing a historical 0.2.0 release without a React bundle.


## Template and source-image checkpoints

New checkpoints include registered stopped template VMs and opaque host image
library files, in addition to the three infrastructure VMs and SQL. Launchable
exercises with missing templates, running/importing/locked templates, temporary
cloud NICs, unused disks and unbacked/external storage are refused. Template VM
UUID/name identity is checked again before restoration; a different VM at a stale
numeric ID is never overwritten.

Image copies have a complete checksum-bound inventory and are verified before
recovery changes any VM. Recovery restores the exact source library and preserves
newer/conflicting bytes in a separate private quarantine. Newer template VMs from
an explicit older-version rollback remain stopped and recorded with the newer
safety checkpoint; they are not silently deleted. Retain those recovery copies
until the rollback retention policy permits collection.

The native `tests.integration.proxmox.checkpoint` rehearsal uses a new, tagged,
NIC-less 1-GiB sparse template. It writes known guest bytes, creates and verifies a
real compressed VMA, deliberately changes the bytes, restores UUID/content and
removes the invocation-owned VM. It requires root,
`HEIST_ISOLATED_PROXMOX_TESTS=1`, an unused `HEIST_TEST_VMID`, private
`HEIST_TEST_BACKEND_ENV`, `HEIST_TEST_STORAGE` and an independent
`HEIST_TEST_BACKUP_DIRECTORY`. It must run only on the disposable test host.
Full multi-VM upgrade/rollback acceptance remains a separate release gate.

### Browser runtime recovery integration status

The repository no longer contains the PHP application or its package/test tools.
Historical PHP/Composer names in the Python rollout agent recognize existing
installations and older checkpoints; they are not a fresh installation path.

`heist.rollout.browser_guest` stages verified offline Python and React artifacts
behind the persistent web maintenance gate. It creates a dedicated service account,
preserves original media files, rejects conflicting destination bytes and unsafe
paths, and starts the API behind maintenance. Artifact writers remain stopped until
the controller commits. The controller now assembles a digest-bound SSH bootstrap, private browser credentials,
root runtime/service configuration and checkpointed template adoption. Native target
acceptance and the clean-host installer remain unfinished; invoking these helpers
directly is not an approved rollout.

Host checkpoints now retain the selected immutable privileged Gunicorn runtime and
record declared configuration files absent before deployment. Recovery can remove
only unchanged, hash-bound files created by that deployment. Unknown local edits
are retained for reconciliation, including edits made while VM restoration runs.
Older and newer runtime selections are restored without deleting cached versions.

The whole-appliance protocol 3 rehearsal retains its clone acceptance check.
Fresh installer provisioning has its own validation work.


The protocol 3 branch now wires browser staging, a versioned privileged Gunicorn
runtime, restricted-role migrations, startup cleanup and Flask-aware readiness
verification. Planned host file hashes are journalled before writes. It selects the
managed PVE certificate for the new internal API, keeps artifact writers behind
maintenance, and schedules expiry through the persistent maintenance marker.
Configure `web_hostname`, `web_certificate_key` and `wazuh_container` explicitly.
The installer continues to refuse execution before host bootstrap.


A later protocol 3 release may have no pending SQL. The adapter records the stopped
browser's current database role before checkpointing. Its replacement receives
only that role's explicit API function grants; memberships, ownership, table access
and grant options are not copied. New migrations apply their own additions and
revocations. Old-role login is closed and browser sessions are cleared in the same
transaction. The old role is retained for recovery through the full database VM
checkpoint. A real PostgreSQL regression covers upgrades with no pending DDL,
including a denied function and session invalidation.


## Current candidate rehearsal

`tools/local/rehearse_platform.py` can stage the gated candidate on the verified
disposable pilot and inject a failure after target verification, before commit.
It reuses only the explicit complete recovered baseline: protected rows, host
configuration, template identities and every VM archive are checked first. New
credentials/artifacts use a separate transaction directory; the baseline remains
immutable. Complete VM/source/config recovery uses the real controller journal.
Do not remove the referenced baseline or frozen runner during this rehearsal.
It never commits/opens the candidate, and does not approve installation, all fault
positions, reboot recovery or rollback after newly written student data.

## Preparing fresh-host settings

`bin/heist install configure --mode simple` opens the existing configuration editor
without installing packages or provisioning VMs. It generates a private lecture
code, supports the operator legal URLs/revision and saves the private installer
settings and credentials summary. Advanced mode remains available. The editor
offers configuration saving only; it cannot dispatch the retired setup scripts.
`install apply` and the default `bin/install` remain closed pending complete
clean-host deployment/recovery acceptance. Configuration editing is not a claim
that the fresh installer is ready.


Legacy scheduled database backups are migrated during the checkpointed browser
upgrade. The known root cron entry for `setup/backup_db.py` keeps its schedule
and runs `python -m heist.maintenance.database backup` with the preserved
installer configuration. The job pauses while the maintenance marker exists;
verified custom-format archives and checksums go to
`/var/backups/heist/database`. Root's complete original schedule is saved in the
private transaction and `root-crontab.json` beside the release backups. Recovery
restores that schedule and refuses to overwrite subsequent operator edits.
Unknown custom commands referring to the old backup script stop migration for
review. Other cron jobs remain unchanged. These local periodic database backups
supplement the separate full-platform checkpoints; copy them to the operator's
backup storage under the site's retention policy.


RC2 (`releases/0.4.0-rc.2.json`) declares the forward path from the deployed
Flask/React RC1 commit `2dc7a76`, alongside the original legacy baselines. It keeps
all published migration IDs and checksums, preserving the existing schema history.
The corrective release serializes network-reload lock acquisition with a bounded
wait. It submits each native task once, removes whole-provisioning automatic
replays and uses ownership-checked, resumable teardown for failed provisioning.
Uncertain native outcomes remain available for administrator reconciliation.
