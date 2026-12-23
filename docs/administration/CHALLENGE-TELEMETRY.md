# Challenge telemetry and research datasets

## What operators can see today

Instance inspection shows VM and agent status, recent command and process
events, the instance's networks, and shared sensor health. The event query is
limited to the current assignment and the most recent 15 minutes. A heartbeat
only confirms agent connectivity. Packet capture and command delivery are
shown as unverified until there is end to end evidence.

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
[monitoring acceptance matrix](../testing/MONITORING.md). The collector,
private storage and release review must be exercised with simultaneous
disposable assignments and a reuse cycle before enabling research capture
on production. The drive that holds production VM disks is unsuitable as a
packet capture spool.
