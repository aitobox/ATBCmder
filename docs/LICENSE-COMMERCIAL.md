# ATBCmder Commercial License Notice

**ATBCmder** is released under a **dual-license** model: the open-source **GNU Affero General Public License v3.0 (AGPLv3)** (see [LICENSE](../LICENSE)) and the **ATBCmder Commercial License (`LicenseRef-ATBCmder-Commercial`)**.

---

## 1. Dual-Licensing Overview

| Edition | Intended Audience & Use Cases | Core Rights & Obligations |
|---|---|---|
| **Open Source (GNU AGPLv3)** | Personal study/research, internal non-distributed use without external network service, and AGPLv3-compatible open-source projects | Free to use and modify. If you distribute ATBCmder (including binaries) or **provide remote network interaction to users (AGPLv3 Section 13)**, you must release the complete corresponding source code under AGPLv3 to all recipients and network users. |
| **Commercial License** | Closed-source commercial integration, app store distribution, commercial SaaS / managed remote file services, enterprise customization, and SLA support | Granted via a separate written Commercial License Agreement signed with copyright holder **AiToBox**, waiving AGPLv3 copyleft and Section 13 network source-disclosure obligations for ATBCmder's own code (third-party dependencies remain subject to Section 3). |

---

## 2. When You Need a Commercial License

You or your organization must obtain a commercial license from **AiToBox** if you plan to use ATBCmder for any of the following:

1. **Closed-Source Integration & OEM Embedding**: Embedding ATBCmder source code, core components, or compiled artifacts into proprietary desktop software, enterprise suites, or hardware/appliance products without complying with AGPLv3 open-source obligations.
2. **Closed App Store Distribution**: Publishing ATBCmder or derivative products on channels such as the **macOS App Store** where store distribution terms, DRM/sandbox signing, or redistribution constraints conflict with AGPLv3.
3. **Commercial SaaS / Managed Remote Services & Private Commercial Delivery**: Operating ATBCmder to provide managed remote file-management services, cloud workspace access, or interactive network services to external customers or the public — or delivering closed-source private deployments — without releasing the complete corresponding server-side source code under AGPLv3 Section 13.
4. **Enterprise Support & Legal Assurance**: Requiring official commercial technical support, SLA response guarantees, custom feature development, intellectual property warranties, or formal commercial procurement contracts and invoices.

---

## 3. Scope & Third-Party Dependency Boundaries

> **Important Notice**: **The ATBCmder Commercial License covers only the ATBCmder codebase authored and copyrighted by AiToBox.** It does not alter, replace, or sublicense the original licenses of any third-party open-source components or external assets. Commercial licensees distributing or operating derivative products remain independently responsible for complying with the respective open-source or commercial licenses of all third-party dependencies listed below.

### 3.1 Core Framework & Optional Engine Boundaries

- **PySide6 / Qt 6 (`LGPLv3` / `Qt Commercial License`)**
  - ATBCmder builds its cross-platform native desktop interface on PySide6 (Qt for Python).
  - **Boundary**: The ATBCmder Commercial License does not include a Qt commercial license. When distributing a closed-source commercial product (including publishing to the **macOS App Store** or shipping standalone binary installers), the distributor must independently satisfy **LGPLv3** compliance obligations (such as keeping Qt dynamic libraries replaceable/relinkable by end users, supplying the required notices and LGPLv3 copy, and meeting app store LGPLv3 rules) or purchase a **Qt Commercial License** separately from The Qt Company.
- **Optional WebEngine Component (`PySide6-WebEngine`, `LGPLv3` / Chromium)**
  - ATBCmder reads EPUB books with its own parser, built on the Python standard library and `defusedxml` (PSF-2.0). It neither uses nor bundles `ebooklib` (AGPLv3), so EPUB reading is part of every commercial and App Store build.
  - **Boundary**: The optional, more faithful EPUB renderer relies on `PySide6-WebEngine` (**LGPLv3** / Chromium), which the ATBCmder Commercial License does not sublicense. Builds leave it out by default (`BUILD_WEBENGINE=0`); builds that include it must comply with its license terms.
- **Optional image decoders (`pillow-heif`, `rawpy`)**
  - **Usage**: HEIC pictures and RAW development on systems without a decoder of their own. Both are optional extras (`heif`, `raw`) that users install themselves; they are neither default dependencies nor part of release builds.
  - **Boundary**: The published `pillow-heif` packages contain `x265` (**GPLv2**) and `libheif` / `libde265` (**LGPLv3**); the `rawpy` packages contain `LibRaw` (**LGPLv2.1** or **CDDL-1.0**). The ATBCmder Commercial License does not sublicense them.
