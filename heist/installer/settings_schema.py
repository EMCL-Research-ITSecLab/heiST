"""Installer fields shared by the terminal editor and administrator settings."""
from dataclasses import dataclass
import ipaddress

from heist import legal


@dataclass(frozen=True)
class FieldSpec:
    name: str
    label: str
    kind: str = "text"
    default: str = ""
    description: str = ""
    secret: bool = False
    required: bool = True
    example: str = ""


@dataclass(frozen=True)
class SectionSpec:
    title: str
    subtitle: str
    fields: list[FieldSpec]


DEFAULTS = {
    # Core Proxmox / installer values
    "PROXMOX_HOST": "10.0.0.1",
    "PROXMOX_USER": "root@pam",
    "PROXMOX_PASSWORD": "",
    "PROXMOX_PORT": "8006",
    "BACKEND_PORT": "8000",
    "PROXMOX_INTERNAL_IP": "10.0.3.4",
    "PROXMOX_EXTERNAL_IP": "10.0.3.4",
    "PROXMOX_HOSTNAME": "pve",
    "UBUNTU_BASE_SERVER_URL": "https://heibox.uni-heidelberg.de/f/004597b1f84040f79dbf/?dl=1",

    # Paths / database / webserver
    "DATABASE_FILES_DIR": "/root/heiST/database",
    "DATABASE_NAME": "heist",
    "DATABASE_USER": "postgres",
    "DATABASE_PASSWORD": "",
    "DATABASE_PORT": "5432",
    "DATABASE_HOST": "10.0.0.102",
    "WEB_DEPLOYMENT_FILES_DIR": "/root/heiST/deploy/web",
    "WEBSERVER_USER": "www-data",
    "WEBSERVER_GROUP": "www-data",
    "WEBSERVER_ROOT": "/var/www/html",
    "WEBSERVER_HOST": "10.0.0.101",
    "WEBSERVER_HTTP_PORT": "80",
    "WEBSERVER_HTTPS_PORT": "443",
    "BACKEND_FILES_DIR": "/root/heiST/heist/platform",
    "WEBSERVER_DATABASE_USER": "api_user",
    "WEBSERVER_DATABASE_PASSWORD": "",
    "WEBSITE_ADMIN_USER": "admin",
    "WEBSITE_ADMIN_PASSWORD": "",
    "BACKEND_AUTHENTICATION_TOKEN": "",
    "LECTURE_SIGNUP_TOKEN": "",
    "HEIST_IMPRINT_URL": legal.IMPRINT_URL,
    "HEIST_PRIVACY_URL": legal.PRIVACY_URL,
    "HEIST_TERMS_URL": legal.TERMS_URL,
    "HEIST_LEGAL_VERSION": legal.LEGAL_VERSION,

    # Networking / VPN / VM import
    "OPENVPN_SUBNET": "10.64.0.0/16",
    "OPENVPN_SERVER_IP": "10.64.0.1",
    "BACKEND_NETWORK_SUBNET": "10.0.0.1/24",
    "BACKEND_NETWORK_ROUTER": "10.0.0.1",
    "BACKEND_NETWORK_DEVICE": "vrt_backend",
    "BACKEND_NETWORK_HOST_MIN": "10.0.0.2",
    "BACKEND_NETWORK_HOST_MAX": "10.0.0.254",
    "DATABASE_MAC_ADDRESS": "0E:00:00:00:00:01",
    "WEBSERVER_MAC_ADDRESS": "0E:00:00:00:00:02",
    "CHALLENGES_ROOT_SUBNET": "10.128.0.0",
    "CHALLENGES_ROOT_SUBNET_MASK": "255.128.0.0",
    "MONITORING_VPN_INTERFACE": "ctf_monitoring",
    "MONITORING_DMZ_INTERFACE": "dmz_monitoring",
    "MONITORING_HOST": "10.0.0.103",
    "MONITORING_VM_ID": "9000",
    "WAZUH_API_PORT": "55000",
    "WAZUH_API_USER": "wazuh-wui",
    "WAZUH_API_PASSWORD": "MyS3cr37P450r.*-",
    "WAZUH_ENROLLMENT_PASSWORD": "",
    "WAZUH_NETWORK_DEVICE": "vrtmon",

    # Monitoring / VM / observability
    "MONITORING_FILES_DIR": "/root/heiST/heist/monitoring",
    "MONITORING_VM_NAME": "monitoring-vm",
    "MONITORING_VM_MAC_ADDRESS": "0E:00:00:00:00:03",
    "MONITORING_VM_MEMORY": "10240",
    "MONITORING_VM_CORES": "2",
    "MONITORING_VM_DISK": "32G",
    "MONITORING_VM_USER": "ubuntu",
    "MONITORING_VM_PASSWORD": "",
    "PROXMOX_LVM_STORAGE": "local-lvm",
    "WEBSERVER_VM_MEMORY": "16384",
    "WEBSERVER_VM_CORES": "4",
    "DATABASE_VM_MEMORY": "32768",
    "DATABASE_VM_CORES": "4",
    "CHALLENGE_VM_CPU_TYPE": "kvm64",
    "PROXMOX_SSH_KEYFILE": "/root/.ssh/id_rsa",
    "PROXMOX_EXPORTER_TOKEN_NAME": "pve_exporter_token",
    "WAZUH_NETWORK_DEVICE_IPV6": "fd12:3456:789a:1::1",
    "WAZUH_NETWORK_DEVICE_CIDR": "64",
    "WAZUH_NETWORK_SUBNET": "fd12:3456:789a:1::/64",
    "WAZUH_MANAGER_IPV6": "fd12:3456:789a:1::101/64",
    "CLOUD_INIT_NETWORK_DEVICE": "vmbr-cloud",
    "CLOUD_INIT_NETWORK_DEVICE_IP": "10.32.0.1",
    "CLOUD_INIT_NETWORK_DEVICE_CIDR": "20",
    "CLOUD_INIT_NETWORK_SUBNET": "10.32.0.0/20",
    "MONITORING_DNS": "clickhouse.local",
    "BACKEND_LOGGING_DIR": "/var/log/backend",
    "GRAFANA_PORT": "3000",
    "GRAFANA_USER": "admin",
    "GRAFANA_PASSWORD": "",
    "GRAFANA_FILES_SETUP_DIR": "/root/heiST/heist/monitoring/grafana",
    "GRAFANA_FILES_DIR": "/etc/grafana",
    "PROMETHEUS_PORT": "9090",
    "POSTGRES_EXPORTER_PORT": "9187",
    "POSTGRES_EXPORTER_PASSWORD": "",
    "PROXMOX_EXPORTER_PORT": "9221",
    "MONITORING_VM_EXPORTER_PORT": "9100",
    "DATABASE_VM_EXPORTER_PORT": "9100",
    "WEBSERVER_VM_EXPORTER_PORT": "9100",
    "WEBSERVER_APACHE_EXPORTER_PORT": "9117",
    "PROXMOX_NODE_EXPORTER_PORT": "9101",
    "WAZUH_MANAGER_PORT": "9200",
    "WAZUH_DASHBOARD_USER": "kibanaserver",
    "WAZUH_DASHBOARD_PASSWORD": "",
    "WAZUH_INDEXER_USER": "admin",
    "WAZUH_INDEXER_PASSWORD": "",
    "WAZUH_REGISTRATION_PORT": "1515",
    "WAZUH_COMMUNICATION_PORT": "1514",
    "WAZUH_FILE_DIR": "/root/heiST/heist/monitoring/wazuh",
    "CLICKHOUSE_HTTPS_PORT": "8443",
    "CLICKHOUSE_NATIVE_PORT": "9440",
    "CLICKHOUSE_USER": "default",
    "CLICKHOUSE_PASSWORD": "",
    "CLICKHOUSE_SQL_DIR": "/root/heiST/heist/monitoring/clickhouse/sql",
    "VECTOR_FILES_DIR": "/root/heiST/heist/monitoring/vector",
    "VECTOR_DIR": "/etc/vector",
    "SURICATA_LOG_DIR": "/var/log/suricata",
    "SURICATA_FILES_DIR": "/etc/suricata",
    "SURICATA_RULES_DIR": "/var/lib/suricata/rules",
    "ZEEK_SITE_DIR": "/opt/zeek/share/zeek/site",
    "LOGROTATE_CONFIG_DIR": "/etc/logrotate.d",
    "ROTATE_DAYS": "90",
    "PCAP_ROTATION_INTERVAL": "*/15",
    "DNSMASQ_BACKEND_DIR": "/etc/dnsmasq-backend",
    "SSL_TLS_CERTS_DIR": "/root/heiST/heist/installer/certs",
    "PVE_EXPORTER_DIR": "/etc/pve-exporter",
    "IPTABLES_FILE": "/etc/iptables-backend/iptables.sh",
}

