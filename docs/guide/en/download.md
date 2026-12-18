# Chapter 11: Download & Installation

Thank you for your interest in ATBCmder! ATBCmder is available natively for **macOS** (`arm64` Apple Silicon and `x86_64` Intel) and **Linux** (`x86_64` and `arm64` / `aarch64`). Choose the section below for your operating system.

---

## 1. macOS

> [!IMPORTANT]
> **System & Architecture Requirements (v3.2.0+)**  
>
> - **Mac App Store Edition**: Starting with **v3.2.0**, the Mac App Store release ships exclusively for **Apple Silicon (`arm64`)** and requires **macOS 13.0 (Ventura) or later** (including macOS 14 Sonoma and macOS 15 Sequoia).  
> - **Standalone DMG Installers**: Provided as separate native **`arm64` DMG** (Apple Silicon) and **`x86_64` DMG** (Intel) packages, both supporting **macOS 12.0 (Monterey) or later**.

| Your Mac Configuration | Recommended Option | Minimum OS |
| :--- | :--- | :--- |
| **Apple Silicon (M1 / M2 / M3 / M4)** + macOS 13.0 or later | **Mac App Store** (Recommended) or `macos-arm64` DMG | macOS 13.0 (App Store) / macOS 12.0 (DMG) |
| **Apple Silicon (M1 / M2 / M3 / M4)** + macOS 12 (Monterey) | Standalone **`macos-arm64` DMG** | macOS 12.0 |
| **Intel (`x86_64`)** + macOS 12.0 or later | Standalone **`macos-x86_64` DMG** | macOS 12.0 |

*Tip: Not sure which chip or macOS version you have? Click ** > About This Mac** in the top-left corner to check your Chip/Processor and macOS version.*

### 1.1 Mac App Store (Recommended)

This is the recommended installation method for **Apple Silicon (M1 / M2 / M3 / M4) Macs running macOS 13.0 or later**. Downloading through the official Mac App Store gives you seamless automatic updates, native macOS App Sandbox protection, and the tightest system integration.

