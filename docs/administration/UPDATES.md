# Scheduled maintenance updates

Routine updates of the installed Flask application take a verified PostgreSQL
dump, deploy the pinned frontend and backend, apply migrations, and check
readiness before reopening writes. Application workers pause briefly during
maintenance. The VMs, VPN, and ready challenge pools continue running, and
the backup directory receives a verified database dump.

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
maintenance. The apply preflight also checks platform health and available
backup storage. An exit code of zero from the background shell only confirms
process launch; check the run status for the actual deployment result. Do not
start a second apply after an error. Inspect the transaction first; the existing
`upgrade resume` recovery is available through `--action resume` after review.

## Recovering existing full-platform transactions

The following procedures apply to older full-platform journals and their
checkpoints. New updates of an installed Flask application use the PostgreSQL
backup workflow above. Use the original deployment configuration when
recovering an existing transaction. Leave the existing checkpoint files in
place until recovery is complete.

### Historical transaction and recovery behavior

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


## Historical template and source-image checkpoints

Full-platform checkpoints include registered stopped template VMs and opaque host image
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

## Review installer settings from the administrator UI

**Settings → Installation** uses the installer wizard's field definitions. Saving
creates a revisioned draft on the platform host. Existing credentials stay
write-only in the UI. **Use installer value** removes a saved draft override.

An operator can export the latest draft to a new private file on the platform
host and review it alongside the current installer configuration.

```sh
python3 -m heist.installer.settings_draft --output /root/installer-review.env
```

The draft changes installation inputs. Apply reviewed changes through the
deployment or service-specific configuration procedure. An installer value for
a database host, bridge, port, or credential can require coordinated changes on
several machines.
