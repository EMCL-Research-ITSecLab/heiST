#!/usr/bin/env python3
"""Interactive onboarding wizard for heiST setup.

This script guides a user through the required configuration values,
writes private installer settings into ``config/installer.env``, without launching provisioning or changing infrastructure.
"""

from __future__ import annotations
import argparse
import os
import secrets
import string
import sys
from pathlib import Path
from typing import Iterable, Optional

from io import StringIO
from heist.files import write_file
from heist.installer.paths import ENV_FILE_PATH, CREDENTIALS_MD_PATH
from heist.installer.settings_schema import (ADVANCED_SECTIONS, ALL_FIELD_SPECS, DEFAULTS,
                                             SIMPLE_SECTION, FieldSpec, SectionSpec,
                                             describe_kind, validate_value)

from dotenv import dotenv_values
from heist.environment import load_installer_env as load_dotenv
from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Confirm, Prompt
from rich.table import Table
from rich.text import Text



# Load values from the current .env if it exists so the wizard can act as a
# guided editor instead of forcing a from-scratch setup every time.

console = Console()


def draw_header() -> None:
    """
    Draws the header including logo and product name at the top
    """

    logo = r"""
⠀⠀⠀⠀⢀⣤⡶⠶⠛⠛⠛⠛⠶⢦⣤⡀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀
⠀⠀⣠⡾⠋⠡⣴⠶⠟⠛⠛⠻⢶⣤⣈⠛⢶⡄⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀
⠀⣴⠏⣠⡦⠀⣠⡴⠾⠛⠛⠶⢾⣇⠙⢷⡄⠻⣆⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀
⢸⡏⢰⡟⢀⡾⠋⠀⣀⠀⠀⠀⠀⠙⢷⡀⢻⡄⢹⡆⠀⠀[red]⣿⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠸⠿[/red]⠀⢀⣴⠿⠻⢿⣦⠀⠸⠿⢿⣿⠿⠿
⣿⣀⣿⠀⣾⠃⠀⠀⣿[red]⣿⣶⣤⣀[/red]⠀⠘⠃⠈⣷⠈⠁⠀⠀[red]⣿⡷⠾⢿⣆⠀⢠⣶⠿⢷⣦⠀⢸⣿[/red]⠀⠘⢿⣶⣤⣌⡉⠀⠀⠀⢸⣿⠀⠀
⣿⠉⣿⠀⢿⡀⠀⠀⣿[red]⣿⠿⠛⠉[/red]⠀⢠⡄⢀⡿⢀⡀⠀⠀[red]⣿⡇⠀⢸⣿⠀⢸⡿⠶⠾⠿⠀⢸⣿[/red]⠀⢀⣀⠈⠉⠻⣿⠀⠀⠀⢸⣿⠀⠀
⢸⣇⠸⣧⠘⢷⣄⠀⣿⠀⠀⠀⠀⣠⡾⠁⣼⠃⣸⠇⠀⠀[red]⣿⡇⠀⢸⣿⠀⠘⢿⣤⣼⠟⠀⢸⣿[/red]⠀⠈⠻⣷⣶⣾⠟⠀⠀⠀⢸⣿⠀⠀
⠀⠻⣆⠙⢷⣄⠙⠷⢿⣤⣤⡶⠞⠋⠀⠾⠃⣴⠏⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀
⠀⠀⠙⢷⣄⡙⠻⠶⣤⣤⣤⣴⠶⠟⢀⣤⠾⠃⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀
⠀⠀⠀⠀⠈⠛⠷⠶⣤⣤⣤⣤⠶⠞⠛⠁⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀


The heiST configuration editor.
    """

    console.print(logo)


def clear_screen() -> None:
    if not supports_arrow_navigation():
        return

    # 2J clears the visible screen, 3J clears scrollback, H moves the cursor home.
    # If ANSI is not supported, fallback to Rich's standard clear.
    try:
        console.clear()
    except Exception:
        console.file.write("\x1b[2J\x1b[3J\x1b[H")
        console.file.flush()

    draw_header()


def supports_arrow_navigation() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()