- **Mac App Store**: [Download ATBCmder on the Mac App Store](https://apps.apple.com/app/atbcmder/id6792398333) *(v3.2.0+: Apple Silicon `arm64` & macOS 13.0+ only)*

*Note: If you use an **Intel (`x86_64`) Mac** or run **macOS 12 (Monterey)**—including existing Mac App Store users on v3.1.0 or earlier who want to upgrade to v3.2.0+—please install the matching standalone DMG below.*

### 1.2 Standalone DMG Installer

If you use an **Intel (`x86_64`) Mac**, run **macOS 12 (Monterey)**, or prefer direct standalone downloads outside the Mac App Store, download the DMG matching your Mac architecture from either channel below (both support **macOS 12.0 or later**):

- **GitHub Releases**: [github.com/aitobox/ATBCmder/releases](https://github.com/aitobox/ATBCmder/releases)
- **Download Mirror**: [storage.aitobox.com/@s/atbcenter/ATBCmder](https://storage.aitobox.com/@s/atbcenter/ATBCmder)
  - **`ATBCmder-<version>-macos-arm64.dmg`**: For Apple Silicon (M1 / M2 / M3 / M4) Macs (macOS 12.0+)
  - **`ATBCmder-<version>-macos-x86_64.dmg`**: For Intel (`x86_64`) Macs (macOS 12.0+)

*Note: When installing via DMG, macOS Gatekeeper might prompt you to confirm opening the app under **System Settings > Privacy & Security** the first time you launch it.*

### 1.3 Grant Full Disk Access

ATBCmder is a file management tool and requires explicit disk management permissions from the user. Please follow these steps:

1. Click the Apple icon in the top-left corner of your screen and select **System Settings** (or "System Preferences" on older macOS versions).
2. Navigate to **Privacy & Security** in the left or right menu.
3. Scroll down and select **Full Disk Access**.
4. Find the application (**ATBCmder**) in the list and toggle the switch to turn it on. If the application is not in the list, click the **+** button at the bottom to add it manually.
5. The system will ask you to enter your Mac login password or use Touch ID to confirm the changes.

---

## 2. Linux

ATBCmder runs natively on **Wayland** and **X11** (`QT_QPA_PLATFORM` defaults to `wayland;xcb`) across both **`x86_64`** (`amd64`) and **`arm64`** (`aarch64`) Linux distributions:

- **`x86_64` (`amd64`)**: `glibc >= 2.28`, `libstdc++` (`GLIBCXX >= 3.4.25`) — Ubuntu 20.04+, Debian 10+, Fedora 36+, RHEL / AlmaLinux / Rocky Linux 8+, openSUSE Leap 15+, Arch Linux.
- **`arm64` (`aarch64`)**: `glibc >= 2.31`, `libstdc++` (`GLIBCXX >= 3.4.28`) — Ubuntu 20.04+, Debian 11+, Raspberry Pi OS Bullseye+, Fedora 36+, RHEL / AlmaLinux / Rocky Linux 9+, Arch Linux ARM.

### 2.1 Install via Official Package Repositories (Recommended)

Installing from our GPG-signed repositories integrates ATBCmder with your distribution's package manager so future releases upgrade automatically alongside system updates.

#### Ubuntu / Debian / Linux Mint / Deepin (`apt` — `amd64` & `arm64`)

1. Add the signing key and repository source once:
   ```bash
   curl -fsSL https://aitobox.github.io/ATBCmder/atbcmder.gpg | sudo tee /usr/share/keyrings/atbcmder.gpg >/dev/null
   curl -fsSL https://aitobox.github.io/ATBCmder/atbcmder.sources | sudo tee /etc/apt/sources.list.d/atbcmder.sources >/dev/null
   ```

2. Install ATBCmder:
   ```bash
   sudo apt update
   sudo apt install atbcmder
   ```

- **Upgrade**: `sudo apt update && sudo apt upgrade`
- **Uninstall**: `sudo apt remove atbcmder`

#### Fedora / RHEL / Rocky Linux / AlmaLinux (`dnf` — `x86_64` & `aarch64`)

1. Add the repository definition and install ATBCmder (`dnf` automatically imports and verifies the GPG key on first install):
   ```bash
   sudo curl -fsSL https://aitobox.github.io/ATBCmder/atbcmder.repo -o /etc/yum.repos.d/atbcmder.repo
   sudo dnf install atbcmder
   ```

- **Upgrade**: `sudo dnf upgrade`
- **Uninstall**: `sudo dnf remove atbcmder`

#### openSUSE (`zypper` — `x86_64` & `aarch64`)

1. Import the signing key, add the repository, and install ATBCmder:
   ```bash
   sudo rpm --import https://aitobox.github.io/ATBCmder/atbcmder.asc
   sudo zypper addrepo -f https://aitobox.github.io/ATBCmder/atbcmder.repo
   sudo zypper refresh
   sudo zypper install atbcmder
   ```

- **Upgrade**: `sudo zypper update atbcmder`
- **Uninstall**: `sudo zypper remove atbcmder`

#### Arch Linux / Manjaro / EndeavourOS

- **Build directly from a release `PKGBUILD`** (download `PKGBUILD` from [GitHub Releases](https://github.com/aitobox/ATBCmder/releases)):
  ```bash
  makepkg -si
  ```

- **Via AUR helper** *(once `atbcmder-bin` is published on AUR)*:
  ```bash
  yay -S atbcmder-bin    # or: paru -S atbcmder-bin
  ```

- **Uninstall**: `sudo pacman -R atbcmder-bin`

### 2.2 Manual Package Download & Installation

If you prefer offline installation, cannot add external repositories, or do not have root privileges (portable AppImage / `.tar.gz`), download the package matching your distribution and CPU architecture from:

- **GitHub Releases**: [github.com/aitobox/ATBCmder/releases](https://github.com/aitobox/ATBCmder/releases)
- **Download Mirror**: [storage.aitobox.com/@s/atbcenter/ATBCmder](https://storage.aitobox.com/@s/atbcenter/ATBCmder)

*(Check your architecture with `uname -m`: `x86_64` corresponds to `amd64` / `x86_64`; `aarch64` corresponds to `arm64` / `aarch64`.)*

1. **Debian / Ubuntu local `.deb` package** (`x86_64` or `arm64`):
   ```bash
   sudo apt update
   sudo apt install ./ATBCmder-<version>-linux-x86_64.deb    # or -linux-arm64.deb on ARM64
   ```
   Installs package `atbcmder` into `/opt/atbcmder`, exposes `atbcmder` on `/usr/bin/atbcmder`, and registers the desktop launcher icon.

2. **Fedora / RHEL / openSUSE local `.rpm` package** (`x86_64` or `arm64`):
   ```bash
   # Fedora / RHEL / Rocky / AlmaLinux
   sudo dnf install ./ATBCmder-<version>-linux-x86_64.rpm    # or -linux-arm64.rpm on ARM64

   # openSUSE (import the GPG key first for signed RPM verification)
   sudo rpm --import https://aitobox.github.io/ATBCmder/atbcmder.asc
   sudo zypper install ./ATBCmder-<version>-linux-x86_64.rpm    # or -linux-arm64.rpm on ARM64
   ```
   *Tip: Prefer `dnf` or `zypper` over raw `rpm -i` so shared desktop dependencies (`libxcb-cursor`, `mesa-libGL`, etc.) are resolved automatically.*

3. **Portable AppImage** (`x86_64`, no root required):
   ```bash
   chmod +x ATBCmder-<version>-linux-x86_64.AppImage
   ./ATBCmder-<version>-linux-x86_64.AppImage
   ```
   If your system lacks FUSE 2 (`libfuse2` / `libfuse2t64`), run without FUSE:
   ```bash
   ./ATBCmder-<version>-linux-x86_64.AppImage --appimage-extract-and-run
   ```

4. **Portable Binary Tarball (`.tar.gz` — `x86_64` & `arm64`, no root required)**:
   ```bash
   tar -xzf ATBCmder-<version>-linux-x86_64.tar.gz    # or -linux-arm64.tar.gz
   ./ATBCmder-<version>-linux-x86_64/bin/atbcmder
   ```
   Optional: symlink `./bin/atbcmder` into `~/.local/bin/atbcmder` and copy `atbcmder.desktop` / `atbcmder.svg` to `~/.local/share/`.

5. **Verify Checksums & Updating**:
   - Verify any downloaded package before installing using its matching `.sha256` sidecar:
     ```bash
     sha256sum -c ATBCmder-<version>-linux-x86_64.tar.gz.sha256
     ```

   - **Updates**: Portable `.AppImage` and `.tar.gz` builds support **in-app updates** (**Help → Check for Updates**, verified via SHA-256 and Ed25519 `.sig`). `.deb`, `.rpm`, and AUR installs are **notify-only** inside the app and update cleanly through `apt`, `dnf`, `zypper`, or `makepkg`/AUR.

---

## 3. Release Package Naming Guide

All downloadable release packages across macOS and Linux follow the unified convention **`ATBCmder-<version>-<platform>-<arch>.<ext>`** (while internal Debian/RPM metadata continues to use package name `atbcmder`, so commands like `sudo apt install atbcmder` and `sudo dnf install atbcmder` remain unchanged).

| Filename on GitHub Releases | Platform | Architecture | Format / Purpose |
|---|---|---|---|
| `ATBCmder-<ver>-macos-arm64.dmg` | macOS 12+ | Apple Silicon (`arm64`) | Standalone macOS disk image installer |
| `ATBCmder-<ver>-macos-x86_64.dmg` | macOS 12+ | Intel (`x86_64`) | Standalone macOS disk image installer |
| `ATBCmder-<ver>-macos-arm64.pkg` | macOS 13+ | Apple Silicon (`arm64`) | Signed Mac App Store PKG (Apple Silicon) |
| `ATBCmder-<ver>-macos-universal.pkg` | macOS 12+ | Universal (`arm64` + `x86_64`) | Signed Mac App Store Universal PKG |
| `ATBCmder-<ver>-linux-x86_64.AppImage` | Linux | `x86_64` | Single-file portable AppImage |
| `ATBCmder-<ver>-linux-x86_64.tar.gz` | Linux | `x86_64` | Extract-and-run portable archive |
| `ATBCmder-<ver>-linux-arm64.tar.gz` | Linux | `arm64` / `aarch64` | Extract-and-run portable archive |
| `ATBCmder-<ver>-linux-x86_64.deb` | Debian / Ubuntu | `x86_64` (`amd64`) | Native `.deb` package (package name: `atbcmder`) |
| `ATBCmder-<ver>-linux-arm64.deb` | Debian / Ubuntu | `arm64` (`aarch64`) | Native `.deb` package (package name: `atbcmder`) |
| `ATBCmder-<ver>-linux-x86_64.rpm` | Fedora / RHEL / openSUSE | `x86_64` | Native `.rpm` package (package name: `atbcmder`) |
| `ATBCmder-<ver>-linux-arm64.rpm` | Fedora / RHEL / openSUSE | `arm64` (`aarch64`) | Native `.rpm` package (package name: `atbcmder`) |
| `PKGBUILD`, `.SRCINFO` | Arch Linux | `x86_64` | AUR / `makepkg` build recipe (uses `linux-x86_64.tar.gz`) |
| `*.sha256`, `*.sig`, `checksums.txt`, `latest.json` | All | All | Integrity checksums, Ed25519 signatures, and updater manifest |
| `Packages`, `Packages.gz`, `Release`, `Release.gpg`, `InRelease`, `atbcmder.gpg`, `atbcmder.asc` | Linux (APT) | `amd64`, `arm64` | GPG-signed flat APT repository metadata (used automatically by `apt`; manual downloaders can ignore these) |

> [!NOTE]
> **Older releases (`3.5.0` / `3.5.1` and earlier)** used legacy filenames such as `ATBCmder-3.5.0-arm64.dmg`, `ATBCmder-3.5.0-x86_64.AppImage`, `atbcmder_<ver>_amd64.deb` / `_arm64.deb`, and `atbcmder-<ver>-1.x86_64.rpm` / `.aarch64.rpm`. ATBCmder's built-in updater accepts both legacy and unified filenames.
