# Challenge telemetry and research datasets

## What operators can see today

Instance inspection shows VM and agent status, recent command and process
events, the instance's networks, and shared sensor health. The event query is
limited to the current assignment and the most recent 15 minutes. A heartbeat
only confirms agent connectivity. Packet capture and command delivery are
shown as unverified until there is end to end evidence.

The administrator activity view also shows minute counts for received command
and process events. It uses the same assignment and time filters as the event
list. One event can count in both groups.

The research catalog records attempt metadata at activation and keeps it
when the VM is torn down. In an appliance rehearsal, apply migrations
`0018` through `0028` before setting `HEIST_RESEARCH_CATALOG_ENABLED=1`
on the web service. **Research attempts** shows eligible exercises for a
viewer or training operator, and links administrators to **Research settings** for retention and access grants.
Grants are per exercise. A recording deletion grant alone does not grant
permission to browse. Grant and revoke requests are audited.

Administrators can preview retention changes. Indefinite is the default.
A finite period starts at attempt end. The preview includes the number
of affected recordings and up to 25 attempt IDs. Changing the policy or
the set of affected recordings invalidates the preview. Users who have
view access and an explicit deletion grant can request removal of a closed
attempt's recording. Deletion remains pending until storage acknowledges it.

## Storage and collection for the integration rehearsal

- The storage-side `ResearchArchive` accepts a bounded stream from an
  authenticated collector integration, validates its checksum and payload,
  checks the current training preference again, and publishes only a verified
  zstd frame. It enforces a 256 GiB quota and a 100 GiB free-space reserve.
  PostgreSQL stores the retention policy. Use it on the archive VM's dedicated local
  research directory. Its process lock is local to that filesystem.
- `python3 -m heist.monitoring.grafana.hosts --datasource-uid UID` renders three
  host dashboards for review. The same utility can stage the dashboards with
  `--apply --environment FILE` using verified Grafana HTTPS. It preserves
  unowned dashboards. After the dashboards and real panel queries are
  verified, `HEIST_GRAFANA_HOST_DASHBOARDS=1` selects their UIDs in the
  monitoring inventory check.
- The storage-side `python3 -m heist.monitoring.research_cleanup` command
  processes one pending removal using a dedicated, certificate-verified
  database connection. Configure it on the backup storage VM with a private
  environment file and an absolute `DB_SSL_ROOT_CERT`. Grant its database
  login only schema usage and execution of `research_queue_expired_deletion`,
  `research_claim_deletion`, `research_complete_deletion`, and `research_chunk_exists`. Use the same
  dedicated research directory as the receiver. Failed removals stay pending
  and can be retried. The worker does not process backups or grades.
  The archive systemd templates assume the packaged runtime is installed in
  `/opt/heist-research/venv` and the research directory belongs to the dedicated
  `heist-research-archive` OS account.
- Use `python3 -m heist.monitoring.research_sender --manifest FILE --payload FILE`
  to stream a closed chunk from a reviewed collector. It sends a one-line JSON
  manifest followed by zstd at level 19, with no second source-side spool file.
  A chunk covers up to ten minutes and 64 MiB before compression. Host payloads
  use UTF-8 JSON Lines. Each event includes `at`, `kind`, and `summary`, with
  optional `command`. Packet payloads use PCAPNG.
- On the backup storage VM, restrict the collector key to the forced command
  `python3 -m heist.monitoring.research_receiver --environment FILE --directory PATH/research`
  with OpenSSH `restrict` and no interactive shell. Use a private environment
  file and a dedicated database login with certificate verification. Grant only
  usage of schema `api` and execution of `research_receive_policy`,
  `research_commit_chunk`, `research_packet_scope` and
  `research_commit_internal_packet`. Install zstd, capinfos and tshark on storage.
  Intake requires an explicit `HEIST_TRAINING_CAPTURE_ENABLED=1` in the receiver's
  environment. Require a zero exit status and a structured attempt/chunk receipt
  before removing the collector's closed file.
- The receiver checks the activated attempt, original participant preference
  revision, database VM or isolated network ID, chunk interval, payload format,
  record count and checksum. Activation before migration `0020` has no source
  binding. Shared DMZ networks are excluded. Migration `0027` snapshots
  assigned guest IP addresses at activation. The collector's capture filter
  requires both endpoints to belong to the same attempt and one endpoint to
  the observed network. VPN clients, shared infrastructure, external endpoints
  and unassigned addresses are excluded before capture. The storage receiver
  independently checks every frame before making the chunk readable.
  Packet captures from before this migration stay on private storage and are
  excluded from inspection and export. Attempts already active at migration
  time need a new activation to record packets under the new policy.
  Recording consumers must enumerate confirmed database receipts. A database
  failure after a file reaches storage leaves a private pending marker. The
  cleanup worker checks markers older than five minutes against PostgreSQL and
  removes files whose receipt did not commit.
