# ATBCmder for Linux — Installation & Usage Guide

ATBCmder runs natively on Linux (`x86_64` and `arm64`) with full dual-panel file management, built-in viewers/editors, archive & cloud/network VFS, integrated terminal support, disk analysis, and system monitoring.

Pre-built Linux packages are available from:
- **Download Mirror**: <https://storage.aitobox.com/@s/atbcenter/ATBCmder>
- **GitHub Releases**: <https://github.com/aitobox/ATBCmder/releases>

Every release artifact ships alongside a `.sha256` checksum and an Ed25519 `.sig` signature sidecar. For compiling from source or container packaging details, see [Linux Build, Packaging & Signing](build.md#8-linux-build-packaging--signing).

---

## 1. System Requirements

### Architecture & ABI Baselines

| Architecture | Minimum C / C++ Runtime | Supported Distributions (Minimum Versions) |
|---|---|---|
| **`x86_64`** (`amd64`) | **glibc >= 2.28**, **libstdc++ (`GLIBCXX >= 3.4.25`)** | Ubuntu 20.04+, Debian 10+, Fedora 36+, RHEL / AlmaLinux / Rocky Linux 8+, openSUSE Leap 15+, Arch Linux |
| **`arm64`** (`aarch64`) | **glibc >= 2.31**, **libstdc++ (`GLIBCXX >= 3.4.28`)** | Ubuntu 20.04+, Debian 11+, Raspberry Pi OS (Bullseye / Bookworm / Trixie), Fedora 36+, RHEL / AlmaLinux / Rocky Linux 9+, Arch Linux ARM |

### Display Server & Runtime Libraries

- **Display Servers**: Both **Wayland** and **X11** are supported (`QT_QPA_PLATFORM` defaults to `wayland;xcb`).
- **Desktop Host Libraries**: Requires standard Linux desktop libraries (`libGL.so.1`, `libEGL.so.1`, `libfontconfig.so.1`, `libdbus-1.so.3`, `libxkbcommon.so.0`, `libxkbcommon-x11.so.0`).
- **Bundled Components**: Portable `.tar.gz` and `.AppImage` releases bundle the Python 3.12 runtime, Qt 6 / PySide6, the static Go `atbsys` helper, and non-core XCB glue libraries (including `libxcb-cursor.so.0`), so minimal Ubuntu 20.04/22.04 and Fedora installs can run without installing `libxcb-cursor0` separately.
- **Optional System Utilities**:
  - `udisks2` (`udisksctl`) — safe unmounting and power-off when ejecting removable drives (`cm_Eject`).
  - `xdg-utils` (`xdg-open`, `xdg-mime`) — default application lookup and opening files externally.
  - `polkit` (`pkexec`) — privilege elevation prompts for administrative file operations.
  - `p7zip` / `unrar` — extra CLI archive codec support alongside built-in archive engines.

---

## 2. Package Formats at a Glance

| Package Format | Architecture | Best For | Installation Method | Update Mechanism |
|---|---|---|---|---|
| `ATBCmder-<ver>-linux-x86_64.tar.gz` | `x86_64` | Any Linux distro (no root required) | Extract and run `./bin/atbcmder` | In-app self-update (Ed25519 verified) |
| `ATBCmder-<ver>-linux-arm64.tar.gz` | `arm64` / `aarch64` | Any ARM64 Linux / SBC (no root required) | Extract and run `./bin/atbcmder` | In-app self-update (Ed25519 verified) |
| `ATBCmder-<ver>-linux-x86_64.AppImage` | `x86_64` | Single-file portable app | `chmod +x` and run directly | In-app self-update (Ed25519 verified) |
| `ATBCmder-<ver>-linux-x86_64.deb` / `-linux-arm64.deb` | `x86_64`, `arm64` | Debian, Ubuntu, Mint, Deepin, UOS | Official APT repository or `sudo apt install ./ATBCmder-<ver>-linux-<arch>.deb` | Upgrade via `apt` |
| `ATBCmder-<ver>-linux-x86_64.rpm` / `-linux-arm64.rpm` | `x86_64`, `arm64` | Fedora, RHEL, Rocky, Alma, openSUSE | Official RPM repository or `sudo dnf/zypper install` | Upgrade via `dnf` / `zypper` |
| AUR `atbcmder-bin` | `x86_64` | Arch Linux, Manjaro, EndeavourOS | `yay -S atbcmder-bin` / `paru -S atbcmder-bin` | Update via AUR helper (`yay` / `paru`) |

---

## 3. Installation & Usage by Package Format

### Portable Binary Tarball (`.tar.gz` — `x86_64` & `arm64`)

Ideal when you want an extract-and-run package without root privileges or system package manager changes.

1. **Extract the archive**:
   ```bash
   # x86_64 (replace <ver> with the release version, e.g. 3.4.0)
   tar -xzf ATBCmder-<ver>-linux-x86_64.tar.gz

   # arm64 / aarch64
   tar -xzf ATBCmder-<ver>-linux-arm64.tar.gz
   ```

2. **Launch ATBCmder**:
   ```bash
   ./ATBCmder-<ver>-linux-x86_64/bin/atbcmder
   # or on ARM64:
   ./ATBCmder-<ver>-linux-arm64/bin/atbcmder
   ```
   The `bin/atbcmder` launcher resolves symlinks automatically and sets `QT_QPA_PLATFORM=wayland;xcb` when unset. You can also run `./ATBCmder` directly inside the extracted folder.

3. **Optional CLI & Desktop Integration**:
   ```bash
   # Add a symlink to PATH
   mkdir -p ~/.local/bin
   ln -sf "$PWD/ATBCmder-<ver>-linux-x86_64/bin/atbcmder" ~/.local/bin/atbcmder

   # Optional desktop menu entry & icon (adjust Exec/Path to your extracted location)
   install -Dm644 ATBCmder-<ver>-linux-x86_64/atbcmder.desktop ~/.local/share/applications/atbcmder.desktop
   install -Dm644 ATBCmder-<ver>-linux-x86_64/atbcmder.svg ~/.local/share/icons/hicolor/scalable/apps/atbcmder.svg
   ```

4. **Uninstall**: Remove the extracted folder (and any symlink or `.desktop` file you created).

---

### AppImage (`ATBCmder-<ver>-linux-x86_64.AppImage`)

1. **Make executable and launch**:
   ```bash
   chmod +x ATBCmder-<ver>-linux-x86_64.AppImage
   ./ATBCmder-<ver>-linux-x86_64.AppImage
   ```

2. **Systems without FUSE 2** (e.g., newer Ubuntu/Debian minimal installs or containers):
   Either install `libfuse2` / `libfuse2t64` or run without FUSE:
   ```bash
   ./ATBCmder-<ver>-linux-x86_64.AppImage --appimage-extract-and-run
   ```

3. **Uninstall**: Delete the `.AppImage` file.

---

### Debian / Ubuntu (APT Repository & `.deb` — `amd64` & `arm64`)

Installs ATBCmder into `/opt/atbcmder`, creates `/usr/bin/atbcmder`, and registers the desktop entry, icons, and license files in `/usr/share/licenses/atbcmder/`.

- **Install & auto-upgrade via Official APT Repository (Recommended)**:
  ```bash
  curl -fsSL https://aitobox.github.io/ATBCmder/atbcmder.gpg | sudo tee /usr/share/keyrings/atbcmder.gpg >/dev/null
  curl -fsSL https://aitobox.github.io/ATBCmder/atbcmder.sources | sudo tee /etc/apt/sources.list.d/atbcmder.sources >/dev/null
  sudo apt update
  sudo apt install atbcmder
  ```
  Future releases upgrade automatically with `sudo apt update && sudo apt upgrade`.

- **Offline / Manual `.deb` Install**:
  ```bash
  sudo apt update
  sudo apt install ./ATBCmder-<ver>-linux-x86_64.deb   # or -linux-arm64.deb on ARM64
  ```
- **Launch**: Start **ATBCmder** from your desktop application launcher or run `atbcmder` in a terminal.
- **Uninstall**:
  ```bash
  sudo apt remove atbcmder
  ```

---

### Fedora / RHEL / openSUSE (RPM Repository & `.rpm` — `x86_64` & `aarch64`)

- **Install & auto-upgrade via Official RPM Repository (Recommended)**:
  - **Fedora / RHEL / Rocky Linux / AlmaLinux**:
    ```bash
    sudo curl -fsSL https://aitobox.github.io/ATBCmder/atbcmder.repo -o /etc/yum.repos.d/atbcmder.repo
    sudo dnf install atbcmder
    ```
  - **openSUSE**:
    ```bash
    sudo rpm --import https://aitobox.github.io/ATBCmder/atbcmder.asc
    sudo zypper addrepo -f https://aitobox.github.io/ATBCmder/atbcmder.repo
    sudo zypper refresh
    sudo zypper install atbcmder
    ```
- **Offline / Manual `.rpm` Install**:
  - **Fedora / RHEL / Rocky Linux / AlmaLinux**:
    ```bash
    sudo dnf install ./ATBCmder-<ver>-linux-x86_64.rpm   # or -linux-arm64.rpm on ARM64
    ```
  - **openSUSE**:
    ```bash
    sudo zypper install ./ATBCmder-<ver>-linux-x86_64.rpm   # or -linux-arm64.rpm on ARM64
    ```
- **Launch**: Start **ATBCmder** from your application menu or run `atbcmder`.
- **Uninstall**:
  ```bash
  sudo dnf remove atbcmder      # Fedora / RHEL
  sudo zypper remove atbcmder   # openSUSE
  ```

---

### Arch Linux (AUR `atbcmder-bin` — `x86_64`)

- **Install with an AUR helper**:
  ```bash
  yay -S atbcmder-bin
  # or
  paru -S atbcmder-bin
  ```
- **Manual build from a release `PKGBUILD`**:
  ```bash
  makepkg -si
  ```
- **Update & Uninstall**:
  ```bash
  yay -Syu                      # or paru -Syu
  sudo pacman -R atbcmder-bin   # uninstall
  ```

---

## 4. Verifying Downloads

Verify archive integrity with the matching `.sha256` sidecar before installing or extracting:

```bash
sha256sum -c ATBCmder-<ver>-linux-x86_64.tar.gz.sha256
```

Every release artifact also publishes a `.sig` Ed25519 signature covering both the exact filename and SHA-256 digest, verified automatically by ATBCmder's built-in updater.

---

## 5. Updating ATBCmder on Linux

Open **Help → Check for Updates** inside ATBCmder:

- **Portable `.tar.gz` (`x86_64` & `arm64`) and `.AppImage`**: ATBCmder scans the release mirror for your matching CPU architecture and install format, verifies both the SHA-256 digest and Ed25519 `.sig` signature, and atomically replaces the current installation when the target folder is writable. If the directory is read-only or signature verification is unavailable, ATBCmder safely falls back to showing the new version with an **Open Download Page** button.
- **`.deb`, `.rpm`, and AUR installs**: Managed by your system package manager or AUR helper. **Check for Updates** notifies you when a newer version is available and opens the download page (AUR builds also remind you to update via your AUR helper).

---

## 6. Configuration, Display & Troubleshooting

- **Configuration Directory**: Settings, hotlists, favorite tabs, and logs are stored in `~/.config/atbcmder` (override with `ATBCMDER_CONFIG_PATH`).
- **Forcing Wayland or X11**:
  ```bash
  QT_QPA_PLATFORM=wayland ./bin/atbcmder   # Force Wayland
  QT_QPA_PLATFORM=xcb ./bin/atbcmder       # Force X11 (XWayland)
  ```
- **Input Methods (IBus / `fcitx5`)**:
  - Wayland sessions use Qt's native `text-input` protocol.
  - On X11 with `fcitx5`, set `QT_IM_MODULE=ibus` to use `fcitx5`'s IBus compatibility frontend (`fcitx5-qt` bundling is planned for a future release).
- **Global Hotkeys**: Active in X11 sessions. Wayland compositors restrict applications from capturing global keystrokes, so global hotkeys are gracefully disabled under Wayland.
- **Keyring / Secret Service**: VFS passwords and cloud OAuth tokens use the desktop Secret Service (`gnome-keyring`, `kwallet`) when running; in minimal/headless environments without a Secret Service daemon, ATBCmder falls back cleanly to in-memory session storage.
- **Linux vs. macOS Feature Differences**: macOS-specific integrations (System Cleaner, App Uninstaller, Finder color tags, AirDrop / Share sheet, Quick Look / iWork preview, and `mount_smbfs`) are hidden on Linux. Core dual-panel operations, System Status (`/proc` & `/sys` metrics), Disk Usage Analyzer, Recent Changes, Universal Viewer, Archives, SFTP/FTP/WebDAV/Google Drive/Dropbox, Terminal integration, and `udisksctl` volume eject are supported natively.

---

## 7. Licensing

ATBCmder is dual-licensed under **GNU AGPLv3** ([LICENSE](../LICENSE)) and a **Commercial License** ([LICENSE-COMMERCIAL.md](LICENSE-COMMERCIAL.md)). Linux builds include all features free of charge for personal and AGPLv3-compatible use.
