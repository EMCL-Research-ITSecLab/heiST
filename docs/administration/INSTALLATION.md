# Installation and configuration

Choose the workflow that matches the system you are working on.

| Goal | Where to start |
| --- | --- |
| Review or prepare installer inputs | Use the configuration editor below. |
| Run a clean installation rehearsal | Follow the [disposable appliance guide](../testing/LOCAL-APPLIANCE.md). |
| Update an existing Flask installation | Use [updates and recovery](UPDATES.md) with the reviewed deployment configuration and a verified PostgreSQL backup. |
| Prepare workstation build inputs | See [offline browser runtime](OFFLINE-RUNTIME.md) and [frontend releases](../development/FRONTEND.md). |

## Edit installer inputs

From the checkout, run the interactive editor.

```sh
bin/heist install configure
```

Simple mode groups the common Proxmox inputs. Advanced mode shows network, VM,
database, web, and monitoring settings. The editor saves private installer
settings, normally at `config/installer.env`. Existing deployments can use a
different private environment file. Editing the configuration does not provision
a host. See the [release acceptance criteria](../testing/TEST-CONCEPT.md) and
the [validation record](../validation/rollouts.md) for the clean-host admission
status.

On a running platform, administrators can use **Settings → Installation** to
edit the same fields. The browser stores a draft and accepts replacement
credentials without displaying the existing ones. Follow the [operator review
and deployment procedure](UPDATES.md#review-installer-settings-from-the-administrator-ui)
to export and review the draft before applying it.

## Operate the installed platform

Configure signup availability and account roles through **Settings**. Publish
exercises after their guest images and network definitions have been reviewed.
Use [platform management](MANAGEMENT.md) for artifact intake, pool policies,
and running instance actions. The [monitoring guide](MONITORING.md) explains how
to verify service health, telemetry delivery, and the archive independently.
