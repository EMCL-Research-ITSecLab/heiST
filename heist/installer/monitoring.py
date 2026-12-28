#!/usr/bin/env python3
"""
Orchestration Script
Master script to coordinate and execute all configuration scripts
"""

import os
import sys
import time
import argparse
from io import StringIO
from pathlib import Path
from typing import List, Tuple
from dotenv import dotenv_values
from heist.environment import load_installer_env as load_dotenv, environment_file
from heist.files import write_file
sys.stdout.reconfigure(line_buffering=True)

# Load environment variables
load_dotenv()
MONITORING_FILES_DIR = os.getenv("MONITORING_FILES_DIR", str(Path(__file__).resolve().parents[1] / "monitoring"))

# Import the script_helper module
from heist.monitoring.utils.script_helper import (
    log_info, log_debug, log_error, log_warning, log_success, log_section,
    run_cmd_with_realtime_output, Timer, time_function, DEBUG_MODE
)

# ===== ENVIRONMENT VARIABLES CONFIGURATION =====
ENV_VARIABLES = [
    # Proxmox Configuration
    "PROXMOX_HOST", "PROXMOX_USER", "PROXMOX_PASSWORD", "PROXMOX_HOSTNAME",
    "PROXMOX_EXTERNAL_IP", "PROXMOX_INTERNAL_IP","PROXMOX_LVM_STORAGE", "PROXMOX_SSH_KEYFILE", "PROXMOX_EXPORTER_TOKEN_NAME",

    # Monitoring VM Configuration
    "MONITORING_VM_ID", "MONITORING_VM_NAME", "MONITORING_VM_MAC_ADDRESS",
    "MONITORING_VM_MEMORY", "MONITORING_VM_CORES", "MONITORING_VM_DISK",
    "MONITORING_HOST", "MONITORING_VM_USER", "MONITORING_VM_PASSWORD",

    # Other VMs
    "WEBSERVER_HOST", "DATABASE_HOST",

    # Network Configuration
    "BACKEND_NETWORK_SUBNET", "BACKEND_NETWORK_ROUTER", "BACKEND_NETWORK_DEVICE",
    "MONITORING_VPN_INTERFACE", "MONITORING_DMZ_INTERFACE",
    "WAZUH_NETWORK_DEVICE", "WAZUH_NETWORK_DEVICE_IPV6", "WAZUH_NETWORK_DEVICE_CIDR",
    "WAZUH_NETWORK_SUBNET", "WAZUH_MANAGER_IPV6",
    "CLOUD_INIT_NETWORK_DEVICE", "CLOUD_INIT_NETWORK_DEVICE_IP",
    "CLOUD_INIT_NETWORK_DEVICE_CIDR", "CLOUD_INIT_NETWORK_SUBNET",
    "CHALLENGES_ROOT_SUBNET", "MONITORING_DNS",

    # Directory Paths
    "MONITORING_FILES_DIR", "BACKEND_FILES_DIR", "WAZUH_FILE_DIR",
    "SURICATA_FILES_DIR", "SURICATA_RULES_DIR", "SURICATA_LOG_DIR","VECTOR_FILES_DIR",
    "VECTOR_DIR", "LOGROTATE_CONFIG_DIR","SSL_TLS_CERTS_DIR", "DNSMASQ_BACKEND_DIR",
    "ZEEK_SITE_DIR", "CLICKHOUSE_SQL_DIR", "PVE_EXPORTER_DIR", "IPTABLES_FILE",

    # Wazuh Configuration
    "WAZUH_API_USER", "WAZUH_API_PASSWORD", "WAZUH_DASHBOARD_USER",
    "WAZUH_DASHBOARD_PASSWORD", "WAZUH_INDEXER_USER", "WAZUH_INDEXER_PASSWORD",
    "WAZUH_REGISTRATION_PORT", "WAZUH_COMMUNICATION_PORT", "WAZUH_ENROLLMENT_PASSWORD",
    "WAZUH_MANAGER_PORT", "WAZUH_API_PORT",

    # Logrotate Configuration
    "ROTATE_DAYS", "PCAP_ROTATION_INTERVAL",

    # Service Ports
    "MONITORING_VM_EXPORTER_PORT", "WEBSERVER_VM_EXPORTER_PORT",
    "DATABASE_VM_EXPORTER_PORT", "PROXMOX_PORT", "PROXMOX_EXPORTER_PORT",
    "POSTGRES_EXPORTER_PORT", "WEBSERVER_APACHE_EXPORTER_PORT",
    "GRAFANA_PORT", "PROMETHEUS_PORT", "DATABASE_PORT",
    "BANNER_SERVER_PORT", "CLICKHOUSE_HTTPS_PORT", "CLICKHOUSE_NATIVE_PORT", "PROXMOX_NODE_EXPORTER_PORT",

    # Database & Authentication
    "POSTGRES_EXPORTER_PASSWORD", "UBUNTU_BASE_SERVER_URL"
]