- **Inspect recording** shows verified chunks, record counts, known loss,
  reporting versus assigned sources, and the first and last captured times.
  A dash means loss was unreported. Activity between the displayed times can
  still contain gaps. The inspection view uses exercise-scoped Viewer or
  Training Operator access and hides recording details after revocation or a
  deletion request.
- **Download private dataset** requires an explicit Training Operator grant
  for the attempt's exercise. The attempt must have ended at least 15 minutes
  earlier so the late-delivery window has closed. Storage rechecks the grant,
  participant preference, and deletion state before each chunk. It streams a
  single `.tar.zst` with packet captures, host events, and per-chunk manifests.
  The public API relays that stream over a distinct pinned SSH key. The export
  omits participant IDs from manifests. The contents may still contain secrets
  and identifiers and require review before publication.
- To rehearse export, configure OpenSSH `restrict` and a forced command for
  the web service's dedicated key on storage. The command is
  `python3 -m heist.monitoring.research_export --environment FILE --directory PATH/research`.
  Grant its database login schema usage and only `research_begin_export`
  and `research_export_authorized`. Enable `HEIST_RESEARCH_EXPORT_ENABLED=1`
  on storage and point the web service's `HEIST_RESEARCH_EXPORT_SSH_CONFIG`
  at a configuration based on `deploy/archive/config/research-export.ssh.example`.
  The recording page checks the export connection before starting the browser
  download. Deploy the storage worker and web API together so the storage
  worker understands this check. The download request creates an audit entry
  and streams the archive without creating a second copy.
- **Monitoring → Live host activity** shows the current 15-minute command and
  process window. A running challenge's monitoring page links to the same
  analysis scoped to that assignment. Live updates run every 15 seconds and
  can be paused while reviewing the chart and events.
- The one-shot collector can be rehearsed with
  `python3 -m heist.monitoring.research_collect --kind KIND --source ID --environment FILE --spool PATH --ssh-config FILE`.
  Use a private, bounded spool on the capture node and a separate DB login
  with schema usage and execute on `research_collect_source` and
  `research_packet_scope`. Packet capture
  requires dumpcap's narrowly scoped capture permissions. The collector
  compares guest TAPs and bridge membership against the current assignment,
  polls policy during the sample, and stops if the assignment changes.
  The host collector consumes a live, source-bound JSON Lines stream from a
  trusted adapter. Do not accept direct input from a student or trust a
  guest-supplied VM ID. Use a transport config based on
  `deploy/archive/config/research-receiver.ssh.example`. Failed samples leave
  a gap in coverage and are removed from the temporary spool.
- On the single Proxmox capture node, run
  `python3 -m heist.monitoring.research_schedule --environment FILE --spool PATH --ssh-config FILE`
  to follow active assignments automatically. Grant execute on
  `research_collect_active_networks` as well. The scheduler defaults to up
  to four concurrent captures and stops on a policy database failure. Each
  capture rechecks assignment and bridge membership. Rotation and transfer
  can leave gaps, and guest-to-guest frames may appear on both guest TAPs.

## Collection design

| Stream | Collection boundary | Output |
|---|---|---|
| Network packets | One collector per instance network. Observe guest-facing switch ports, including same-bridge traffic. Record the interface and direction and use a defined policy for duplicates when one frame crosses two observed ports. | Rotated PCAPNG with full frame lengths, timestamps and packet/drop counters. |
| Network analysis | Run Zeek and Suricata against the same closed captures in separate, isolated jobs. | Zeek protocol logs and Suricata EVE, each linked to the capture checksum and analyzer version. |
| Host activity | Linux audit process execution and authentication, Windows process creation and PowerShell logging. Send events off guest through authenticated collectors. | UTC events with instance, guest, process and event IDs. Record unsupported event classes and queue or agent gaps. |
| Platform security | Keep existing shared monitoring for the VPN, DMZ and backend while measuring what each sensor sees. | Operational alerts and platform diagnostics. |

A shared sensor has a purpose when it protects a different boundary. VPN
sees student ingress, DMZ sees external challenge traffic, and backend covers
platform services. The same flow may appear at several points. Check actual
interface and direction coverage before consolidating a service. Research
network records come from the assigned instance, with no attribution based
solely on virtual IP addresses or shared post-NAT traffic.

Measure IPv4, IPv6, ARP, VPN-to-guest, guest-to-guest and DMZ paths. A guest
with administrator access can interfere with its own auditing. Process
execution events also miss shell builtins, and packet capture cannot see
inside encrypted traffic. Document each gap in the dataset rather than
advertising complete or lossless coverage.