- **Optional viewer packages (`viewer-data`, `viewer-iso`, `viewer-3d`, `viewer-mobi`)**
  - **Usage**: Extras that users install themselves; they are neither default dependencies nor part of release builds. Without them, the viewer names the missing package.
  - **Boundary**: `viewer-data` uses `pyarrow` (Apache-2.0), `duckdb` (MIT) and `h5py` (BSD-3-Clause), and `viewer-3d` uses `trimesh` (MIT). `viewer-iso` uses `pycdlib` (**LGPLv2.1**) and `viewer-mobi` uses `mobi` (**GPLv3**). The ATBCmder Commercial License does not sublicense any of them. Do not include `viewer-iso` or `viewer-mobi` in a closed-source distribution without meeting the terms of these licenses; for `mobi` this means the GPL.
- **Go System Helper (`atbsys` / `Mole` Attribution)**
  - The companion Go helper `atbsys` (`src/atbsys-bridge/`) is authored by AiToBox for system status inspection, disk analysis, cleanup, and app uninstallation. Selected system-cleaning and disk-analysis rules are adapted from [Mole](https://github.com/tw93/Mole) (**MIT**). Third-party Go packages used by `atbsys` retain their original licenses.

- **Embedded Office Engine (`atboffice`)**
  - The Office viewer and editor use [ATBOffice](https://github.com/aitobox/ATBOffice), also authored by AiToBox and dual-licensed (`AGPL-3.0-only OR LicenseRef-ATBOffice-Commercial`). Its bundled Carlito, Caladea and Tinos fonts keep their own licenses.

### 3.2 Other Bundled Open-Source Dependencies & Assets

ATBCmder also relies on or bundles third-party libraries and assets (see `pyproject.toml` for the full dependency list):

- **Runtime & File/Network Dependencies**: Libraries such as `paramiko` (LGPLv2.1), `py7zr` (LGPLv2.1), `pyzipper` (MIT), `fsspec` (BSD-3-Clause), `cryptography` (Apache-2.0 / BSD), `Pillow` (MIT-CMU), `psd-tools` and `attrs` (MIT), `lupa` (MIT), `pypdf` (BSD-3-Clause), `Markdown` (BSD-3-Clause), `markdown-it-py` / `mdit-py-plugins` / `mdurl` (MIT), `python-calamine` (MIT), `msgspec` (BSD-3-Clause), `zstandard` / `lz4` (BSD-3-Clause), `msgpack` (Apache-2.0), `cbor2` (MIT), `docutils` (Public Domain / BSD-2-Clause; its GPL-licensed Emacs helper files are not part of the package and not distributed), `Pygments` (BSD-2-Clause), `defusedxml` (PSF-2.0), `python-docx` / `python-pptx` / `openpyxl` (MIT), `xlrd` (BSD-3-Clause), `msoffcrypto-tool` (MIT), `olefile` (BSD-2-Clause), and, when installed, `fonttools` and `brotli` (MIT).
- **Build & Packaging Toolchain**: `Nuitka` (Apache-2.0) and related build tools used to produce platform release packages.
- **Bundled Icon Assets**: Bundled icon assets include `Lucide` icons licensed under the **ISC License**.

When operating under a commercial license, you must retain all copyright notices, license texts, and attributions required by each third-party component's original license.

---

## 4. Contact for Commercial Licensing

- **Copyright Holder**: AiToBox
- **Commercial Contact Email**: `aitobox@outlook.com`
- **Repository**: <https://github.com/aitobox/ATBCmder>

When inquiring about a commercial license, please include the following information to help us prepare a tailored quote and licensing proposal:

1. Company or organization name and legal entity details;
2. Target use case (commercial desktop distribution / macOS App Store publication / OEM integration / commercial SaaS / private on-premises deployment);
3. Estimated number of endpoints, concurrent server nodes, or user seats;
4. Whether custom development or enterprise technical support (SLA) is needed.

> **Legal Notice**: This document summarizes ATBCmder's dual-licensing policy and boundaries for informational purposes. Exact commercial licensing scope, fees, term, and the rights and obligations of both parties are governed solely by the formally executed written *ATBCmder Commercial License Agreement* between **AiToBox** and the licensee.