# ===== GRAFANA ENVIRONMENT VARIABLES =====
GRAFANA_ENV_VARIABLES = [
    "MONITORING_HOST", "GRAFANA_PORT", "GRAFANA_USER", "GRAFANA_PASSWORD",
    "GRAFANA_CA_FILE", "GRAFANA_PINNED_CERTIFICATE_FILE", "PROMETHEUS_PORT",
    "GRAFANA_FILES_SETUP_DIR", "SSL_TLS_CERTS_DIR", "MONITORING_VM_USER",
]

# ===== VECTOR ENVIRONMENT VARIABLES =====
VECTOR_ENV_VARIABLES = [
    "MONITORING_FILES_DIR",
    "VECTOR_DIR",
    "SSL_TLS_CERTS_DIR",
    "CLICKHOUSE_USER",
    "CLICKHOUSE_PASSWORD"
]

# ===== BACKEND ENVIRONMENT VARIABLES =====
BACKEND_ENV_VARIABLES = [
    "MONITORING_HOST",
    "WAZUH_API_PORT",
    "WAZUH_API_USER",
    "WAZUH_API_PASSWORD"
]

# ===== SCRIPT CONFIGURATION =====
SCRIPTS = [
    {
        "name": "Setup Monitoring VM",
        "path": f"{MONITORING_FILES_DIR}/setup_monitoring_vm.py",
        "description": "Creates the Monitoring VM and installs Grafana & Prometheus"
    },
    {
        "name": "Setup Network Monitoring",
        "path": f"{MONITORING_FILES_DIR}/setup_network_monitoring.py",
        "description": "Sets up Suricata, Zeek & Vector"
    },
    {
        "name": "Setup Clickhouse",
        "path": f"{MONITORING_FILES_DIR}/setup_clickhouse.py",
        "description": "Sets up Clickhouse"
    },
    {
        "name": "Configure Grafana",
        "path": f"{MONITORING_FILES_DIR}/grafana/configure_grafana.py",
        "description": "Installs Grafana TLS and the heiST infrastructure dashboards",
        "arguments": ("--bootstrap",)
    },
    {
        "name": "Setup Wazuh",
        "path": f"{MONITORING_FILES_DIR}/setup_wazuh_manager.py",
        "description": "Sets up the Wazuh Manager on the Monitoring VM"
    },
    {
        "name": "Setup Cloudinit",
        "path": f"{MONITORING_FILES_DIR}/setup_cloudinit_device.py",
        "description": "Sets up the Cloudinit Device for the challenge VMs"
    },
    {
        "name": "Setup Wazuh Monitoring Bridge",
        "path": f"{MONITORING_FILES_DIR}/setup_vrtmon.py",
        "description": "Sets up the Wazuh networkdevice for the on-host Monitoring"
    },
    {
        "name": "Setup all Services",
        "path": f"{MONITORING_FILES_DIR}/setup_services.py",
        "description": "Sets up all necessary services for the Network Monitoring, Networking and Bannering"
    },
    {
        "name": "Setup Logrotate",
        "path": f"{MONITORING_FILES_DIR}/setup_logrotate.py",
        "description": "Sets up and configures Logrotate to rotate all Logs produced by Suricata and Zeek"
    },
]


# ===== ENVIRONMENT VARIABLES MANAGEMENT =====

