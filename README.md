<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="frontend/public/assets/logo/logo_dark.svg" />
    <source media="(prefers-color-scheme: light)" srcset="frontend/public/assets/logo/logo_light.svg" />
    <img src="frontend/public/assets/logo/logo_light.svg" alt="heiST" width="270" />
  </picture>
</p>

<h1 align="center">Heidelberg Security Training</h1>

<p align="center">
  Hands-on cybersecurity labs for courses, workshops, and capture-the-flag exercises.
</p>

<p align="center">
  <a href="https://heist-ctf.readthedocs.io/en/latest/"><strong>Documentation on Read the Docs</strong></a>
  ·
  <a href="assets/screenshots/README.md">Screenshot gallery</a>
  ·
  <a href="https://github.com/EMCL-Research-ITSecLab/heiST/issues">Issues</a>
</p>

In heiST, learners investigate a lab in isolated virtual machines, use hints, and
submit flags to track their progress. Instructors build exercises from VM
images, publish them to a class, and review grades. Operators run the platform
on Proxmox and manage lab capacity, access, and monitoring.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/screenshots/student_dashboard_dark.png" />
    <img src="assets/screenshots/student_dashboard_light.png" alt="heiST student dashboard with challenge progress and the challenge library" width="960" />
  </picture>
</p>

## Get started

- **Take a course.** [Sign in, connect to the VPN, and start your first lab](docs/student/getting-started.md).
- **Teach a course.** [Build and publish your first challenge](docs/administration/first-course.md).
- **Host heiST.** [Compare deployment options and plan your Proxmox setup](docs/administration/INSTALLATION.md). Fresh provisioning is currently gated.

## Contribute

See the [development guide](docs/development/README.md) to work on the project.
Use [GitHub Issues](https://github.com/EMCL-Research-ITSecLab/heiST/issues) to report bugs or suggest improvements.

## License

[Creative Commons Attribution-NonCommercial 4.0 International](LICENSE.md).
