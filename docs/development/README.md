# Maintaining heiST

Use `bin/heist --help` for the explicit command registry. Service wrappers in
`bin/` remain stable; the installer no longer creates a command for every script
it discovers. Production updates use the release controller, separate from the
clean-host installer.

| Location | Responsibility |
|---|---|
| `heist/cli.py` | Explicit administrator/service command dispatch |
| `heist/config.py`, `files.py`, `remote.py` | Database settings, durable private files/locking, trusted SSH |
| `heist/rollout/` | Release plans, transaction/recovery policy, PVE and web adapters |
| `heist/maintenance/` | Verified SQL backups and explicit database restores |
| `heist/installer/` | Installer bootstrap, configuration interface and provisioning |
| `heist/api/` | Public and authenticated internal HTTP boundaries |
| `heist/platform/` | Challenge, image, pool, user/VPN and operations services |
| `heist/infrastructure/` | Database, Proxmox, networking and guest adapters |
| `heist/monitoring/` | Monitoring provisioning and packaged resources |
| `frontend/` | React UI source, themes and browser API client |
| `deploy/web/` | Apache proxy and Gunicorn deployment templates |
| `tools/challenges/`, `tools/images/`, `tools/maintenance/` | Explicit operator helpers, separate from runtime packages |
| `releases/` | Versioned manifests and immutable SQL migrations |
| `tools/local/` | Workstation appliance lifecycle and explicit disposable rehearsals |
| `tests/` | Portable regressions and explicitly enabled infrastructure checks |

Keep generated metadata, environments, credentials, VM disks and release bundles
outside Git. Keep private appliance data under one external build root such as
`/mnt/data/heist-builds`. See [local testing](../testing/LOCAL-APPLIANCE.md),
[test commands](../testing/README.md) and [updates/recovery](../administration/UPDATES.md).

## Deploying a release

Run the relevant application tests, commit the changes on `dev`, and use
`tools.build.release deploy` to build and deploy that commit. Keep published SQL
migrations immutable and append new migrations in order. Keep student, account,
and grade tables in the release's protected-data declaration.

```mermaid
flowchart LR
    A[Review pinned plan] --> B[Preflight]
    B --> C[Gate public access and writers]
    C --> D[Take and verify PostgreSQL backup]
    D --> E[Deploy and migrate]
    E --> F[Verify health and protected data]
    F --> G[Durable commit]
    G --> H[Resume service]
    E -->|Deployment or migration failure| R[Keep maintenance for recovery]
    G -->|Interruption| S[Finish service restoration]
    S --> H
```

The fresh installer changes the host and is not an update command. For a local
installation rehearsal, take a stopped standalone appliance checkpoint first;
restore by cloning that checkpoint into a new work directory. Physical host
OS/network recovery needs its own tested backup/console procedure.

See [frontend development and release artifacts](FRONTEND.md) and the
[operator tools](../operator-tools/README.md). All current development is consolidated
on `dev`; the earlier feature branches are already ancestors of that branch.

Private settings belong in `config/installer.env` and `config/backend.env`.
Existing installations may retain their original private paths: the environment
loader reads them in place and translates packaged resource paths without
copying credentials or moving private keys.

See [administrator operations](../administration/README.md), [archive VM setup](../administration/LOG-ARCHIVING.md)
and the [complete verification concept](../testing/TEST-CONCEPT.md).
