#!/usr/bin/env bash
# Run during trusted Linux image preparation, with auditd already installed.
set -euo pipefail

command -v augenrules >/dev/null
test -d /etc/audit/rules.d
test -f /var/ossec/etc/ossec.conf

pending=$(mktemp /etc/audit/rules.d/.heist-exec.XXXXXX)
trap 'rm -f -- "$pending"' EXIT
case "$(uname -m)" in
    x86_64)
        printf '%s\n' '-a always,exit -F arch=b64 -S execve -S execveat -F auid!=unset -k heist_exec' \
            '-a always,exit -F arch=b32 -S execve -S execveat -F auid!=unset -k heist_exec' > "$pending"
        ;;
    aarch64)
        printf '%s\n' '-a always,exit -F arch=b64 -S execve -S execveat -F auid!=unset -k heist_exec' > "$pending"
        ;;
    *)
        echo 'heiST process auditing requires a reviewed audit architecture' >&2
        exit 1
        ;;
esac
install -m 0600 "$pending" /etc/audit/rules.d/60-heist-exec.rules
augenrules --load

if ! grep -Eq '<location>[[:space:]]*/var/log/audit/audit\.log[[:space:]]*</location>' /var/ossec/etc/ossec.conf; then
    cat >> /var/ossec/etc/ossec.conf <<'XML'

<ossec_config>
  <localfile>
    <log_format>audit</log_format>
    <location>/var/log/audit/audit.log</location>
  </localfile>
</ossec_config>
XML
fi
systemctl restart wazuh-agent
