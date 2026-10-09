import os
import json

HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>ATBCmder — Two panels. Zero clicks. High-performance dual-panel file commander designed for macOS.</title>
    <style>
        :root {
            --bg-base: #f8fafc;
            --bg-surface: rgba(255, 255, 255, 0.85);
            --text-primary: #0f172a;
            --text-secondary: #475569;
            --accent-blue: #0071e3;
            --accent-blue-hover: #0077ed;
            --glass-border: rgba(255, 255, 255, 0.2);
        }

        * { margin: 0; padding: 0; box-sizing: border-box; }
        
        body {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
            background-color: var(--bg-base);
            color: var(--text-primary);
            line-height: 1.6;
            -webkit-font-smoothing: antialiased;
            overflow-x: hidden;
        }

        /* Typography */
        h1, h2, h3 { font-weight: 700; letter-spacing: -0.02em; }
        h1 { font-size: clamp(2.5rem, 5vw, 4rem); line-height: 1.1; margin-bottom: 1rem; }
        h2 { font-size: clamp(2rem, 4vw, 3rem); margin-bottom: 1.5rem; text-align: center; }
        p { font-size: 1.125rem; color: var(--text-secondary); max-width: 800px; margin: 0 auto; }

        /* Container */
        .container {
            width: 100%;
            max-width: 1200px;
            margin: 0 auto;
            padding: 0 1.5rem;
        }

        /* Header */
        header {
            position: fixed;
            top: 0;
            left: 0;
            width: 100%;
            z-index: 100;
            background: var(--bg-surface);
            backdrop-filter: blur(20px);
            -webkit-backdrop-filter: blur(20px);
            border-bottom: 1px solid var(--glass-border);
            padding: 1rem 0;
        }

        .header-content {
            display: flex;
            justify-content: space-between;
            align-items: center;
        }

        .brand { font-weight: 700; font-size: 1.25rem; display: flex; align-items: center; gap: 0.5rem; }
        .version-pill { font-size: 0.75rem; background: #e2e8f0; padding: 0.2rem 0.5rem; border-radius: 1rem; color: #475569; }

        nav { display: flex; gap: 1.5rem; }
        nav a { text-decoration: none; color: var(--text-secondary); font-size: 0.9rem; font-weight: 500; transition: color 0.2s; }
        nav a:hover, nav a.active { color: var(--accent-blue); }

        .btn-app-store {
            background-color: var(--text-primary);
            color: white;
            padding: 0.6rem 1.2rem;
            border-radius: 2rem;
            text-decoration: none;
            font-weight: 600;
            font-size: 0.9rem;
            display: inline-flex;
            align-items: center;
            gap: 0.5rem;
            transition: transform 0.2s, background-color 0.2s;
        }
        .btn-app-store:hover { background-color: #000; transform: scale(1.02); }

        /* Hero */
        .hero {
            padding-top: 8rem;
            padding-bottom: 5rem;
            text-align: center;
        }

        .hero-banner {
            display: inline-block;
            background: #e0f2fe;
            color: var(--accent-blue);
            padding: 0.5rem 1rem;
            border-radius: 2rem;
            font-size: 0.875rem;
            font-weight: 600;
            margin-bottom: 1.5rem;
        }

        .hero p { margin-bottom: 2rem; }

        .hero-actions { display: flex; justify-content: center; gap: 1rem; margin-bottom: 4rem; }
        .btn-primary {
            background-color: var(--accent-blue);
            color: white;
            padding: 0.8rem 1.5rem;
            border-radius: 2rem;
            text-decoration: none;
            font-weight: 600;
            font-size: 1rem;
            transition: background-color 0.2s;
        }
        .btn-primary:hover { background-color: var(--accent-blue-hover); }
        .btn-secondary {
            background-color: white;
            color: var(--text-primary);
            border: 1px solid #cbd5e1;
            padding: 0.8rem 1.5rem;
            border-radius: 2rem;
            text-decoration: none;
            font-weight: 600;
            font-size: 1rem;
            transition: border-color 0.2s;
        }
        .btn-secondary:hover { border-color: var(--text-primary); }

        /* macOS Window */
        .mac-window {
            background: white;
            border-radius: 12px;
            box-shadow: 0 25px 50px -12px rgba(0, 0, 0, 0.25);
            overflow: hidden;
            border: 1px solid rgba(0,0,0,0.1);
            position: relative;
            margin: 0 auto;
        }
        
        .title-bar {
            height: 38px;
            background: #f1f1f1;
            display: flex;
            align-items: center;
            padding: 0 1rem;
            border-bottom: 1px solid #ddd;
        }

        .traffic-lights { display: flex; gap: 8px; }
        .traffic-light { width: 12px; height: 12px; border-radius: 50%; }
        .traffic-light.red { background: #ff5f56; }
        .traffic-light.yellow { background: #ffbd2e; }
        .traffic-light.green { background: #27c93f; }

        /* Image Display */
        .mac-window img {
            display: block;
            width: 100%;
            height: auto;
            cursor: zoom-in;
            transition: opacity 0.3s ease;
        }

        /* Hotspots */
        .hotspot-container {
            display: flex;
            justify-content: center;
            flex-wrap: wrap;
            gap: 1rem;
            margin-top: 1.5rem;
            margin-bottom: 2rem;
        }
        .badge-hotspot {
            background: rgba(255, 255, 255, 0.6);
            backdrop-filter: blur(10px);
            -webkit-backdrop-filter: blur(10px);
            border: 1px solid var(--glass-border);
            padding: 0.5rem 1rem;
            border-radius: 2rem;
            font-size: 0.875rem;
            font-weight: 500;
            box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.05);
            display: flex;
            align-items: center;
            gap: 0.5rem;
        }

        /* Theme Section */
        .theme-section { padding: 6rem 0; border-top: 1px solid #e2e8f0; }
        .theme-section:nth-child(even) { background-color: white; }

        /* Tabs */
        .tabs-container {
            display: flex;
            justify-content: center;
            flex-wrap: wrap;
            gap: 0.5rem;
            margin-bottom: 2rem;
        }
        .pill-tab {
            background: #f1f5f9;
            border: none;
            padding: 0.5rem 1rem;
            border-radius: 2rem;
            font-size: 0.875rem;
            font-weight: 500;
            color: var(--text-secondary);
            cursor: pointer;
            transition: all 0.2s;
        }
        .pill-tab:hover { background: #e2e8f0; }
        .pill-tab.active { background: var(--text-primary); color: white; }

        /* Spec Matrix */
        .spec-matrix {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(250px, 1fr));
            gap: 2rem;
            margin-top: 4rem;
        }
        .spec-card {
            background: white;
            padding: 2rem;
            border-radius: 12px;
            box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.05);
            border: 1px solid #e2e8f0;
        }
        .spec-card h3 { margin-bottom: 1rem; color: var(--text-primary); }
        .spec-card p { font-size: 1rem; color: var(--text-secondary); margin: 0; }

        /* Footer / Conversion */
        .conversion-banner {
            background: var(--text-primary);
            color: white;
            padding: 6rem 0;
            text-align: center;
        }
        .conversion-banner h2 { color: white; margin-bottom: 2rem; }
        footer {
            background: #0f172a;
            color: #94a3b8;
            padding: 3rem 0;
            text-align: center;
            font-size: 0.875rem;
        }
        footer a { color: #cbd5e1; text-decoration: none; }
        footer a:hover { text-decoration: underline; }

        /* Lightbox */
        .lightbox-modal {
            position: fixed;
            top: 0; left: 0; width: 100%; height: 100%;
            background: rgba(0, 0, 0, 0.8);
            backdrop-filter: blur(5px);
            z-index: 1000;
            display: flex;
            justify-content: center;
            align-items: center;
            opacity: 0;
            pointer-events: none;
            transition: opacity 0.3s;
        }
        .lightbox-modal.active { opacity: 1; pointer-events: auto; }
        .lightbox-content { max-width: 90%; max-height: 90%; position: relative; }
        .lightbox-img { max-width: 100%; max-height: 90vh; border-radius: 8px; box-shadow: 0 25px 50px -12px rgba(0, 0, 0, 0.5); }
        .lightbox-close {
            position: absolute; top: -40px; right: 0;
            background: none; border: none; color: white; font-size: 2rem; cursor: pointer;
        }

        /* Responsive */
        @media (max-width: 768px) {
            nav { display: none; }
            .hero-actions { flex-direction: column; padding: 0 2rem; }
        }
    </style>
</head>
<body>

<header>
    <div class="container header-content">
        <div class="brand">ATBCmder <span class="version-pill">macOS Native</span></div>
        <nav>
            <a href="#dual-panel">Dual Panel</a>
            <a href="#universal-preview">Universal Preview</a>
            <a href="#remote-vfs">Remote Files</a>
            <a href="#system-tools">System Tools</a>
            <a href="#instant-search">Instant Search</a>
        </nav>
        <div style="display: flex; gap: 1rem; align-items: center;">
            <a href="https://apps.apple.com/app/atbcmder/id6792398333" class="btn-app-store">Download on the Mac App Store</a>
            <a href="https://cmder.aitobox.com" target="_blank" class="btn-app-store" style="background-color: transparent; border: 1px solid var(--text-primary); color: var(--text-primary);">User Guide</a>
            <a href="mailto:cmder@aitobox.com" style="color: var(--text-secondary); text-decoration: none; font-size: 0.9rem; font-weight: 500; transition: color 0.2s;" onmouseover="this.style.color='var(--accent-blue)'" onmouseout="this.style.color='var(--text-secondary)'">Contact</a>
        </div>
    </div>
</header>

<main>
    <!-- Hero -->
    <section class="hero container">
        <div class="hero-banner">🚀 Deeply optimized for macOS · Native support for Apple Silicon (M1-M4) & Intel (x86_64) · The ultimate dual-panel productivity tool</div>
        <h1>Two panels. Zero clicks.</h1>
        <h2>Regain control of your Mac file system</h2>
        <p>Say goodbye to scattered Finder windows and endless mouse dragging. Combining the classic keyboard-driven Commander workflow with modern macOS Retina design, it brings tens of thousands of file operations, direct format reading, and cross-cloud data synergy right to your fingertips.</p>
        
        <div class="hero-actions">
            <a href="https://apps.apple.com/app/atbcmder/id6792398333" class="btn-primary">Download on the Mac App Store</a>
            <a href="https://cmder.aitobox.com" target="_blank" class="btn-secondary">User Guide</a>
            <a href="#dual-panel" class="btn-secondary">Explore 5 Core Workflows ↓</a>
        </div>

        <div class="hotspot-container">
            <span class="badge-hotspot">⚡ 100% Keyboard-driven · Keep your hands on the keys</span>
            <span class="badge-hotspot">📁 Instant preview for 30+ formats without opening</span>
            <span class="badge-hotspot">🌐 Zero-latency direct connection to NAS / remote servers</span>
        </div>

        <div class="mac-window">
            <div class="title-bar">
                <div class="traffic-lights">
                    <div class="traffic-light red"></div>
                    <div class="traffic-light yellow"></div>
                    <div class="traffic-light green"></div>
                </div>
            </div>
            <img src="../../../resource/images/screenshots/dual_panel_list_and_thumbnails.png" alt="Hero Showcase" class="gallery-img">
        </div>
    </section>

    <!-- Theme 1: Dual Panel -->
    <section id="dual-panel" class="theme-section">
        <div class="container">
            <h2>Dual panels, zero clicks. Pure keyboard navigation redefines file flow speed</h2>
            <p style="text-align: center; margin-bottom: 2rem;">Optimized for both Apple Silicon and Intel architectures, bringing the ultimate smooth experience.</p>
            
            <div class="hotspot-container">
                <span class="badge-hotspot">[Tab] Instant bi-directional focus switch</span>
                <span class="badge-hotspot">[Cmd+B] One-second nested subdirectory penetration</span>
                <span class="badge-hotspot">[Alt+F1/F2] Quick disk and volume selection</span>
            </div>

            <div class="tabs-container" data-target="img-dual-panel">
                <button class="pill-tab active" data-img="dual_panel_list_and_thumbnails.png">List & Thumbnails</button>
                <button class="pill-tab" data-img="vertical_split_tree_thumbnails.png">Tree + Thumbnails</button>
                <button class="pill-tab" data-img="branch_view_flat_mode.png">Flat Branch View</button>
                <button class="pill-tab" data-img="horizontal_split_thumbnails.png">Horizontal Split</button>
                <button class="pill-tab" data-img="dual_panel_tree_views.png">Dual Tree Views</button>
                <button class="pill-tab" data-img="horizontal_split_quick_view.png">Horizontal Quick View</button>
            </div>

            <div class="mac-window">
                <div class="title-bar">
                    <div class="traffic-lights"><div class="traffic-light red"></div><div class="traffic-light yellow"></div><div class="traffic-light green"></div></div>
                </div>
                <img id="img-dual-panel" src="../../../resource/images/screenshots/dual_panel_list_and_thumbnails.png" alt="Theme 1" class="gallery-img">
            </div>
        </div>
    </section>

    <!-- Theme 2: Universal Preview -->
    <section id="universal-preview" class="theme-section">
        <div class="container">
            <h2>Farewell to heavy standalone apps. A simple keystroke brings Retina images, documents, and media right to your screen</h2>
            
            <div class="hotspot-container">
                <span class="badge-hotspot">[Cmd+Q / Space] 100ms debounced instant preview</span>
                <span class="badge-hotspot">[F3] Native reading for 30+ formats</span>
                <span class="badge-hotspot">[F4] Native syntax highlighting editor</span>
            </div>

            <div class="tabs-container" data-target="img-universal-preview">
                <button class="pill-tab active" data-img="quick_view_image_preview.png">Quick View</button>
                <button class="pill-tab" data-img="pdf_document_viewer.png">PDF Document</button>
                <button class="pill-tab" data-img="excel_spreadsheet_viewer.png">Excel Spreadsheet</button>
                <button class="pill-tab" data-img="video_player_viewer.png">Video Player</button>
                <button class="pill-tab" data-img="audio_player.png">Audio Player</button>
                <button class="pill-tab" data-img="markdown_viewer_toc.png">Markdown TOC</button>
                <button class="pill-tab" data-img="epub_ebook_reader.png">EPUB eBook</button>
                <button class="pill-tab" data-img="sqlite_database_viewer.png">SQLite Database</button>
                <button class="pill-tab" data-img="image_editor.png">Image Editor</button>
                <button class="pill-tab" data-img="text_file_editor.png">Code Editor</button>
                <button class="pill-tab" data-img="image_viewer.png">Image Viewer</button>
                <button class="pill-tab" data-img="word_document_viewer.png">Word Document</button>
                <button class="pill-tab" data-img="markdown_source_editor.png">Markdown Source</button>
                <button class="pill-tab" data-img="text_file_viewer.png">Text Viewer</button>
            </div>

            <div class="mac-window">
                <div class="title-bar">
                    <div class="traffic-lights"><div class="traffic-light red"></div><div class="traffic-light yellow"></div><div class="traffic-light green"></div></div>
                </div>
                <img id="img-universal-preview" src="../../../resource/images/screenshots/quick_view_image_preview.png" alt="Theme 2" class="gallery-img">
            </div>
        </div>
    </section>

    <!-- Theme 3: Remote VFS -->
    <section id="remote-vfs" class="theme-section">
        <div class="container">
            <h2>Local, NAS, and Cloud servers in one place. As smooth as accessing local disks</h2>
            
            <div class="hotspot-container">
                <span class="badge-hotspot">Secure access with SSH keys / passwords</span>
                <span class="badge-hotspot">Local network SMB auto-discovery</span>
                <span class="badge-hotspot">Multi-threaded resume-supported transfer queue</span>
            </div>

            <div class="tabs-container" data-target="img-remote-vfs">
                <button class="pill-tab active" data-img="manage_network_connections.png">Connection Manager</button>
                <button class="pill-tab" data-img="chinese_ui_samba_remote_share.png">Samba Remote Share</button>
            </div>

            <div class="mac-window">
                <div class="title-bar">
                    <div class="traffic-lights"><div class="traffic-light red"></div><div class="traffic-light yellow"></div><div class="traffic-light green"></div></div>
                </div>
                <img id="img-remote-vfs" src="../../../resource/images/screenshots/manage_network_connections.png" alt="Theme 3" class="gallery-img">
            </div>
        </div>
    </section>

    <!-- Theme 4: System Tools -->
    <section id="system-tools" class="theme-section">
        <div class="container">
            <h2>Understand every gigabyte. Panoramic disk usage view, deep app uninstallation, and precise synchronization</h2>
            
            <div class="hotspot-container">
                <span class="badge-hotspot">Millisecond-level large file insight</span>
                <span class="badge-hotspot">Uproot leftover configs and caches</span>
                <span class="badge-hotspot">CRC32 / MD5 byte-level consistency check</span>
            </div>

            <div class="tabs-container" data-target="img-system-tools">
                <button class="pill-tab active" data-img="disk_usage_analyzer.png">Disk Usage Analyzer</button>
                <button class="pill-tab" data-img="app_uninstaller.png">App Uninstaller</button>
                <button class="pill-tab" data-img="system_cleaner.png">System Cleaner</button>
                <button class="pill-tab" data-img="synchronize_directories.png">Directory Sync</button>
                <button class="pill-tab" data-img="system_resource_monitor.png">Resource Monitor</button>
                <button class="pill-tab" data-img="preferences_settings_dialog.png">Preferences</button>
            </div>

            <div class="mac-window">
                <div class="title-bar">
                    <div class="traffic-lights"><div class="traffic-light red"></div><div class="traffic-light yellow"></div><div class="traffic-light green"></div></div>
                </div>
                <img id="img-system-tools" src="../../../resource/images/screenshots/disk_usage_analyzer.png" alt="Theme 4" class="gallery-img">
            </div>
        </div>
    </section>

    <!-- Theme 5: Instant Search -->
    <section id="instant-search" class="theme-section">
        <div class="container">
            <h2>Millisecond access to millions of files. Reach your mental destination without your fingers leaving the keyboard</h2>
            
            <div class="hotspot-container">
                <span class="badge-hotspot">[Cmd+F] Multi-condition sub-second match</span>
                <span class="badge-hotspot">[Ctrl+D] Directory bookmarks popup</span>
                <span class="badge-hotspot">Feed search results directly to list box for operations</span>
            </div>

            <div class="tabs-container" data-target="img-instant-search">
                <button class="pill-tab active" data-img="find_files_advanced_search.png">Advanced Search</button>
                <button class="pill-tab" data-img="directory_hotlist_bookmarks.png">Directory Bookmarks</button>
                <button class="pill-tab" data-img="directory_history_dropdown.png">History Dropdown</button>
                <button class="pill-tab" data-img="calculate_directory_sizes.png">Calculate Directory Sizes</button>
                <button class="pill-tab" data-img="directory_history_with_menu_bar.png">History with Menu Bar</button>
            </div>

            <div class="mac-window">
                <div class="title-bar">
                    <div class="traffic-lights"><div class="traffic-light red"></div><div class="traffic-light yellow"></div><div class="traffic-light green"></div></div>
                </div>
                <img id="img-instant-search" src="../../../resource/images/screenshots/find_files_advanced_search.png" alt="Theme 5" class="gallery-img">
            </div>

            <!-- Specs Matrix -->
            <div class="spec-matrix">
                <div class="spec-card">
                    <h3>Native Dual Architecture</h3>
                    <p>Comprehensively optimized for both Apple Silicon (M1-M4) and Intel x86_64.</p>
                </div>
                <div class="spec-card">
                    <h3>System Requirements</h3>
                    <p>macOS 12.0 (Monterey) up to macOS 15+ (Sequoia).</p>
                </div>
                <div class="spec-card">
                    <h3>Official Security Guarantee</h3>
                    <p>Exclusive Mac App Store sandbox isolation, malware notarization, and automatic silent updates.</p>
                </div>
                <div class="spec-card">
                    <h3>Dual Matrix Keyboard Flow</h3>
                    <p>Seamlessly switch between classic Total Commander (F3-F10) and native macOS (Cmd/Opt) keybindings.</p>
                </div>
            </div>
        </div>
    </section>

    <!-- Conversion Banner -->
    <section class="conversion-banner">
        <div class="container">
            <h2>Ready to upgrade your Mac file management experience?</h2>
            <div style="display: flex; justify-content: center; gap: 1rem;">
                <a href="https://apps.apple.com/app/atbcmder/id6792398333" class="btn-primary" style="background: white; color: var(--text-primary);">Download on the Mac App Store</a>
                <a href="https://cmder.aitobox.com" target="_blank" class="btn-primary" style="background: transparent; color: white; border: 1px solid white;">User Guide</a>
            </div>
        </div>
    </section>
</main>

<footer>
    <div class="container">
        <p>© 2026 ATBCmder. All rights reserved.</p>
    </div>
</footer>

<!-- Lightbox Modal -->
<div class="lightbox-modal" id="lightbox">
    <div class="lightbox-content">
        <button class="lightbox-close" id="lightbox-close">&times;</button>
        <img src="" alt="Full Resolution" class="lightbox-img" id="lightbox-img">
    </div>
</div>

<script>
    // Tab Switcher logic
    document.querySelectorAll('.tabs-container').forEach(container => {
        const targetImgId = container.getAttribute('data-target');
        const targetImg = document.getElementById(targetImgId);
        
        // Preload images
        const buttons = container.querySelectorAll('.pill-tab');
        buttons.forEach(btn => {
            const imgName = btn.getAttribute('data-img');
            const preloader = new Image();
            preloader.src = `../../../../resource/images/screenshots/${imgName}`;
            
            btn.addEventListener('click', () => {
                // Update active class
                buttons.forEach(b => b.classList.remove('active'));
                btn.classList.add('active');
                
                // Update image
                targetImg.style.opacity = '0.5';
                setTimeout(() => {
                    targetImg.src = `../../../../resource/images/screenshots/${imgName}`;
                    targetImg.alt = btn.innerText;
                    targetImg.style.opacity = '1';
                }, 150);
            });
        });
    });

    // Lightbox Logic
    const lightbox = document.getElementById('lightbox');
    const lightboxImg = document.getElementById('lightbox-img');
    const lightboxClose = document.getElementById('lightbox-close');

    document.querySelectorAll('.gallery-img').forEach(img => {
        img.addEventListener('click', () => {
            lightboxImg.src = img.src;
            lightbox.classList.add('active');
            document.body.style.overflow = 'hidden';
        });
    });

    const closeLightbox = () => {
        lightbox.classList.remove('active');
        document.body.style.overflow = 'auto';
    };

    lightboxClose.addEventListener('click', closeLightbox);
    lightbox.addEventListener('click', (e) => {
        if(e.target === lightbox) closeLightbox();
    });
    document.addEventListener('keydown', (e) => {
        if(e.key === 'Escape') closeLightbox();
    });

    // ScrollSpy
    const sections = document.querySelectorAll('.theme-section');
    const navLinks = document.querySelectorAll('nav a');

    const observer = new IntersectionObserver((entries) => {
        entries.forEach(entry => {
            if (entry.isIntersecting) {
                const id = entry.target.getAttribute('id');
                navLinks.forEach(link => {
                    link.classList.remove('active');
                    if(link.getAttribute('href') === `#${id}`) {
                        link.classList.add('active');
                    }
                });
            }
        });
    }, { threshold: 0.5 });

    sections.forEach(section => observer.observe(section));
</script>

</body>
</html>
"""

os.makedirs('docs/landing/en', exist_ok=True)
with open('docs/landing/en/index.html', 'w', encoding='utf-8') as f:
    f.write(HTML_TEMPLATE)

with open('landing_page_en.html', 'w', encoding='utf-8') as f:
    f.write('<meta http-equiv="refresh" content="0; url=docs/landing/en/index.html" />')

print("Successfully generated docs/landing/en/index.html and landing_page_en.html")