## Archive and publish

- Start capture at assignment activation and close it before the instance
  loses its network or host identity. Bind each stream to instance ID,
  assignment generation, template revision, VM/network ID and UTC interval.
- Apply training exclusions before writing packets or command records for
  research. Stop on revocation, stale policy, ambiguous attribution, or
  unavailable storage. Operational monitoring has its own purpose and rules.
- Use a private spool with a quota, storage reserve, and rotation by both
  age and size. Verify closed files with checksums, parse them independently,
  and record loss and archive-delivery receipts. Keep identity lineage in a
  separate private store.
- Recheck eligibility at export. Review payloads and command fields for
  credentials, identifiers, and third-party data. Publish an approved
  derivative with documented filtering, labels and known gaps. Keep
  sessions and related scenarios together when splitting training and
  evaluation data.

See the [training preference controls](TRAINING-DATA.md) and
[monitoring acceptance matrix](../testing/MONITORING.md). Before enabling research capture on production, verify that network scheduling follows activation and teardown, verify each guest contributes authenticated Wazuh events, and run the
acceptance matrix on an appliance with simultaneous disposable assignments and
a source reuse cycle. Verify that same-bridge guest traffic is recorded and
that VPN ingress and egress are absent from the research capture. Confirm that opt-out stops delivery, storage confirms deletion, Viewer
downloads fail, and Training Operator archives can be validated with zstd.
Stage and validate the host-only Grafana panels separately from the native
attempt views. The drive that holds production VM disks is unsuitable as a
packet capture spool.

## Enable packet and host collection together

1. Apply the release migrations through `0028` and deploy the same source
   and Python runtime under `/opt/heist-research` on the Proxmox, Wazuh manager,
   and backup storage hosts. Use separate database logins for packet discovery,
   host events, receipt, deletion, and export. Assign only the routines in
   `deploy/monitoring/config/research-db-grants.sql` and validate PostgreSQL TLS
   from each role. Provision pinned SSH configs and forced commands on storage
   as documented above.
2. On Proxmox, configure `HEIST_RESEARCH_BIND_WAZUH=1` for lab warmup and give
   it the certificate-verified Wazuh inventory credentials. Warmup pins the
   manager-issued ID and registration time before exposing the lab. If the
   manager cannot confirm enrollment, the lab can still start and its host
   recording shows a coverage gap. Refresh warmed instances to exercise the
   new binding. Confirm the Wazuh manager prevents automatic replacement of
   existing agents by another enrollment and protect enrollment credentials.
3. On the manager, expose its local Wazuh alerts directory through a read-only
   mount at `/var/lib/heist-wazuh-readonly/alerts`. Give the dedicated
   `heist-research-hosts` service account read access through log rotation.
   The collector starts at the end of `alerts.json`, follows rotations,
   compares the manager's ID and registration time with the activation
   snapshot, and sends only bounded, eligible records. Configure
   `heist-research-hosts.service` on the manager and
   `heist-research-packets.service` on Proxmox with separate credentials and
   private runtime directories. Set `HEIST_TRAINING_CAPTURE_ENABLED=1`
   explicitly in the two collectors and storage receiver after staging.
4. In heiST, use **Platform status → Data** to check how many eligible sources
   uploaded in the past five minutes. Check the per-attempt **Inspect recording**
   view for host and packet counts before exporting. A configured download
   connection is distinct from a successful private export. Test Viewer and
   Training Operator accounts separately.

The accepted Wazuh feed covers matching Bash command, process creation,
authentication, and PowerShell alerts. For independent
Linux process events, install auditd in the trusted guest image and run the
staged `enable_process_audit.sh` during image preparation. Deploy the matching
manager rule, then verify both an interactive shell command and an executable
launch. This rule captures login-session execution events. Existing images
need a refresh to gain that source. Wazuh rule selection,
guest tampering, queue loss, and collector restarts can create gaps. The host
bridge does not backfill the old operational log archive. The packet collector
reports its capture coverage on supported direct guest TAPs. Shared DMZ capture
remains operational telemetry.

### Replay the same capture in Zeek and Suricata

Extract a private `.tar.zst` export on an authorized analysis node such as a
workstation with a dedicated scratch directory under `/mnt/data`. Use the
`research_analyze` module with a packet chunk directory containing
`manifest.json` and `payload.pcapng`. Supply the local `sha256:` Docker
image ID and a new `.tar.zst` destination. For Suricata also supply the
included `deploy/monitoring/config/research-suricata.yaml` and a reviewed
rules file.

