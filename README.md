# ATBCmder

[![CI](https://github.com/aitobox/ATBCmder/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/aitobox/ATBCmder/actions/workflows/test.yml)
[![License: AGPLv3 / Commercial](https://img.shields.io/badge/license-AGPLv3%20%2F%20Commercial-green.svg)](LICENSE)

> **Two panels. Zero clicks.**
>
> **Platform Support**: macOS 12.0+ (Apple Silicon `arm64` & Intel `x86_64`); Linux `x86_64` (glibc 2.28+) & `arm64` (glibc 2.31+), Wayland / X11

A modern, keyboard-native dual-panel file manager engineered for macOS and Linux power users. Fusing classic orthodox hotkey workflows with lightning-fast semantic filtering, integrated viewers/editors, virtual file systems, and native system tools.

ATBCmder is built for developers and system administrators who prefer 100% keyboard-driven control. Featuring seamless terminal synchronization, archive and cloud/network virtual file systems, and natural-language file filtering (powered by macOS native `mdfind` on macOS), ATBCmder turns your file system into a high-speed command center.

![ATBCmder dual-panel file manager](docs/assets/screenshot-main.webp)

---

## Architecture Overview: Python UI + Go System Helper

ATBCmder uses **Python 3.12+ / PySide6 (Qt 6)** for its dual-panel file management interface and a companion **Go helper binary (`atbsys`)** for system status inspection, disk usage analysis, junk cleanup, and application uninstallation. Selected system-cleaning and disk-analysis rules in the Go module are adapted from [Mole](https://github.com/tw93/Mole) and maintained inside this repository (no separate Mole installation is required).

The Python UI communicates with `atbsys` over an isolated subprocess boundary: Python's `AtbSysBridge` spawns `atbsys` subcommands via Qt `QProcess`, streams asynchronous JSON progress and results, and updates UI models through Qt signals so long-running scans remain responsive and cancellable.

```text
PySide6 UI  →  AtbSysBridge / QProcess  →  atbsys (Go)
PySide6 UI  ←  Data Models / Qt Signals ←  JSON Results & Progress
```

Key entry points for contributors:

| Location | Responsibility |
| --- | --- |
| [src/atbcmder/ui/system_tools/](src/atbcmder/ui/system_tools/) | System tools pages, user selection, and confirmation flows |
| [src/atbcmder/core/atbsys/bridge.py](src/atbcmder/core/atbsys/bridge.py) | Subprocess execution, output parsing, error handling, and cancellation |
| [src/atbcmder/core/atbsys/schemas.py](src/atbcmder/core/atbsys/schemas.py) / [bridge_installer.py](src/atbcmder/core/atbsys/bridge_installer.py) | JSON schemas and helper discovery/build integration |
| [src/atbsys-bridge/](src/atbsys-bridge/) | `main.go` command dispatch, `cmd/` implementations, and `internal/` safety/disk utilities |

Cleanup and uninstall actions follow a strict **scan/preview → user selection & confirmation → audited execution** flow, with Go-side path, whitelist, and app-state verification before modifying anything.

---

## Quick Start (Running from Source)

After setting up Python 3.12+ (`ATBCmder` Conda environment), Go, and platform build tools, run from the repository root:

```bash
# Build the Go system helper for your host architecture
./scripts/build_atbsys.sh

# Launch the Python UI
PYTHONPATH=src conda run -n ATBCmder python -m atbcmder.main

# Run Go bridge unit tests
(cd src/atbsys-bridge && go test ./...)
```

For full build instructions — including local development setup, version management, macOS `.app` / DMG / Mac App Store PKG packaging, Apple notarization, Swift `ATBLicenseKit`, CI/CD workflows, and Linux packaging/signing — see the **[Build & Release Guide](docs/build.md)**.

---

## Downloads & Distribution

Pre-built binaries for macOS and Linux are available at <https://storage.aitobox.com/@s/atbcenter/ATBCmder>, with macOS Pro licensing and App Store distribution available via [cmder.aitobox.com](https://cmder.aitobox.com).

### Linux Packages (`x86_64` & `arm64`)

| Format | Architecture & Requirements | Target Distributions | Update Mechanism |
|---|---|---|---|
| `ATBCmder-<ver>-linux-x86_64.tar.gz` | `x86_64` (`glibc >= 2.28`, `GLIBCXX >= 3.4.25`) | Any distribution (extract and run `bin/atbcmder`) | In-app updater (Ed25519 signature verified) |
| `ATBCmder-<ver>-linux-arm64.tar.gz` | `arm64` (`glibc >= 2.31`, `GLIBCXX >= 3.4.28`) | Any ARM64 distribution (extract and run `bin/atbcmder`) | In-app updater (Ed25519 signature verified) |
| `ATBCmder-<ver>-linux-x86_64.AppImage` | `x86_64` (`glibc >= 2.28`) | Any distribution (`chmod +x` and run) | In-app updater (Ed25519 signature verified) |
| `ATBCmder-<ver>-linux-x86_64.deb` / `ATBCmder-<ver>-linux-arm64.deb` | `x86_64` (`glibc >= 2.28`), `arm64` (`glibc >= 2.31`) | Debian / Ubuntu | System package manager (`apt`) |
| `ATBCmder-<ver>-linux-x86_64.rpm` / `ATBCmder-<ver>-linux-arm64.rpm` | `x86_64` (`glibc >= 2.28`), `arm64` (`glibc >= 2.31`) | Fedora / openSUSE | System package manager (`dnf` / `zypper`) |
| AUR `atbcmder-bin` | `x86_64` | Arch Linux | AUR helper (`yay`, `paru`, etc.) |

### Linux Portable Binary Tarballs

| Archive | Architecture | Minimum glibc | Minimum GLIBCXX | Supported distributions |
|---|---|---|---|---|
| `ATBCmder-<ver>-linux-x86_64.tar.gz` | `x86_64` | 2.28 | 3.4.25 | Ubuntu 20.04+, Debian 10+, Fedora 36+, RHEL/AlmaLinux/Rocky 8+, openSUSE Leap 15+ |
| `ATBCmder-<ver>-linux-arm64.tar.gz` | `arm64` (`aarch64`) | 2.31 | 3.4.28 | Ubuntu 20.04+, Debian 11+, Raspberry Pi OS Bullseye+, Fedora 36+, RHEL/AlmaLinux/Rocky 9+ |

```bash
tar -xzf ATBCmder-<ver>-linux-<arch>.tar.gz && ./ATBCmder-<ver>-linux-<arch>/bin/atbcmder
```

The tarballs bundle Qt and its XCB helper libraries; the system needs only a graphics stack (EGL/GL), fontconfig, D-Bus and xkbcommon, which desktop installs already have. To start it from anywhere, link the launcher onto your `PATH`, for example `ln -s "$PWD/ATBCmder-<ver>-linux-<arch>/bin/atbcmder" ~/.local/bin/atbcmder`. When the folder is writable, the app updates itself from the signed tarball for its architecture.

See the **[Linux Installation & Usage Guide](docs/linux.md)** for full system requirements and per-package instructions, or [Linux Build, Packaging & Signing](docs/build.md#8-linux-build-packaging--signing) for building from source.

---

## Documentation

- **User Guide**: [docs/guide/en/index.md](docs/guide/en/index.md)
- **Linux Installation & Usage Guide**: [docs/linux.md](docs/linux.md)
- **Build & Release Guide**: [docs/build.md](docs/build.md)
- **Contributing & CLA**: [docs/CONTRIBUTING.md](docs/CONTRIBUTING.md)
- **Commercial Licensing**: [docs/LICENSE-COMMERCIAL.md](docs/LICENSE-COMMERCIAL.md)

---

## License & Commercial Licensing

ATBCmder is distributed under a **Dual-License** model:

- **Open Source — GNU Affero General Public License v3.0 (AGPLv3)**: Free to use, modify, and distribute for personal use and AGPLv3-compatible open-source projects. If you distribute ATBCmder or provide interactive network services over a network (AGPLv3 Section 13), you must disclose the complete corresponding source code under AGPLv3. See [LICENSE](LICENSE).
- **Commercial — Commercial License (`LicenseRef-ATBCmder-Commercial`)**: Required for **closed-source integration / OEM embedding**, **app store publication (such as the macOS App Store)**, or **commercial distribution and SaaS services without AGPLv3 source-disclosure obligations**. Contact copyright holder **AiToBox** at `aitobox@outlook.com` and see [docs/LICENSE-COMMERCIAL.md](docs/LICENSE-COMMERCIAL.md).

### Third-Party Dependency Boundaries

The ATBCmder Commercial License **covers only the ATBCmder codebase authored by AiToBox** and does not include or replace third-party component licenses:

- **PySide6 / Qt 6 (`LGPLv3` / `Qt Commercial License`)**: Commercial distribution or publication on restricted channels such as the macOS App Store requires independent LGPLv3 compliance or a separate Qt Commercial License from The Qt Company.
- **Optional EPUB & WebEngine Components (`ebooklib` `AGPLv3`, `PySide6-WebEngine` `LGPLv3` / Chromium)**: Commercial builds must independently satisfy these licenses or omit optional WebEngine/EPUB dependencies (e.g., `BUILD_WEBENGINE=0`).
- **Go System Helper (`atbsys`) & Other Open-Source Libraries**: Selected system-cleaning and disk-analysis rules are adapted from [Mole](https://github.com/tw93/Mole) (MIT); all other bundled Python/Go libraries and `Lucide` icons (ISC) remain governed by their original licenses. See [docs/LICENSE-COMMERCIAL.md](docs/LICENSE-COMMERCIAL.md) for details.

### Contributing & CLA

Contributions are welcome! Submitting a Pull Request requires agreeing to the Contributor License Agreement (CLA) in [docs/CONTRIBUTING.md](docs/CONTRIBUTING.md) so the project can continue evolving under both open-source and commercial licenses.
