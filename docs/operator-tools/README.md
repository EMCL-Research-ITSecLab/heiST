# Operator tools

Run these commands from the repository root. They are explicit workstation tools;
importing an application package never starts them.

| Task | Command |
|---|---|
| Import a challenge YAML and its images | `python3 -m tools.challenges --help` |
| Update a challenge in place | `python3 -m tools.challenges --update ID --file challenge.yaml --url https://heist.example --username admin` |
| Configure/build a VM image | `python3 -m tools.images --help` |
| Convert an existing VM to OVA | [Conversion guide](ova-conversion.md) |
| Replicate closed logs or verified database backups | `python3 -m tools.maintenance.replicate --help` |
| Build a frontend release artifact | `python3 -m tools.frontend --help` |
| Run an isolated heiST appliance | [Local appliance guide](../testing/LOCAL-APPLIANCE.md) |

Challenge imports use the public HTTPS web origin, trusted CA verification and a
normal administrator session. Supply `--url`, `--username`, and `--ca-file` when
using the lab CA; enter the password at the prompt. Images and challenge creation
use that same origin. There is no default administrator password. The helpers now use Flask `/api/`
endpoints and rotate their CSRF header after login. Uploads stream raw server-sized
chunks, seal the transfer, then wait for a confirmed `READY` artifact before
creating an exercise. A pending or uncertain result retains the receipt and is
not retried as a second upload. Declare `guest_os: windows` in a YAML machine entry
for Windows artifacts; Linux is the default. Redirects and unverified TLS are
refused.

For `--update`, keep the existing VM names in your YAML. Paths in `ova_path`
are relative to the YAML file. Omit a VM's `ova_path` to reuse its named library
image, or pass `--skip-upload` to reuse all named images. The command uploads
replacements under versioned names, rebuilds the machine templates for the
same challenge ID, and retires superseded images after the rebuild succeeds.
Images shared with other challenges stay available. The YAML's `is_active`
sets availability after the rebuild. If omitted, the current setting is kept.

If the challenge has instances, set its pool target to zero and let the
instances finish before running the update. Restore the desired pool target
afterward. If the machine rebuild fails after the configuration is saved,
the challenge stays paused and heiST records the job for reconciliation.
The command prints the upload receipts and staged image names.

Image building requires the explicit `--execute` option. Keep output under
`HEIST_BUILD_ROOT`, normally `/mnt/data/heist-builds`, rather than the source tree.
The log archiver checks SSH host keys and downloaded checksums. Copying is the
default; `--remove-remote` explicitly removes a verified, unchanged remote log archive.
Database generations are copied atomically with their integrity metadata and are
never removed from the source by replication. See the
[archive service setup](../administration/LOG-ARCHIVING.md).
