# Host heiST

heiST uses a Proxmox VE host to run isolated challenge VMs and supporting
services. Start with the path that matches the infrastructure you have.

| Starting point | Workflow |
| --- | --- |
| I want to try heiST before hosting a course | Use an existing course deployment or ask an appliance owner for a matching private evaluation appliance. The [local appliance guide](../testing/LOCAL-APPLIANCE.md) explains how to run it in isolation. |
| I have an installed Flask/React heiST deployment | Follow [updates and recovery](UPDATES.md). Start with a deployment plan and a verified PostgreSQL backup. |
| I have a blank Proxmox host | Plan the network and storage and prepare inputs using the configuration editor below. The fresh-install command is currently gated. |

```{important}
The current checkout supports preparing installation settings. Executing
`bin/heist install apply` stops before provisioning. The repository provides
source code. Evaluation appliance images and their matching access material
must come from the appliance owner. Check the [rollout validation record](../validation/rollouts.md)
for the scope of accepted deployments.
```

## Plan the deployment

| Component | Purpose and decisions to make |
| --- | --- |
| Proxmox VE host | Runs the platform API and provisions labs. Choose the node, VM storage, compute capacity and an administrator access path. Size for both infrastructure guests and concurrent labs. |
| Web VM | Serves the React UI and browser API. Allocate a hostname, HTTPS certificate and the student-facing endpoint. |
| PostgreSQL VM | Stores accounts, challenge metadata and grades. Plan private connectivity, service credentials and independent, restorable backups. |
| VPN and lab networks | Students reach their assigned networks through OpenVPN. Pick management, VPN and challenge ranges that do not overlap one another or expected client routes. See [VPN transport](VPN.md). |
| Monitoring and archive | The monitoring VM provides infrastructure and sensor health. Plan private management access and an independent destination for archives or optional research storage. See [monitoring](MONITORING.md) and [log archiving](LOG-ARCHIVING.md). |

The [architecture guide](../development/ARCHITECTURE.md) shows where the public
web service, database, VPN and privileged platform API sit. Keep a private inventory
of hostnames, addresses, VM IDs, storage targets and trusted SSH host keys.

## Prepare installer settings

On a workstation with Git and Python 3.12 with virtual environment support,
clone the `dev` branch to follow these instructions and open the interactive
configuration editor. The wizard can run on your workstation before you have
a Proxmox host ready.

```sh
git clone --branch dev https://github.com/EMCL-Research-ITSecLab/heiST.git
cd heiST
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install rich python-dotenv
bin/heist install configure
```

Simple mode groups common Proxmox inputs. For all network, VM, database, web
and monitoring fields, select Advanced in the editor or run
`bin/heist install configure --mode advanced`. Review the example addresses
and paths against your inventory. The editor normally saves private settings
at `config/installer.env`. Keep the file outside version control.

On an existing platform, **Settings → Installation** edits the same fields as a
draft. To use the draft, follow the [operator review and deployment procedure](UPDATES.md#review-installer-settings-from-the-administrator-ui).
The draft can accept new credentials without displaying existing ones.

## Verify the platform before opening a course

1. Confirm the web URL and certificate work from a student's network. Sign in
   as an administrator and review **Platform status** for service, backup and
   capacity evidence.
2. Test registration if you intend to use lecture codes. Review the legal
   links and signup policy in [administrator operations](README.md#registration-and-legal-pages).
3. Publish a small [test challenge](first-course.md). With an ordinary student
   account, download the VPN profile, launch the lab, reach its entry service,
   submit a flag and stop the instance. Confirm cleanup in **Running challenges**.
4. Review [monitoring and delivery evidence](MONITORING.md) and verify that the
   database backup can be restored in isolation. If you plan to record attempts,
   review [collection, access and retention](CHALLENGE-TELEMETRY.md) first.

For day-to-day operations, use [platform management](MANAGEMENT.md). For updates
to an installed system, use [updates and recovery](UPDATES.md).