SIMPLE_KEYS = [
    "PROXMOX_HOSTNAME",
    "PROXMOX_PASSWORD",
    "PROXMOX_INTERNAL_IP",
    "PROXMOX_EXTERNAL_IP",
]


def field(name: str, label: str, kind: str = "text", *, description: str = "", secret: bool = False, required: bool = True, example: str = "") -> FieldSpec:
    return FieldSpec(
        name=name,
        label=label,
        kind=kind,
        default=DEFAULTS.get(name, ""),
        description=description,
        secret=secret,
        required=required,
        example=example,
    )


SIMPLE_SECTION = SectionSpec(
    title="Simple setup",
    subtitle="Only the five values most users need to change.",
    fields=[
        field(
            "PROXMOX_HOSTNAME",
            "Proxmox node name",
            "hostname",
            description="The node name shown in the Proxmox UI and used by the API. Usually this is the Proxmox host's short hostname, for example `pve`.",
            example="pve",
        ),
        field(
            "PROXMOX_PASSWORD",
            "Proxmox password",
            "secret",
            secret=True,
            description="The password for the Proxmox account used by the installer. This should be the password you would normally use to log in to the Proxmox web UI or API.",
        ),
        field(
            "PROXMOX_INTERNAL_IP",
            "Proxmox internal IP",
            "ip",
            description="The IP address where Proxmox receives traffic on. May differ from the IP users connect to, if your Proxmox host is located inside a NAT network.",
            example="10.0.3.4",
        ),
        field(
            "PROXMOX_EXTERNAL_IP",
            "Proxmox external IP",
            "ip",
            description="The IP address that users or VPN clients should reach from the outside. This is the IP address that will be embedded in generated OpenVPN configs.",
            example="10.0.3.4",
        ),
        field(
            "WEBSITE_ADMIN_PASSWORD",
            "Website admin password",
            "secret",
            secret=True,
            description="Password for the admin account of the web application. This is used to log in to the challenge website and should be something secure."
        ),
    ],
)
ADVANCED_SECTIONS = [
    SectionSpec(
        title="Proxmox Control Plane and Host Access",
        subtitle="Configure Proxmox endpoint identity, API authentication, storage targets, and SSH access used during orchestration.",
        fields=[
            field("PROXMOX_HOST", "Proxmox host", "ip_or_host", description="The hostname or IP address of the Proxmox node or cluster entry point.", example="10.0.0.1"),
            field("PROXMOX_USER", "Proxmox user", description="The account used for API calls. The default is usually `root@pam`.", example="root@pam"),
            field("PROXMOX_PASSWORD", "Proxmox password", "secret", secret=True, description="Password for the Proxmox user above. The installer uses it to create API tokens and configure the host."),
            field("PROXMOX_PORT", "Proxmox API port", "port", description="The HTTPS API port for Proxmox. In most installations this is `8006`.", example="8006"),
            field("PROXMOX_HOSTNAME", "Proxmox node name", "hostname", description="The node name shown in the Proxmox UI and used by the API. Usually this is the Proxmox host's short hostname, for example `pve`.", example="pve"),
            field("PROXMOX_LVM_STORAGE", "Proxmox image storage", description="Existing image storage; directory storage is supported too.", example="local-lvm"),
            field("PROXMOX_SSH_KEYFILE", "Proxmox SSH key file", "path", description="Path to the SSH private key used by auxiliary monitoring scripts.", example="/root/.ssh/id_rsa"),

        ],
    ),

    SectionSpec(
        title="Base Image and Backend VM Provisioning",
        subtitle="Define source artifacts and bootstrap inputs used to provision backend virtual machines consistently.",
        fields=[
            field("UBUNTU_BASE_SERVER_URL", "Ubuntu base server URL", "path", description="URL used to download the Ubuntu cloud image/base server artifact during setup."),
            field("WEBSERVER_VM_MEMORY", "Webserver VM memory (MiB)", "integer", description="Webserver VM memory; a small staging deployment may use 4096."),
            field("WEBSERVER_VM_CORES", "Webserver VM cores", "integer", description="Number of webserver VM CPU cores."),
            field("DATABASE_VM_MEMORY", "Database VM memory (MiB)", "integer", description="Database VM memory; a small staging deployment may use 4096."),
            field("DATABASE_VM_CORES", "Database VM cores", "integer", description="Number of database VM CPU cores."),
            field("CHALLENGE_VM_CPU_TYPE", "Challenge VM CPU model", description="CPU model for new challenge templates. The legacy default is kvm64; RHEL/Rocky 9 need x86-64-v2 or a compatible host model.", example="x86-64-v2-AES"),
        ]
    ),

    SectionSpec(
        title="NAT Edge Addressing and Exposure Rules",
        subtitle="Set internal and external Proxmox addresses that drive NAT forwarding behavior and user-facing connectivity.",
        fields = [
            field("PROXMOX_INTERNAL_IP", "Proxmox internal IP", "ip",
                  description="Internal IP address used for port-forwarding rules."),
            field("PROXMOX_EXTERNAL_IP", "Proxmox external IP", "ip",
                  description="External IP address exposed to VPN users or the public network."),
        ],
    ),

SectionSpec(
        title="Website Administration and Enrollment Controls",
        subtitle="Configure administrative login identity and enrollment token controls for the challenge web interface.",
        fields=[
            field("WEBSITE_ADMIN_USER", "Website admin user", description="Admin username created in the challenge database.", example="admin"),
            field("WEBSITE_ADMIN_PASSWORD", "Website admin password", "secret", secret=True, description="Password for the admin account in the challenge website."),
            field("LECTURE_SIGNUP_TOKEN", "Lecture signup token", "secret", secret=True,
                  description="Required lecture code for registration; never exposed to the browser."),
            field("HEIST_IMPRINT_URL", "Impressum URL", required=False, description="Public HTTPS legal notice URL."),
            field("HEIST_TERMS_URL", "Terms of Service URL", required=False, description="Public HTTPS terms accepted at signup."),
            field("HEIST_PRIVACY_URL", "Privacy policy URL", required=False, description="Public HTTPS privacy policy URL."),
            field("HEIST_LEGAL_VERSION", "Policy revision", required=False, description="Change this revision when the policy text changes. Registration stays closed until configured."),

        ],
    ),

    SectionSpec(
        title="Backend API Runtime and Trust Settings",
        subtitle="Set backend listener ports, authentication secrets, logging paths, and local source directory mapping.",
        fields=[
            field("BACKEND_PORT", "Backend port", "port", description="The HTTP port the backend service listens on.", example="8000"),
            field("BACKEND_AUTHENTICATION_TOKEN", "Backend authentication token", "secret", secret=True, description="Shared secret used by the web application and backend API to authenticate requests."),
            field("BACKEND_LOGGING_DIR", "Backend logging directory", "path",
                  description="Directory on the backend VM where backend logs are written."),
            field("BACKEND_FILES_DIR", "Backend files directory", "path",
                  description="Absolute path to the backend source tree on the setup machine."),
        ],
    ),
    SectionSpec(
        title="PostgreSQL Service and Application Credentials",
        subtitle="Configure database endpoint details, privileged roles, application users, and repository asset location.",
        fields=[
            field("DATABASE_NAME", "Database name", description="Name of the PostgreSQL database created during setup.", example="heist"),
            field("DATABASE_USER", "Database user", description="PostgreSQL role used by the backend during setup.", example="postgres"),
            field("DATABASE_PASSWORD", "Database password", "secret", secret=True, description="Password assigned to the PostgreSQL role used by the challenge backend."),
            field("DATABASE_PORT", "Database port", "port", description="TCP port for PostgreSQL.", example="5432"),
            field("DATABASE_HOST", "Database host", "ip", description="The IP address assigned to the database VM on the backend network.", example="10.0.0.102"),
            field("WEBSERVER_DATABASE_USER", "Webserver database user", description="Restricted database account used by the Flask browser application.", example="api_user"),
            field("WEBSERVER_DATABASE_PASSWORD", "Webserver database password", "secret", secret=True, description="Password for the web application's PostgreSQL account."),
            field("DATABASE_FILES_DIR", "Database files directory", "path",
                  description="Absolute path to the repository's database assets on the setup machine."),

        ],
    ),
    SectionSpec(
        title="Webserver Runtime Ports and Filesystem Paths",
        subtitle="Define webserver addressing, HTTP and HTTPS exposure, process ownership, and deployment directories.",
        fields=[
            field("WEBSERVER_HOST", "Webserver host", "ip", description="The IP address assigned to the webserver VM on the backend network.", example="10.0.0.101"),
            field("WEBSERVER_HTTP_PORT", "Webserver HTTP port", "port", description="HTTP port exposed by Apache.", example="80"),
            field("WEBSERVER_HTTPS_PORT", "Webserver HTTPS port", "port", description="HTTPS port exposed by Apache.", example="443"),
            field("WEBSERVER_USER", "Webserver user", description="Linux user that owns or runs the web application files on the target VM.", example="www-data"),
            field("WEBSERVER_GROUP", "Webserver group", description="Group ownership for the web application files.", example="www-data"),
            field("WEBSERVER_ROOT", "Webserver document root", "path", description="Document root on the webserver VM.", example="/var/www/html"),
            field("WEB_DEPLOYMENT_FILES_DIR", "Webserver files directory", "path", description="Absolute path to the repository's browser deployment templates on the setup machine."),
        ],
    ),
    SectionSpec(
        title="Backend Bridge Topology and Address Allocation",
        subtitle="Set bridge subnetting, router defaults, DHCP bounds, and static MAC assignments for core service VMs.",
        fields=[
            field("BACKEND_NETWORK_SUBNET", "Backend network subnet", "interface", description="Backend bridge subnet in interface notation, for example `10.0.0.1/24`.", example="10.0.0.1/24"),
            field("BACKEND_NETWORK_ROUTER", "Backend network router", "ip", description="Default gateway used by backend VMs on the bridge.", example="10.0.0.1"),
            field("BACKEND_NETWORK_DEVICE", "Backend bridge name", description="Linux bridge name created on the Proxmox host for backend traffic.", example="vrt_backend"),
            field("BACKEND_NETWORK_HOST_MIN", "Backend DHCP range start", "ip", description="First address handed out by dnsmasq for backend VMs.", example="10.0.0.2"),
            field("BACKEND_NETWORK_HOST_MAX", "Backend DHCP range end", "ip", description="Last address handed out by dnsmasq for backend VMs.", example="10.0.0.254"),
            field("DATABASE_MAC_ADDRESS", "Database VM MAC address",
                  description="Static MAC address assigned to the database VM.", example="0E:00:00:00:00:01"),
            field("WEBSERVER_MAC_ADDRESS", "Webserver VM MAC address",
                  description="Static MAC address assigned to the webserver VM.", example="0E:00:00:00:00:02"),
            field("MONITORING_VM_MAC_ADDRESS", "Monitoring VM MAC address",
                  description="Static MAC address assigned to the monitoring VM.", example="0E:00:00:00:00:03"),

        ],
    ),


    SectionSpec(
        title="Challenge Network Routing and VPN Advertisement",
        subtitle="Configure OpenVPN address pools and challenge root routes propagated to connected participants.",
        fields=[
            field("OPENVPN_SUBNET", "OpenVPN subnet", "interface",
                  description="VPN client pool in CIDR form. The installer derives the server netmask from this value.",
                  example="10.64.0.0/10"),
            field("OPENVPN_SERVER_IP", "OpenVPN server IP", "ip",
                  description="Static server IP address inside the VPN subnet.", example="10.64.0.1"),
            field("CHALLENGES_ROOT_SUBNET", "Challenges root subnet", "ip_or_host",
                  description="Base subnet for challenge VM networks pushed to VPN clients.", example="10.128.0.0"),
            field("CHALLENGES_ROOT_SUBNET_MASK", "Challenges root mask",
                  description="Subnet mask paired with the challenge root network.", example="255.128.0.0"),

        ],
    ),

    SectionSpec(
        title="Monitoring VM Compute and Access Bootstrap",
        subtitle="Specify monitoring virtual machine identity, resource sizing, initial access credentials, and setup paths.",
        fields=[
            field("MONITORING_HOST", "Monitoring host", "ip", description="Static IP address of the monitoring VM on the backend network.", example="10.0.0.103"),
            field("MONITORING_VM_ID", "Monitoring VM ID", "integer", description="Proxmox VM ID reserved for the monitoring machine.", example="9000"),
            field("MONITORING_VM_NAME", "Monitoring VM name", description="Human-readable VM name shown in Proxmox.", example="monitoring-vm"),
            field("MONITORING_VM_MEMORY", "Monitoring VM memory (MB)", "integer",
                  description="Memory assigned to the monitoring VM.", example="10240"),
            field("MONITORING_VM_CORES", "Monitoring VM cores", "integer",
                  description="Number of virtual CPU cores assigned to the monitoring VM.", example="2"),
            field("MONITORING_VM_DISK", "Monitoring VM disk",
                  description="Disk size or volume definition used for the monitoring VM.", example="32G"),
            field("MONITORING_VM_USER", "Monitoring VM user", description="Default SSH user for the monitoring VM.",
                  example="ubuntu"),
            field("MONITORING_VM_PASSWORD", "Monitoring VM password", "secret", secret=True,
                  description="Password used for the monitoring VM's initial SSH access."),

            field("MONITORING_FILES_DIR", "Monitoring files directory", "path",
                  description="Absolute path to the monitoring repository tree on the setup machine."),

        ],
    ),
    SectionSpec(
        title="Monitoring Fabric and Dual-Stack Network Wiring",
        subtitle="Configure monitoring interfaces, Wazuh IPv6 segments, cloud-init bridge addressing, and internal DNS naming.",
        fields=[
            field("MONITORING_VPN_INTERFACE", "Monitoring VPN interface", description="Bridge or interface name used for monitoring traffic from the VPN side.", example="ctf_monitoring"),
            field("MONITORING_DMZ_INTERFACE", "Monitoring DMZ interface", description="Bridge or interface name used for monitoring the DMZ side.", example="dmz_monitoring"),
            field("WAZUH_NETWORK_DEVICE", "Wazuh network device", description="Bridge name used for the Wazuh network wiring.", example="vrtmon"),
            field("WAZUH_NETWORK_DEVICE_IPV6", "Wazuh network IPv6", "interface", description="IPv6 address and prefix assigned to the Wazuh network device.", example="fd12:3456:789a:1::1"),
            field("WAZUH_NETWORK_DEVICE_CIDR", "Wazuh network device prefix", "integer", description="IPv6 prefix length for the Wazuh network device.", example="64"),
            field("WAZUH_NETWORK_SUBNET", "Wazuh network subnet", "interface", description="IPv6 subnet used by the Wazuh network.", example="fd12:3456:789a:1::/64"),
            field("WAZUH_MANAGER_IPV6", "Wazuh manager IPv6", "interface", description="IPv6 address and prefix assigned to the Wazuh manager endpoint.", example="fd12:3456:789a:1::101/64"),
            field("CLOUD_INIT_NETWORK_DEVICE", "Cloud-init bridge", description="Bridge name for the cloud-init network device.", example="vmbr-cloud"),
            field("CLOUD_INIT_NETWORK_DEVICE_IP", "Cloud-init bridge IP", "ip", description="IPv4 address assigned to the cloud-init bridge on the host.", example="10.32.0.1"),
            field("CLOUD_INIT_NETWORK_DEVICE_CIDR", "Cloud-init bridge prefix", "integer", description="CIDR prefix length for the cloud-init bridge.", example="20"),
            field("CLOUD_INIT_NETWORK_SUBNET", "Cloud-init subnet", "interface", description="Subnet used by cloud-init generated VMs.", example="10.32.0.0/20"),
            field("MONITORING_DNS", "Monitoring DNS name", description="DNS name used by monitoring tooling and dashboards.", example="clickhouse.local"),
        ],
    ),
    SectionSpec(
        title="Grafana Access Management and Provisioning Paths",
        subtitle="Define Grafana service exposure, administrator credentials, and source-to-target provisioning directories.",
        fields=[
            field("GRAFANA_PORT", "Grafana port", "port", description="Port exposed by Grafana on the monitoring host.", example="3000"),
            field("GRAFANA_USER", "Grafana user", description="Grafana administrator username.", example="admin"),
            field("GRAFANA_PASSWORD", "Grafana password", "secret", secret=True, description="Grafana administrator password."),
            field("GRAFANA_FILES_SETUP_DIR", "Grafana setup directory", "path", description="Directory in the repository containing Grafana provisioning files."),
            field("GRAFANA_FILES_DIR", "Grafana install directory", "path", description="Destination directory for Grafana configuration on the target host."),
        ],
    ),
    SectionSpec(
        title="Prometheus Scrape Endpoints and Exporter Ports",
        subtitle="Configure Prometheus listener ports and exporter integration endpoints across Proxmox and service VMs.",
        fields=[
            field("PROMETHEUS_PORT", "Prometheus port", "port", description="Port exposed by Prometheus.",
                  example="9090"),
            field("POSTGRES_EXPORTER_PORT", "Postgres exporter port", "port", description="Port exposed by the postgres exporter.", example="9187"),
            field("POSTGRES_EXPORTER_PASSWORD", "Postgres exporter password", "secret", secret=True, description="Password used by the PostgreSQL exporter component."),
            field("PROXMOX_EXPORTER_PORT", "Proxmox exporter port", "port", description="Port exposed by the Proxmox exporter.", example="9221"),
            field("MONITORING_VM_EXPORTER_PORT", "Monitoring VM exporter port", "port", description="Node exporter port for the monitoring VM.", example="9100"),
            field("DATABASE_VM_EXPORTER_PORT", "Database VM exporter port", "port", description="Node exporter port for the database VM.", example="9100"),
            field("WEBSERVER_VM_EXPORTER_PORT", "Webserver VM exporter port", "port", description="Node exporter port for the webserver VM.", example="9100"),
            field("WEBSERVER_APACHE_EXPORTER_PORT", "Apache exporter port", "port", description="Port exposed by the Apache exporter.", example="9117"),
            field("PROXMOX_NODE_EXPORTER_PORT", "Proxmox node exporter port", "port", description="Port exposed by the Proxmox node exporter.", example="9101"),
            field("PROXMOX_EXPORTER_TOKEN_NAME", "Proxmox exporter token name",
                  description="Token name used by the Proxmox exporter integration.", example="pve_exporter_token"),

        ],
    ),
    SectionSpec(
        title="Wazuh Control Stack and Agent Enrollment Settings",
        subtitle="Set Wazuh manager, API, dashboard, indexer, and agent enrollment credentials with required ports.",
        fields=[
            field("WAZUH_MANAGER_PORT", "Wazuh manager port", "port", description="Port exposed by the Wazuh manager service.", example="9200"),
            field("WAZUH_API_PORT", "Wazuh API port", "port", description="Port used by the Wazuh API.", example="55000"),
            field("WAZUH_API_USER", "Wazuh API user", description="API username for the Wazuh manager.", example="wazuh-wui"),
            field("WAZUH_API_PASSWORD", "Wazuh API password", "secret", secret=True, description="Password for the Wazuh API user."),
            field("WAZUH_DASHBOARD_USER", "Wazuh dashboard user", description="Dashboard user account used by Wazuh components.", example="kibanaserver"),
            field("WAZUH_DASHBOARD_PASSWORD", "Wazuh dashboard password", "secret", secret=True, description="Password for the Wazuh dashboard user."),
            field("WAZUH_INDEXER_USER", "Wazuh indexer user", description="Indexer admin username.", example="admin"),
            field("WAZUH_INDEXER_PASSWORD", "Wazuh indexer password", "secret", secret=True, description="Password for the Wazuh indexer admin account."),
            field("WAZUH_ENROLLMENT_PASSWORD", "Wazuh enrollment password", "secret", secret=True, description="Shared password used to enroll Wazuh agents."),
            field("WAZUH_REGISTRATION_PORT", "Wazuh registration port", "port", description="Port used by agent registration.", example="1515"),
            field("WAZUH_COMMUNICATION_PORT", "Wazuh communication port", "port", description="Port used by agent communication.", example="1514"),
            field("WAZUH_FILE_DIR", "Wazuh files directory", "path", description="Directory containing the Wazuh setup assets in the repository."),
        ],
    ),
    SectionSpec(
        title="ClickHouse Core Connectivity and Bootstrap Parameters",
        subtitle="Define ClickHouse transport ports, access credentials, and SQL bootstrap file location for initialization.",
        fields=[
            field("CLICKHOUSE_HTTPS_PORT", "ClickHouse HTTPS port", "port", description="HTTPS port exposed by ClickHouse.", example="8443"),
            field("CLICKHOUSE_NATIVE_PORT", "ClickHouse native port", "port", description="Native protocol port exposed by ClickHouse.", example="9440"),
            field("CLICKHOUSE_USER", "ClickHouse user", description="Username used to connect to ClickHouse.", example="default"),
            field("CLICKHOUSE_PASSWORD", "ClickHouse password", "secret", secret=True, description="Password used to connect to ClickHouse."),
            field("CLICKHOUSE_SQL_DIR", "ClickHouse SQL directory", "path", description="Directory that contains ClickHouse SQL setup files."),
        ],
    ),
    SectionSpec(
        title="Telemetry Pipelines, IDS Assets, and Retention Policies",
        subtitle="Configure Vector, Suricata, Zeek, and log retention paths governing telemetry ingestion and archival lifecycle.",
        fields=[
            field("VECTOR_FILES_DIR", "Vector files directory", "path", description="Directory containing Vector configuration files in the repository."),
            field("VECTOR_DIR", "Vector install directory", "path", description="Destination directory for Vector configuration on the target host."),
            field("SURICATA_LOG_DIR", "Suricata log directory", "path", description="Directory where Suricata logs are written.", example="/var/log/suricata"),
            field("SURICATA_FILES_DIR", "Suricata files directory", "path", description="Destination directory for Suricata configuration.", example="/etc/suricata"),
            field("SURICATA_RULES_DIR", "Suricata rules directory", "path", description="Directory that stores Suricata rule files.", example="/var/lib/suricata/rules"),
            field("ZEEK_SITE_DIR", "Zeek site directory", "path", description="Directory used by Zeek for site-local configuration.", example="/opt/zeek/share/zeek/site"),
            field("LOGROTATE_CONFIG_DIR", "Logrotate config directory", "path", description="Directory containing logrotate configuration snippets.", example="/etc/logrotate.d"),
            field("ROTATE_DAYS", "Log retention days", "integer", description="How many days logs should be retained before rotation/pruning.", example="90"),
            field("PCAP_ROTATION_INTERVAL", "PCAP rotation interval", description="Cron-style interval or schedule used for packet capture rotation.", example="*/15"),
            field("DNSMASQ_BACKEND_DIR", "Dnsmasq backend directory", "path", description="Directory used to store the backend dnsmasq configuration and leases.", example="/etc/dnsmasq-backend"),
            field("SSL_TLS_CERTS_DIR", "SSL/TLS certificates directory", "path", description="Directory used by monitoring scripts to store trusted certificates.", example="/root/heiST/heist/installer/certs"),
            field("PVE_EXPORTER_DIR", "PVE exporter directory", "path", description="Directory used by the Proxmox exporter configuration.", example="/etc/pve-exporter"),
            field("IPTABLES_FILE", "Iptables script path", "path", description="Location of the generated iptables bootstrap script.", example="/etc/iptables-backend/iptables.sh"),
        ],
    ),
]