def read_key_event() -> str:
    if os.name == "nt":
        import msvcrt

        first = msvcrt.getwch()
        if first == "\x03":
            raise KeyboardInterrupt
        if first in {"\r", "\n"}:
            return "enter"
        if first == "\x1b":
            return "escape"
        if first == "\x08":
            return "back"
        if first in {"\x00", "\xe0"}:
            second = msvcrt.getwch()
            if second == "H":
                return "up"
            if second == "P":
                return "down"
            return "other"
        return f"char:{first.lower()}"

    import select
    import termios
    import tty

    fd = sys.stdin.fileno()

    def read_escape_byte():
        readable, _, _ = select.select([fd], [], [], 0.05)
        return os.read(fd, 1) if readable else b""

    previous = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        first = os.read(fd, 1)
        if first in {b"", b"\x03", b"\x04"}:
            raise KeyboardInterrupt
        if first in {b"\r", b"\n"}:
            return "enter"
        if first == b"\x1b":
            second = read_escape_byte()
            if second not in {b"[", b"O"}:
                return "escape"
            return {b"A": "up", b"B": "down"}.get(read_escape_byte(), "other")
        if first in {b"\x7f", b"\b"}:
            return "back"
        return f"char:{first.decode(errors='replace').lower()}"
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, previous)


def arrow_select_menu(
    title: str,
    subtitle: str,
    options: list[str],
    *,
    allow_back: bool = False,
    initial_index: int = 0,
    option_details: Optional[list[str]] = None,
    divider_before: Optional[int] = None,
    action_start_index: Optional[int] = None,
) -> Optional[int]:
    if not options:
        raise ValueError("Options cannot be empty.")
    if option_details is not None and len(option_details) != len(options):
        raise ValueError("option_details must match options length.")

    index = min(max(initial_index, 0), len(options) - 1)
    if not supports_arrow_navigation():
        console.print(Panel(subtitle, title=title, border_style="magenta"))
        for idx, option in enumerate(options, start=1):
            if divider_before is not None and idx - 1 == divider_before:
                console.rule("[magenta]Actions[/magenta]")
            option_style = "magenta" if action_start_index is not None and idx - 1 >= action_start_index else "white"
            console.print(f"[bold cyan]{idx})[/bold cyan] [{option_style}]{option}[/{option_style}]")

        choices = [str(idx) for idx in range(1, len(options) + 1)]
        if allow_back:
            choices.append("b")
        fallback_choice = Prompt.ask("[bold cyan]Selection[/bold cyan]", choices=choices, default=str(index + 1), show_choices=False).strip().lower()
        if fallback_choice == "b":
            return None
        return int(fallback_choice) - 1

    while True:
        clear_screen()
        console.print(Panel(subtitle, title=title, border_style="magenta"))

        table = Table(box=box.ROUNDED, show_header=False, expand=True)
        table.add_column("", width=2)
        table.add_column("Option")
        for idx, option in enumerate(options):
            if divider_before is not None and idx == divider_before:
                table.add_section()

            is_action = action_start_index is not None and idx >= action_start_index
            marker = ">" if idx == index else " "
            if is_action:
                style = "bold blue" if idx == index else "magenta"
            else:
                style = "bold cyan" if idx == index else "white"
            table.add_row(marker, f"[{style}]{option}[/{style}]")
        console.print(table)

        if option_details is not None:
            console.print(
                Panel(
                    option_details[index],
                    title="Selected variable description",
                    border_style="blue",
                )
            )

        hint = "Use Up/Down and Enter."
        if allow_back:
            hint += " Press Esc or Backspace to go back."
        console.print(f"[dim]{hint}[/dim]")

        event = read_key_event()
        if event == "up":
            index = (index - 1) % len(options)
            continue
        if event == "down":
            index = (index + 1) % len(options)
            continue
        if event == "enter":
            return index
        if allow_back and event in {"escape", "back"}:
            return None