```bash
python3 -m heist.monitoring.research_analyze --chunk "$chunk" \
  --engine zeek --image "$zeek_image_id" --output "$zeek_archive"
python3 -m heist.monitoring.research_analyze --chunk "$chunk" \
  --engine suricata --image "$suricata_image_id" --output "$suricata_archive" \
  --configuration deploy/monitoring/config/research-suricata.yaml --rules "$rules"
```

Replay verifies the export's capture checksum, runs in a network-disabled
container, and records the analyzer version, image, input hash, and rules/configuration hashes
with the results. Install separate host-only Grafana views after checking their
datasource queries. Keep existing operational sensors until their boundary
coverage has been measured.

## Investigate traffic and host activity in heiST

In **Running challenges**, open the active instance. Its Overview, Topology
and Operations views show assignment, network and lifecycle details. Select
**Challenge monitoring** to investigate traffic and host activity.
Breadcrumbs link back to the instance and list. The network view follows the latest verified packet chunk over
authenticated HTTPS every 10 seconds. Choose a chunk or pause live updates to
inspect a fixed page. **Live host activity** refreshes every 15 seconds
from the instance-scoped operational index. **Recorded host events** reads
from the verified archive, like the network view. Recorded streams still
honor training exclusions. Upload rotation and transfer introduce delay, so
the newest verified packet can precede the current time. No shared or
post-NAT traffic is used to fill the gap.

From **Research attempts**, open a recording and select **Open monitoring**.
Admins and exercise-scoped Viewers can inspect verified recordings.
Training Operators can export under their separate grant. Access to the
packet or event page is checked on every request and again after the storage
worker has read it. Opt-out, revocation and pending deletion invalidate
inspection. Packet views decode frame, interface, endpoint, transport, DNS
query and TLS server-name metadata. Raw packet bytes remain in the private
recording. ShadCN charts show a timeline or breakdown of the displayed rows.
Filter the entire selected packet chunk by protocol, exact IP address or
port. Table search and ordering apply within each loaded page.

Apply migrations `0026` and `0027` and configure the dedicated storage inspection role
using `deploy/monitoring/config/research-db-grants.sql` with the
`inspection_role` role name. Use a separate
pinned SSH key with OpenSSH `restrict` and a forced command on storage:

```bash
python3 -m heist.monitoring.research_inspect --environment /etc/heist/archive/research-inspect.env \
  --directory /var/lib/heist-archive/research --scratch /var/lib/heist-research-inspection
```

Install tshark and zstd on storage. Provide a private environment file for
the restricted DB login and set `HEIST_RESEARCH_INSPECT_ENABLED=1`. The
scratch directory must belong to the unprivileged archive service user. It
holds at most one temporary decoded chunk at a time. The web service's
`HEIST_RESEARCH_INSPECT_SSH_CONFIG` should point to a configuration based
on `deploy/archive/config/research-inspect.ssh.example`. Test with a
disposable active attempt and verify that another exercise's Viewer, an
ordinary student, and an opted-out participant's recording cannot be read.

### Reduce detector noise before changing engines

Use Zeek for protocol and connection context and use a small Zeek Notice
policy for rules the team can explain and tune. Keep Suricata at the
boundaries where signature detection is needed. The
`research-suricata-alerts.yaml` replay profile emits rule-match alerts
without duplicate protocol and flow logs. Compare events per capture,
duplicate alert rate, rule provenance and detection coverage on the same
verified capture before changing live sensor settings. [Zeek Notice
framework](https://docs.zeek.org/en/v7.2.2/frameworks/notice.html) ·
[Suricata EVE output](https://docs.suricata.io/en/suricata-8.0.0/output/eve/eve-json-output.html)

If replacing the signature engine, compare **Snort 3** on the same captures
and reviewed rules. If the primary gap is full session and byte-level
search, evaluate **Arkime** separately. It indexes sessions and can provide
full PCAP drill-down. Account for the extra index and access controls before
adding it alongside the heiST archive. [Snort 3 rule guide](https://docs.snort.org/rules/) ·
[Arkime session and packet inspection](https://arkime.com/)

## Manage collection from heiST

After migration `0028`, administrators can open **Settings → Research settings → Collection** or follow
**Research settings** from **Platform status → Data governance**. Exercise grants
are managed in **Settings → Access and roles → Current research grants**. Packet and host-event collection can be paused independently.
Pausing stops new receipts and source collection for that stream. Resuming
accepts data from the new policy timestamp onward. Existing recordings remain
subject to retention, deletion, and access settings. Policy changes are audited
with the administrator, stream, timestamp, and revision.

The controls govern the research pipeline. The existing environment enablement,
storage reserve, eligible challenge scope, and participant preferences still
apply. Inspection and export configuration use the deployment's SSH settings.
Host logs used by operational monitoring remain governed by their own policy.