ALL_SECTIONS = [SIMPLE_SECTION, *ADVANCED_SECTIONS]
# Build an ordered, deduplicated list of field specs.
# We prefer the first occurrence of a field name (SIMPLE_SECTION is placed first)
# so that when a variable exists in both simple and advanced sections the
# simple-mode FieldSpec (including its description) wins.
_ALL_FIELD_SPECS_ORDERED: list[FieldSpec] = []
FIELD_BY_NAME: dict[str, FieldSpec] = {}
for section in ALL_SECTIONS:
    for spec in section.fields:
        if spec.name not in FIELD_BY_NAME:
            FIELD_BY_NAME[spec.name] = spec
            _ALL_FIELD_SPECS_ORDERED.append(spec)

ALL_FIELD_SPECS = _ALL_FIELD_SPECS_ORDERED


def describe_kind(field_spec: FieldSpec) -> str:
    if field_spec.description:
        return field_spec.description

    kind_map = {
        "secret": "Sensitive value used by the installer.",
        "path": "Absolute filesystem path used by the installer.",
        "port": "TCP port number.",
        "ip": "IPv4 or IPv6 address.",
        "ip_or_host": "Hostname or IP address.",
        "interface": "Interface or address-with-prefix notation.",
        "hostname": "Hostname or node name.",
        "integer": "Whole number value.",
    }
    return kind_map.get(field_spec.kind, "Value used by the installer.")


def validate_value(field_spec: FieldSpec, value: str) -> str:
    value = value.strip()
    if field_spec.required and not value:
        raise ValueError("This value cannot be empty.")

    if not value:
        return value

    if field_spec.kind == "port":
        port = int(value)
        if not 1 <= port <= 65535:
            raise ValueError("Port must be between 1 and 65535.")
    elif field_spec.kind == "integer":
        if not value.isdigit() or int(value) < 0:
            raise ValueError("Enter a non-negative whole number.")
    elif field_spec.kind == "ip":
        try:
            ipaddress.ip_address(value)
        except ValueError as exc:
            raise ValueError("Enter a valid IP address.") from exc
    elif field_spec.kind == "interface":
        try:
            ipaddress.ip_interface(value)
        except ValueError as exc:
            raise ValueError("Enter an address with prefix, for example 10.0.0.1/24 or fd12::1/64.") from exc
    elif field_spec.kind == "hostname":
        if any(char.isspace() for char in value):
            raise ValueError("Hostnames cannot contain spaces.")
    elif field_spec.kind == "ip_or_host":
        if any(char.isspace() for char in value):
            raise ValueError("This field cannot contain spaces.")

    return value