def format_env_value(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def generate_password_value(length: int = 24) -> str:
    LOWERCASE = string.ascii_lowercase
    UPPERCASE = string.ascii_uppercase
    DIGITS = string.digits
    SPECIAL = "!#$%&*+-?@"

    password = []

    for required in [LOWERCASE, UPPERCASE, DIGITS, SPECIAL]:
        password.append(secrets.choice(required))

    for _ in range(length - len(password)):
        password.append(secrets.choice(LOWERCASE + UPPERCASE + DIGITS + SPECIAL))

    secrets.SystemRandom().shuffle(password)

    return "".join(password)


def generate_password_without_special(length: int = 24) -> str:
    LOWERCASE = string.ascii_lowercase
    UPPERCASE = string.ascii_uppercase
    DIGITS = string.digits

    password = []

    for required in [LOWERCASE, UPPERCASE, DIGITS]:
        password.append(secrets.choice(required))

    for _ in range(length - len(password)):
        password.append(secrets.choice(LOWERCASE + UPPERCASE + DIGITS))

    secrets.SystemRandom().shuffle(password)

    # Ensure at least one special character, this worked last time but more complicated special characters might cause
    # issues, so we just stick with this for now
    return "".join(password) + "!"


def build_generated_password_defaults() -> dict[str, str]:
    generated: dict[str, str] = {}
    for key in DEFAULTS:
        if key.endswith("_PASSWORD") and key != "PROXMOX_PASSWORD":
            generated[key] = generate_password_without_special()
    generated["LECTURE_SIGNUP_TOKEN"] = secrets.token_urlsafe(24)
    return generated


def mask_value(value: str, secret: bool) -> str:
    if not value:
        return "<empty>"
    if not secret:
        return value
    if len(value) <= 4:
        return "*" * len(value)
    return f"{value[:2]}{'*' * max(4, len(value) - 4)}{value[-2:]}"


def load_current_values() -> dict[str, str]:
    current = dict(DEFAULTS)
    generated_passwords = build_generated_password_defaults()

    for name, value in generated_passwords.items():
        current[name] = value

    for name in current:
        env_value = os.getenv(name)
        if env_value is not None and env_value != "":
            current[name] = env_value

    if ENV_FILE_PATH.exists():
        parsed = dotenv_values(ENV_FILE_PATH, interpolate=False)
        for name, value in parsed.items():
            if value is not None:
                current[name] = value

    for name, generated_value in generated_passwords.items():
        if not current.get(name, ""):
            current[name] = generated_value

    return current


def write_credentials_markdown(values: dict[str, str]) -> None:
    groups: list[tuple[str, list[tuple[str, str]]]] = [
        ("Proxmox", [("Host", "PROXMOX_HOST"), ("User", "PROXMOX_USER"), ("Password", "PROXMOX_PASSWORD")]),
        ("Website admin", [("User", "WEBSITE_ADMIN_USER"), ("Password", "WEBSITE_ADMIN_PASSWORD")]),
        ("PostgreSQL", [("Host", "DATABASE_HOST"), ("Port", "DATABASE_PORT"), ("User", "DATABASE_USER"), ("Password", "DATABASE_PASSWORD")]),
        ("Webserver database", [("User", "WEBSERVER_DATABASE_USER"), ("Password", "WEBSERVER_DATABASE_PASSWORD")]),
        ("Backend API", [("Port", "BACKEND_PORT"), ("Authentication token", "BACKEND_AUTHENTICATION_TOKEN"), ("Lecture signup token", "LECTURE_SIGNUP_TOKEN")]),
        ("Monitoring VM", [("Host", "MONITORING_HOST"), ("User", "MONITORING_VM_USER"), ("Password", "MONITORING_VM_PASSWORD")]),
        ("Grafana", [("Port", "GRAFANA_PORT"), ("User", "GRAFANA_USER"), ("Password", "GRAFANA_PASSWORD")]),
        ("ClickHouse", [("HTTPS port", "CLICKHOUSE_HTTPS_PORT"), ("Native port", "CLICKHOUSE_NATIVE_PORT"), ("User", "CLICKHOUSE_USER"), ("Password", "CLICKHOUSE_PASSWORD")]),
        ("Wazuh API", [("Port", "WAZUH_API_PORT"), ("User", "WAZUH_API_USER"), ("Password", "WAZUH_API_PASSWORD")]),
        ("Wazuh dashboard", [("User", "WAZUH_DASHBOARD_USER"), ("Password", "WAZUH_DASHBOARD_PASSWORD")]),
        ("Wazuh indexer", [("User", "WAZUH_INDEXER_USER"), ("Password", "WAZUH_INDEXER_PASSWORD")]),
        ("Wazuh enrollment", [("Password", "WAZUH_ENROLLMENT_PASSWORD")]),
        ("Postgres exporter", [("Port", "POSTGRES_EXPORTER_PORT"), ("Password", "POSTGRES_EXPORTER_PASSWORD")]),
    ]

    lines = [
        "# heiST Credentials",
        "",
        "> Generated by `install.py`. Treat this file as sensitive.",
        "",
    ]

    for title, rows in groups:
        lines.append(f"## {title}")
        lines.append("")
        lines.append("| Field | Value |")
        lines.append("|---|---|")
        for label, key in rows:
            value = values.get(key, DEFAULTS.get(key, ""))
            display = value if value else "<empty>"
            lines.append(f"| {label} | ```{display}``` |")
        lines.append("")

    write_file(CREDENTIALS_MD_PATH, "\n".join(lines))


def render_welcome() -> None:
    clear_screen()
    banner = Text()
    banner.append("heiST Installer", style="bold cyan")
    banner.append("\n", style="white")
    banner.append("A guided setup wizard for first-time onboarding.", style="white")
    banner.append("\n", style="white")
    banner.append("Choose a simple setup for the minimum Proxmox values, or an advanced setup to edit every configuration value used by the installers.", style="dim")

    console.print(
        Panel(
            banner,
            title="[bold white on blue] Welcome [/bold white on blue]",
            subtitle="Step-by-step configuration in the terminal",
            border_style="cyan",
            padding=(1, 2),
        )
    )

    notes = Table.grid(padding=(0, 1))
    notes.add_row("[bold]Simple mode[/bold]", "Only asks for the four Proxmox values most users need to change.")
    notes.add_row("[bold]Advanced mode[/bold]", "Walks through every setup value in themed sections.")
    notes.add_row("[bold]Save only[/bold]", "Writes the resulting `.env` file so you can run the setup later.")
    console.print(Panel(notes, title="What this wizard does", border_style="blue"))


def choose_mode(preselected: Optional[str] = None) -> str:
    if preselected in {"simple", "advanced"}:
        return preselected

    selected = arrow_select_menu(
        "Mode selection",
        "Select the onboarding mode that fits your installation.",
        [
            "Simple setup (minimum Proxmox values)",
            "Advanced setup (all configuration values)",
        ],
    )
    if selected == 1:
        return "advanced"
    return "simple"


def prompt_with_editable_prefill(prompt_label: str, current: str) -> str:
    """Prompt with the current value prefilled so users can edit in place."""
    if os.name != "nt":
        try:
            import readline

            if sys.stdout.isatty():
                # Wrap ANSI escapes with readline markers so cursor math stays correct.
                prompt_text = f"\001\033[1;36m\002{prompt_label}\001\033[0m\002: "
            else:
                prompt_text = f"{prompt_label}: "

            def startup_hook() -> None:
                readline.insert_text(current)

            readline.set_startup_hook(startup_hook)
            try:
                return input(prompt_text)
            finally:
                readline.set_startup_hook()
        except Exception:
            # Fallback to a normal prompt if readline prefill is unavailable.
            pass

    return Prompt.ask(f"[bold cyan]{prompt_label}[/bold cyan]", default=current, show_default=True)


def prompt_field(field_spec: FieldSpec, current_values: dict[str, str]) -> str:
    clear_screen()
    current = current_values.get(field_spec.name, DEFAULTS.get(field_spec.name, ""))
    help_text = describe_kind(field_spec)

    details = [f"[bold]{field_spec.label}[/bold]"]
    details.append(help_text)
    if field_spec.example:
        details.append(f"[dim]Example:[/dim] {field_spec.example}")
    if current:
        details.append(f"[dim]Current value:[/dim] {mask_value(current, field_spec.secret)}")
    else:
        details.append("[dim]Current value:[/dim] <empty>")

    console.print(Panel("\n".join(details), border_style="green", padding=(1, 2)))

    while True:
        if field_spec.secret:
            answer = Prompt.ask(
                f"[bold cyan]{field_spec.name}[/bold cyan]",
                default=current,
                password=True,
                show_default=False,
            )
        else:
            answer = prompt_with_editable_prefill(field_spec.name, current)

        try:
            validated = validate_value(field_spec, answer)
            return validated
        except ValueError as exc:
            console.print(f"[red]✗ {exc}[/red]")
            console.print("[dim]Please try again.[/dim]")


def sections_for_mode(mode: str) -> list[SectionSpec]:
    if mode == "simple":
        return [SIMPLE_SECTION]
    return ADVANCED_SECTIONS


def section_changed_count(section: SectionSpec, values: dict[str, str], original: dict[str, str]) -> int:
    return sum(1 for spec in section.fields if values.get(spec.name, "") != original.get(spec.name, ""))


def build_section_menu_table(sections: list[SectionSpec], values: dict[str, str], original: dict[str, str]) -> Table:
    table = Table(title="Sections", box=box.ROUNDED, show_lines=False)
    table.add_column("#", style="bold cyan", no_wrap=True)
    table.add_column("Section", style="white")
    table.add_column("Changed", style="magenta", no_wrap=True)

    for idx, section in enumerate(sections, start=1):
        changed = section_changed_count(section, values, original)
        table.add_row(str(idx), section.title, f"{changed}/{len(section.fields)}")
    return table


def build_fields_table(section: SectionSpec, values: dict[str, str], original: dict[str, str]) -> Table:
    table = Table(title=section.title, box=box.ROUNDED, show_lines=False)
    table.add_column("#", style="bold cyan", no_wrap=True)
    table.add_column("Variable", style="white")
    table.add_column("Value", style="white")
    table.add_column("State", style="magenta", no_wrap=True)

    for idx, spec in enumerate(section.fields, start=1):
        value = values.get(spec.name, "")
        changed = value != original.get(spec.name, "")
        state = "changed" if changed else "unchanged"
        if spec.required and not value:
            state = "missing"
        table.add_row(str(idx), spec.name, mask_value(value, spec.secret), state)
    return table


def format_field_menu_option(spec: FieldSpec, value: str, state: str) -> str:
    return f"{spec.name} [{state}] = {mask_value(value, spec.secret)}"


def edit_section_menu(section: SectionSpec, values: dict[str, str], original: dict[str, str]) -> None:
    while True:
        field_options = []
        field_descriptions = []
        for spec in section.fields:
            value = values.get(spec.name, "")
            changed = value != original.get(spec.name, "")
            state = "changed" if changed else "unchanged"
            if spec.required and not value:
                state = "missing"
            field_options.append(format_field_menu_option(spec, value, state))
            field_descriptions.append(describe_kind(spec))

        selected = arrow_select_menu(
            section.title,
            section.subtitle,
            field_options,
            allow_back=True,
            option_details=field_descriptions,
        )
        if selected is None:
            return

        field_spec = section.fields[selected]
        values[field_spec.name] = prompt_field(field_spec, values)


def run_configuration_menu(initial_mode: str, current_values: dict[str, str], original_values: dict[str, str]) -> tuple[dict[str, str], Optional[str]]:
    mode = initial_mode
    values = current_values

    while True:
        visible_sections = sections_for_mode(mode)
        total_changed = sum(1 for name, value in values.items() if original_values.get(name, "") != value)

        menu_items: list[tuple[str, Optional[int]]] = []
        menu_options: list[str] = []
        for idx, section in enumerate(visible_sections):
            changed = section_changed_count(section, values, original_values)
            menu_items.append(("section", idx))
            menu_options.append(f"Edit section: {section.title} ({changed}/{len(section.fields)} changed)")

        action_start_index = len(menu_options)
        if mode == "simple":
            menu_items.append(("advanced", None))
            menu_options.append("Switch to advanced mode")
        else:
            menu_items.append(("simple", None))
            menu_options.append("Switch to simple mode")

        menu_items.extend([
            ("review", None),
            ("save", None),
            ("quit", None),
        ])
        menu_options.extend([
            "Review changed values",
            "Save configuration",
            "Exit without saving",
        ])

        selected = arrow_select_menu(
            "Configuration menu",
            "\n".join([
                f"Mode: {mode}",
                f"Changed values: {total_changed}",
                "Use arrow keys to choose a section or action.",
            ]),
            menu_options,
            divider_before=action_start_index,
            action_start_index=action_start_index,
        )

        action, index = menu_items[selected]

        if action == "review":
            changed_keys = [name for name, value in values.items() if original_values.get(name, "") != value]
            clear_screen()
            console.print(build_review_table(values, changed_keys))
            Prompt.ask("[dim]Press Enter to return to the menu[/dim]", default="", show_default=False)
            continue

        if action == "save":
            if not confirm_and_save(values, original_values):
                continue
            action = choose_action(mode)
            return values, action

        if action == "quit":
            has_unsaved_changes = any(original_values.get(name, "") != value for name, value in values.items())
            if has_unsaved_changes and not Confirm.ask("Discard unsaved changes and exit?", default=False):
                continue
            return values, None

        if action == "advanced":
            mode = "advanced"
            continue

        if action == "simple":
            mode = "simple"
            continue

        edit_section_menu(visible_sections[index], values, original_values)


def build_review_table(values: dict[str, str], changed_keys: Iterable[str]) -> Table:
    table = Table(title="Configuration review", box=box.ROUNDED, show_lines=False)
    table.add_column("Variable", style="bold cyan", no_wrap=True)
    table.add_column("Value", style="white")
    table.add_column("Mode", style="magenta", no_wrap=True)

    changed = set(changed_keys)
    if not changed:
        table.add_row("(no changes)", "All values kept from the current configuration or defaults.", "saved")
        return table

    # Use the deduplicated ordered list so each variable appears only once.
    ordered_specs = [spec for spec in ALL_FIELD_SPECS if spec.name in changed]
    for spec in ordered_specs:
        value = values.get(spec.name, "")
        display = mask_value(value, spec.secret)
        table.add_row(spec.name, display, "changed")
    return table


def confirm_and_save(values: dict[str, str], original: dict[str, str]) -> bool:
    changed_keys = [name for name, value in values.items() if original.get(name, "") != value]
    clear_screen()
    console.print(build_review_table(values, changed_keys))

    summary = Panel(
        "\n".join([
            f"[bold]Output file:[/bold] {ENV_FILE_PATH}",
            f"[bold]Changed values:[/bold] {len(changed_keys)}",
            "[dim]Secrets are masked in this preview.[/dim]",
        ]),
        title="Review your configuration",
        border_style="cyan",
    )
    console.print(summary)

    if not Confirm.ask("Save these values to `.env`?", default=True):
        return False

    write_env_file(values)
    return True


def prompt_save_on_interrupt(values: dict[str, str], original: dict[str, str]) -> None:
    changed_count = sum(1 for name, value in values.items() if original.get(name, "") != value)
    clear_screen()
    console.print(
        Panel(
            "\n".join([
                "[yellow]Wizard cancelled with Ctrl-C.[/yellow]",
                f"Unsaved changed values: [bold]{changed_count}[/bold]",
            ]),
            title="Exit requested",
            border_style="yellow",
        )
    )

    if Confirm.ask("Save current values to `.env` before exiting?", default=True):
        write_env_file(values)
        console.print("[green]Current values were saved.[/green]")
    else:
        console.print("[yellow]Changes were discarded.[/yellow]")

    raise SystemExit(1)


def write_env_file(values: dict[str, str]) -> None:
    ENV_FILE_PATH.parent.mkdir(parents=True, exist_ok=True)

    sections = [
        ("Core Proxmox / Installer", ["PROXMOX_HOST", "PROXMOX_USER", "PROXMOX_PASSWORD", "PROXMOX_PORT", "BACKEND_PORT", "PROXMOX_INTERNAL_IP", "PROXMOX_EXTERNAL_IP", "PROXMOX_HOSTNAME", "UBUNTU_BASE_SERVER_URL"]),
        ("Backend / Database / Webserver", ["DATABASE_FILES_DIR", "DATABASE_NAME", "DATABASE_USER", "DATABASE_PASSWORD", "DATABASE_PORT", "DATABASE_HOST", "WEB_DEPLOYMENT_FILES_DIR", "WEBSERVER_USER", "WEBSERVER_GROUP", "WEBSERVER_ROOT", "WEBSERVER_HOST", "WEBSERVER_HTTP_PORT", "WEBSERVER_HTTPS_PORT", "BACKEND_FILES_DIR", "WEBSERVER_DATABASE_USER", "WEBSERVER_DATABASE_PASSWORD", "WEBSITE_ADMIN_USER", "WEBSITE_ADMIN_PASSWORD", "BACKEND_AUTHENTICATION_TOKEN", "LECTURE_SIGNUP_TOKEN", "HEIST_IMPRINT_URL", "HEIST_PRIVACY_URL", "HEIST_TERMS_URL", "HEIST_LEGAL_VERSION", "BACKEND_LOGGING_DIR"]),
        ("Networking / VPN / VM Import", ["OPENVPN_SUBNET", "OPENVPN_SERVER_IP", "BACKEND_NETWORK_SUBNET", "BACKEND_NETWORK_ROUTER", "BACKEND_NETWORK_DEVICE", "BACKEND_NETWORK_HOST_MIN", "BACKEND_NETWORK_HOST_MAX", "DATABASE_MAC_ADDRESS", "WEBSERVER_MAC_ADDRESS", "CHALLENGES_ROOT_SUBNET", "CHALLENGES_ROOT_SUBNET_MASK"]),
        ("Monitoring VM", ["MONITORING_FILES_DIR", "MONITORING_VPN_INTERFACE", "MONITORING_DMZ_INTERFACE", "MONITORING_HOST", "MONITORING_VM_ID", "MONITORING_VM_NAME", "MONITORING_VM_MAC_ADDRESS", "MONITORING_VM_MEMORY", "MONITORING_VM_CORES", "MONITORING_VM_DISK", "MONITORING_VM_USER", "MONITORING_VM_PASSWORD", "PROXMOX_LVM_STORAGE", "PROXMOX_SSH_KEYFILE", "PROXMOX_EXPORTER_TOKEN_NAME", "WAZUH_NETWORK_DEVICE", "WAZUH_NETWORK_DEVICE_IPV6", "WAZUH_NETWORK_DEVICE_CIDR", "WAZUH_NETWORK_SUBNET", "WAZUH_MANAGER_IPV6", "CLOUD_INIT_NETWORK_DEVICE", "CLOUD_INIT_NETWORK_DEVICE_IP", "CLOUD_INIT_NETWORK_DEVICE_CIDR", "CLOUD_INIT_NETWORK_SUBNET", "MONITORING_DNS"]),
        ("Grafana / Prometheus / Exporters", ["GRAFANA_PORT", "GRAFANA_USER", "GRAFANA_PASSWORD", "GRAFANA_FILES_SETUP_DIR", "GRAFANA_FILES_DIR", "PROMETHEUS_PORT", "POSTGRES_EXPORTER_PORT", "POSTGRES_EXPORTER_PASSWORD", "PROXMOX_EXPORTER_PORT", "MONITORING_VM_EXPORTER_PORT", "DATABASE_VM_EXPORTER_PORT", "WEBSERVER_VM_EXPORTER_PORT", "WEBSERVER_APACHE_EXPORTER_PORT", "PROXMOX_NODE_EXPORTER_PORT"]),
        ("Wazuh", ["WAZUH_MANAGER_PORT", "WAZUH_API_PORT", "WAZUH_API_USER", "WAZUH_API_PASSWORD", "WAZUH_DASHBOARD_USER", "WAZUH_DASHBOARD_PASSWORD", "WAZUH_INDEXER_USER", "WAZUH_INDEXER_PASSWORD", "WAZUH_ENROLLMENT_PASSWORD", "WAZUH_REGISTRATION_PORT", "WAZUH_COMMUNICATION_PORT", "WAZUH_FILE_DIR"]),
        ("ClickHouse / Vector / Suricata / Zeek / Logrotate", ["CLICKHOUSE_HTTPS_PORT", "CLICKHOUSE_NATIVE_PORT", "CLICKHOUSE_USER", "CLICKHOUSE_PASSWORD", "CLICKHOUSE_SQL_DIR", "VECTOR_FILES_DIR", "VECTOR_DIR", "SURICATA_LOG_DIR", "SURICATA_FILES_DIR", "SURICATA_RULES_DIR", "ZEEK_SITE_DIR", "LOGROTATE_CONFIG_DIR", "ROTATE_DAYS", "PCAP_ROTATION_INTERVAL", "DNSMASQ_BACKEND_DIR", "SSL_TLS_CERTS_DIR", "PVE_EXPORTER_DIR", "IPTABLES_FILE"]),
    ]

    with StringIO() as env_file:
        env_file.write("# Generated by the heiST onboarding wizard\n")
        env_file.write(f"# Generated from: {Path(__file__).name}\n\n")

        grouped_keys = set()
        for section_name, keys in sections:
            grouped_keys.update(keys)
            env_file.write(f"# ===== {section_name} =====\n")
            for key in keys:
                value = values.get(key, DEFAULTS.get(key, ""))
                env_file.write(f"{key}={format_env_value(str(value))}\n")
            env_file.write("\n")

        extra_keys = [key for key in values if key not in grouped_keys]
        if extra_keys:
            env_file.write("# ===== Additional settings =====\n")
            for key in extra_keys:
                env_file.write(f"{key}={format_env_value(values[key])}\n")
        write_file(ENV_FILE_PATH, env_file.getvalue())

    write_credentials_markdown(values)

    console.print(
        Panel(
            "\n".join([
                f"Saved configuration to [bold]{ENV_FILE_PATH}[/bold]",
                f"Saved credentials summary to [bold]{CREDENTIALS_MD_PATH}[/bold]",
            ]),
            title="Done",
            border_style="green",
        )
    )


def choose_action(mode: str) -> str:
    # Deployment admission is separate from editing private configuration.
    return "save"


def run_selected_action(action: str) -> None:
    if action != "save":
        raise RuntimeError("Provisioning is gated; configuration editing cannot run legacy setup scripts")


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Interactive onboarding wizard for heiST")
    parser.add_argument("--mode", choices=["simple", "advanced"], help="Skip the first menu and start in the selected mode.")
    args = parser.parse_args(argv)

    if ENV_FILE_PATH.exists():
        load_dotenv(ENV_FILE_PATH, override=False)
    else:
        load_dotenv(override=False)


    current_values: dict[str, str] = {}
    original_values: dict[str, str] = {}

    try:
        render_welcome()
        current_values = load_current_values()
        original_values = dict(current_values)

        mode = choose_mode(args.mode)
        _, action = run_configuration_menu(mode, current_values, original_values)
        if action is None:
            console.print("[yellow]No changes were saved.[/yellow]")
            raise SystemExit(0)

        run_selected_action(action)

        console.print(Panel("[bold green]Configuration saved.[/bold green]\nYou can re-run this tool any time to update the configuration.", border_style="green"))

    except KeyboardInterrupt:
        try:
            prompt_save_on_interrupt(current_values, original_values)
        except KeyboardInterrupt:
            console.print("\n[yellow]Setup wizard cancelled by user without saving.[/yellow]")
            raise SystemExit(1)
    except Exception as exc:
        console.print(Panel(f"[red]Unexpected error:[/red] {exc}", title="Configuration failed", border_style="red"))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