def settings_from_environment(keys):
    values = {}
    for key in keys:
        value = os.getenv(key)
        if value is None:
            log_warning(f"Environment variable not set: {key}")
        else:
            values[key] = value
            log_debug(f"Environment variable available: {key}")
    return values


def env_lines(values):
    lines = []
    for key, value in values.items():
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        escaped = escaped.replace("\r", "\\r").replace("\n", "\\n")
        lines.append(f'{key}="{escaped}"\n')
    return "".join(lines)


def create_env_file(env_vars, target_path):
    """Write all selected settings to a private file."""
    path = Path(target_path) / ".env"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        write_file(path, "# Environment variables for heiST Monitoring\n" + env_lines(env_vars))
    except OSError as error:
        log_error(f"Failed to create .env file: {error}")
        return False
    log_success(f"Saved {len(env_vars)} settings to {path}")
    return True


def append_to_env_file(env_vars):
    """Add missing backend settings without reformatting operator settings."""
    path = environment_file("backend")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            previous = path.read_bytes().decode("utf-8")
        except FileNotFoundError:
            previous = ""
        existing = dotenv_values(stream=StringIO(previous), interpolate=False)
        additions = {key: value for key, value in env_vars.items() if key not in existing}
        if additions:
            header = "\n# Monitoring settings added by heiST\n"
            write_file(path.resolve(), previous + header + env_lines(additions))
    except (OSError, UnicodeError) as error:
        log_error(f"Failed to update backend .env file: {error}")
        return False
    log_info(f"Added {len(additions)} settings to {path}")
    return True


def setup_environment() -> bool:
    log_section("Setting up Environment Variables")
    keys = dict.fromkeys(ENV_VARIABLES + GRAFANA_ENV_VARIABLES + VECTOR_ENV_VARIABLES + BACKEND_ENV_VARIABLES)
    values = settings_from_environment(keys)
    return bool(values) and create_env_file(values, MONITORING_FILES_DIR)


def setup_grafana_environment() -> bool:
    log_section("Setting up Grafana Environment Variables")
    load_dotenv()
    values = settings_from_environment(GRAFANA_ENV_VARIABLES)
    directory = os.getenv("GRAFANA_FILES_SETUP_DIR", "/root/heiST/heist/monitoring/grafana")
    return bool(values) and create_env_file(values, directory)


def setup_vector_environment() -> bool:
    log_section("Setting up Vector Environment Variables")
    load_dotenv()
    values = settings_from_environment(VECTOR_ENV_VARIABLES)
    directory = os.getenv("VECTOR_FILES_DIR", "/root/heiST/heist/monitoring/vector")
    return bool(values) and create_env_file(values, directory)


def setup_backend_environment() -> bool:
    log_section("Setting up Backend Environment Variables")
    load_dotenv()
    values = settings_from_environment(BACKEND_ENV_VARIABLES)
    return bool(values) and append_to_env_file(values)


# ===== SCRIPT VALIDATION =====

def validate_scripts() -> Tuple[bool, List[str]]:
    """
    Validate that all required scripts exist
    Returns: (all_valid, missing_scripts)
    """
    missing_scripts = []

    for script in SCRIPTS:
        script_path = Path(script["path"])
        if not script_path.is_file():
            missing_scripts.append(script["path"])
            log_warning(f"Script not found: {script['path']}")
        else:
            log_debug(f"Script found: {script['path']}")

    return len(missing_scripts) == 0, missing_scripts


def get_script_command(script_path: str) -> List[str]:
    """
    Build the command to execute a script with appropriate flags, convert a path into a module execution to preserve structure
    """

    relative = Path(script_path).resolve().relative_to(Path(MONITORING_FILES_DIR).resolve())
    if relative.suffix != '.py' or not all(part.isidentifier() for part in relative.with_suffix('').parts):
        raise ValueError('Invalid monitoring module path')
    command = [sys.executable, '-m', 'heist.monitoring.' + '.'.join(relative.with_suffix('').parts)]

    if DEBUG_MODE:
        command.append("--debug")

    return command




# ===== SCRIPT EXECUTION =====

@time_function
def execute_script(script_info: dict) -> bool:
    """
    Execute a single script and return success status
    """
    name = script_info["name"]
    path = script_info["path"]
    description = script_info["description"]

    log_section(f"Executing: {name}")
    log_info(f"Description: {description}")
    log_info(f"Script: {path}")

    script_path = Path(path)
    if not script_path.is_file():
        log_error(f"Script file not found: {path}")
        return False

    command = get_script_command(path) + list(script_info.get("arguments", ()))
    log_debug(f"Command: {' '.join(command)}")

    try:
        exit_code = run_cmd_with_realtime_output(command, check=False)

        if exit_code == 0:
            log_success(f"Completed: {name}")
            return True
        else:
            log_error(f"Failed with exit code {exit_code}: {name}")
            return False

    except Exception as e:
        log_error(f"Unexpected error executing {path}: {e}")
        return False


@time_function
def execute_all_scripts() -> bool:
    """
    Execute all scripts in sequence
    Returns: Overall success status
    """
    log_section("Starting Orchestration")
    log_info(f"Executing {len(SCRIPTS)} scripts")
    log_debug(f"Debug mode: {DEBUG_MODE}")

    # Setup environment
    if not (setup_environment() and setup_grafana_environment() and setup_vector_environment() and setup_backend_environment()):
        log_error("Failed to set up environment variables")
        return False

    # Validate scripts exist
    all_valid, missing = validate_scripts()
    if not all_valid:
        log_error(f"Missing scripts: {', '.join(missing)}")
        log_error("Please ensure all script files exist in the correct locations")
        log_error("Update the SCRIPTS configuration in this file with the correct paths")
        return False

    # Execute scripts sequentially
    success_count = 0
    failed_scripts = []

    for script in SCRIPTS:
        success = execute_script(script)
        if success:
            success_count += 1
        else:
            failed_scripts.append(script["name"])
        # Small pause between scripts
        time.sleep(1)

    # Summary
    log_section("Execution Summary")
    log_info(f"Successful: {success_count}/{len(SCRIPTS)}")

    if failed_scripts:
        log_error(f"Failed scripts: {', '.join(failed_scripts)}")
        return False
    else:
        log_success("All scripts completed successfully")
        return True


# ===== MAIN EXECUTION =====

@time_function
def main():
    """
    Main execution function
    """
    global DEBUG_MODE

    parser = argparse.ArgumentParser(
        description="Orchestration Script - Master script for configuration automation",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s                    # Run all scripts normally
  %(prog)s --debug           # Run with debug output
  %(prog)s --list-scripts    # List all configured scripts and exit
  %(prog)s --env-only        # Only create .env file and exit
        """
    )

    parser.add_argument(
        "-d", "--debug",
        action="store_true",
        help="Enable debug output for all scripts"
    )

    parser.add_argument(
        "-l", "--list-scripts",
        action="store_true",
        help="List all configured scripts and exit"
    )

    parser.add_argument(
        "-e", "--env-only",
        action="store_true",
        help="Only create .env file in MONITORING_FILES_DIR and exit"
    )

    args = parser.parse_args()

    DEBUG_MODE = args.debug

    if args.list_scripts:
        log_section("Configured Scripts")
        for i, script in enumerate(SCRIPTS, 1):
            print(f"{i}. {script['name']}")
            print(f"   Description: {script['description']}")
            print(f"   Path: {script['path']}")
            status = "Available" if Path(script["path"]).is_file() else "Missing"
            print(f"   Status: {status}")
            print()
        return

    if args.env_only:
        # Only create environment files and exit
        success_monitoring = setup_environment()
        success_grafana = setup_grafana_environment()
        success_vector = setup_vector_environment()
        success_backend = setup_backend_environment()
        sys.exit(0 if (success_monitoring and success_grafana and success_vector and success_backend) else 1)
    try:
        with Timer():
            success = execute_all_scripts()
        sys.exit(0 if success else 1)

    except KeyboardInterrupt:
        log_error("Execution interrupted by user")
        sys.exit(1)
    except Exception as e:
        log_error(f"Unexpected error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()