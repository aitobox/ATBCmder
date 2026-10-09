import os
import json
from string import Template

HTML_TEMPLATE = Template("""<!DOCTYPE html>
<html lang="${lang}">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>${page_title}</title>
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

        h1, h2, h3 { font-weight: 700; letter-spacing: -0.02em; }
        h1 { font-size: clamp(2.5rem, 5vw, 4rem); line-height: 1.1; margin-bottom: 1rem; }
        h2 { font-size: clamp(2rem, 4vw, 3rem); margin-bottom: 1.5rem; text-align: center; }
        p { font-size: 1.125rem; color: var(--text-secondary); max-width: 800px; margin: 0 auto; }

        .container { width: 100%; max-width: 1200px; margin: 0 auto; padding: 0 1.5rem; }

        header {
            position: fixed; top: 0; left: 0; width: 100%; z-index: 100;
            background: var(--bg-surface); backdrop-filter: blur(20px);
            -webkit-backdrop-filter: blur(20px); border-bottom: 1px solid var(--glass-border); padding: 1rem 0;
        }

        .header-content { display: flex; justify-content: space-between; align-items: center; }
        .brand { font-weight: 700; font-size: 1.25rem; display: flex; align-items: center; gap: 0.5rem; }
        .version-pill { font-size: 0.75rem; background: #e2e8f0; padding: 0.2rem 0.5rem; border-radius: 1rem; color: #475569; }

        nav { display: flex; gap: 1.5rem; }
        nav a { text-decoration: none; color: var(--text-secondary); font-size: 0.9rem; font-weight: 500; transition: color 0.2s; }
        nav a:hover, nav a.active { color: var(--accent-blue); }

        .btn-app-store {
            background-color: var(--text-primary); color: white; padding: 0.6rem 1.2rem;
            border-radius: 2rem; text-decoration: none; font-weight: 600; font-size: 0.9rem;
            display: inline-flex; align-items: center; gap: 0.5rem; transition: transform 0.2s, background-color 0.2s;
        }
        .btn-app-store:hover { background-color: #000; transform: scale(1.02); }

        .hero { padding-top: 8rem; padding-bottom: 5rem; text-align: center; }
        .hero-banner {
            display: inline-block; background: #e0f2fe; color: var(--accent-blue); padding: 0.5rem 1rem;
            border-radius: 2rem; font-size: 0.875rem; font-weight: 600; margin-bottom: 1.5rem;
        }
        .hero p { margin-bottom: 2rem; }
        .hero-actions { display: flex; justify-content: center; gap: 1rem; margin-bottom: 4rem; }
        .btn-primary {
            background-color: var(--accent-blue); color: white; padding: 0.8rem 1.5rem; border-radius: 2rem;
            text-decoration: none; font-weight: 600; font-size: 1rem; transition: background-color 0.2s;
        }
        .btn-primary:hover { background-color: var(--accent-blue-hover); }
        .btn-secondary {
            background-color: white; color: var(--text-primary); border: 1px solid #cbd5e1; padding: 0.8rem 1.5rem;
            border-radius: 2rem; text-decoration: none; font-weight: 600; font-size: 1rem; transition: border-color 0.2s;
        }
        .btn-secondary:hover { border-color: var(--text-primary); }

        .mac-window {
            background: white; border-radius: 12px; box-shadow: 0 25px 50px -12px rgba(0, 0, 0, 0.25);
            overflow: hidden; border: 1px solid rgba(0,0,0,0.1); position: relative; margin: 0 auto;
        }
        .title-bar { height: 38px; background: #f1f1f1; display: flex; align-items: center; padding: 0 1rem; border-bottom: 1px solid #ddd; }
        .traffic-lights { display: flex; gap: 8px; }
        .traffic-light { width: 12px; height: 12px; border-radius: 50%; }
        .traffic-light.red { background: #ff5f56; }
        .traffic-light.yellow { background: #ffbd2e; }
        .traffic-light.green { background: #27c93f; }
        .mac-window img { display: block; width: 100%; height: auto; cursor: zoom-in; transition: opacity 0.3s ease; }

        .hotspot-container { display: flex; justify-content: center; flex-wrap: wrap; gap: 1rem; margin-top: 1.5rem; margin-bottom: 2rem; }
        .badge-hotspot {
            background: rgba(255, 255, 255, 0.6); backdrop-filter: blur(10px); -webkit-backdrop-filter: blur(10px);
            border: 1px solid var(--glass-border); padding: 0.5rem 1rem; border-radius: 2rem; font-size: 0.875rem;
            font-weight: 500; box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.05); display: flex; align-items: center; gap: 0.5rem;
        }

        .theme-section { padding: 6rem 0; border-top: 1px solid #e2e8f0; }
        .theme-section:nth-child(even) { background-color: white; }

        .tabs-container { display: flex; justify-content: center; flex-wrap: wrap; gap: 0.5rem; margin-bottom: 2rem; }
        .pill-tab {
            background: #f1f5f9; border: none; padding: 0.5rem 1rem; border-radius: 2rem; font-size: 0.875rem;
            font-weight: 500; color: var(--text-secondary); cursor: pointer; transition: all 0.2s;
        }
        .pill-tab:hover { background: #e2e8f0; }
        .pill-tab.active { background: var(--text-primary); color: white; }

        .spec-matrix { display: grid; grid-template-columns: repeat(auto-fit, minmax(250px, 1fr)); gap: 2rem; margin-top: 4rem; }
        .spec-card { background: white; padding: 2rem; border-radius: 12px; box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.05); border: 1px solid #e2e8f0; }
        .spec-card h3 { margin-bottom: 1rem; color: var(--text-primary); }
        .spec-card p { font-size: 1rem; color: var(--text-secondary); margin: 0; }

        .conversion-banner { background: var(--text-primary); color: white; padding: 6rem 0; text-align: center; }
        .conversion-banner h2 { color: white; margin-bottom: 2rem; }
        footer { background: #0f172a; color: #94a3b8; padding: 3rem 0; text-align: center; font-size: 0.875rem; }

        .lightbox-modal {
            position: fixed; top: 0; left: 0; width: 100%; height: 100%; background: rgba(0, 0, 0, 0.8);
            backdrop-filter: blur(5px); z-index: 1000; display: flex; justify-content: center; align-items: center;
            opacity: 0; pointer-events: none; transition: opacity 0.3s;
        }
        .lightbox-modal.active { opacity: 1; pointer-events: auto; }
        .lightbox-content { max-width: 90%; max-height: 90%; position: relative; }
        .lightbox-img { max-width: 100%; max-height: 90vh; border-radius: 8px; box-shadow: 0 25px 50px -12px rgba(0, 0, 0, 0.5); }
        .lightbox-close { position: absolute; top: -40px; right: 0; background: none; border: none; color: white; font-size: 2rem; cursor: pointer; }

        @media (max-width: 768px) { nav { display: none; } .hero-actions { flex-direction: column; padding: 0 2rem; } }
    </style>
</head>
<body>

<header>
    <div class="container header-content">
        <div class="brand">ATBCmder <span class="version-pill">${version_pill}</span></div>
        <nav>
            <a href="#dual-panel">${nav_dual_panel}</a>
            <a href="#universal-preview">${nav_universal_preview}</a>
            <a href="#remote-vfs">${nav_remote_vfs}</a>
            <a href="#system-tools">${nav_system_tools}</a>
            <a href="#instant-search">${nav_instant_search}</a>
        </nav>
        <div style="display: flex; gap: 1rem; align-items: center;">
            <a href="https://apps.apple.com/app/atbcmder/id6792398333" class="btn-app-store">${download_on_app_store}</a>
            <a href="https://cmder.aitobox.com" target="_blank" class="btn-app-store" style="background-color: transparent; border: 1px solid var(--text-primary); color: var(--text-primary);">${user_guide}</a>
            <a href="mailto:cmder@aitobox.com" style="color: var(--text-secondary); text-decoration: none; font-size: 0.9rem; font-weight: 500; transition: color 0.2s;" onmouseover="this.style.color='var(--accent-blue)'" onmouseout="this.style.color='var(--text-secondary)'">${contact}</a>
        </div>
    </div>
</header>

<main>
    <section class="hero container">
        <div class="hero-banner">${hero_banner}</div>
        <h1>${hero_headline}</h1>
        <h2>${hero_subtitle}</h2>
        <p>${hero_description}</p>
        
        <div class="hero-actions">
            <a href="https://apps.apple.com/app/atbcmder/id6792398333" class="btn-primary">${download_on_app_store}</a>
            <a href="https://cmder.aitobox.com" target="_blank" class="btn-secondary">${user_guide}</a>
            <a href="#dual-panel" class="btn-secondary">${hero_explore}</a>
        </div>

        <div class="hotspot-container">
            <span class="badge-hotspot">${hero_hotspot_1}</span>
            <span class="badge-hotspot">${hero_hotspot_2}</span>
            <span class="badge-hotspot">${hero_hotspot_3}</span>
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
            <h2>${theme1_heading}</h2>
            <p style="text-align: center; margin-bottom: 2rem;">${theme1_subheading}</p>
            
            <div class="hotspot-container">
                <span class="badge-hotspot">${theme1_hotspot_1}</span>
                <span class="badge-hotspot">${theme1_hotspot_2}</span>
                <span class="badge-hotspot">${theme1_hotspot_3}</span>
            </div>

            <div class="tabs-container" data-target="img-dual-panel">
                <button class="pill-tab active" data-img="dual_panel_list_and_thumbnails.png">${theme1_tab1}</button>
                <button class="pill-tab" data-img="vertical_split_tree_thumbnails.png">${theme1_tab2}</button>
                <button class="pill-tab" data-img="branch_view_flat_mode.png">${theme1_tab3}</button>
                <button class="pill-tab" data-img="horizontal_split_thumbnails.png">${theme1_tab4}</button>
                <button class="pill-tab" data-img="dual_panel_tree_views.png">${theme1_tab5}</button>
                <button class="pill-tab" data-img="horizontal_split_quick_view.png">${theme1_tab6}</button>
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
            <h2>${theme2_heading}</h2>
            
            <div class="hotspot-container">
                <span class="badge-hotspot">${theme2_hotspot_1}</span>
                <span class="badge-hotspot">${theme2_hotspot_2}</span>
                <span class="badge-hotspot">${theme2_hotspot_3}</span>
            </div>

            <div class="tabs-container" data-target="img-universal-preview">
                <button class="pill-tab active" data-img="quick_view_image_preview.png">${theme2_tab1}</button>
                <button class="pill-tab" data-img="pdf_document_viewer.png">${theme2_tab2}</button>
                <button class="pill-tab" data-img="excel_spreadsheet_viewer.png">${theme2_tab3}</button>
                <button class="pill-tab" data-img="video_player_viewer.png">${theme2_tab4}</button>
                <button class="pill-tab" data-img="audio_player.png">${theme2_tab5}</button>
                <button class="pill-tab" data-img="markdown_viewer_toc.png">${theme2_tab6}</button>
                <button class="pill-tab" data-img="epub_ebook_reader.png">${theme2_tab7}</button>
                <button class="pill-tab" data-img="sqlite_database_viewer.png">${theme2_tab8}</button>
                <button class="pill-tab" data-img="image_editor.png">${theme2_tab9}</button>
                <button class="pill-tab" data-img="text_file_editor.png">${theme2_tab10}</button>
                <button class="pill-tab" data-img="image_viewer.png">${theme2_tab11}</button>
                <button class="pill-tab" data-img="word_document_viewer.png">${theme2_tab12}</button>
                <button class="pill-tab" data-img="markdown_source_editor.png">${theme2_tab13}</button>
                <button class="pill-tab" data-img="text_file_viewer.png">${theme2_tab14}</button>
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
            <h2>${theme3_heading}</h2>
            
            <div class="hotspot-container">
                <span class="badge-hotspot">${theme3_hotspot_1}</span>
                <span class="badge-hotspot">${theme3_hotspot_2}</span>
                <span class="badge-hotspot">${theme3_hotspot_3}</span>
            </div>

            <div class="tabs-container" data-target="img-remote-vfs">
                <button class="pill-tab active" data-img="manage_network_connections.png">${theme3_tab1}</button>
                <button class="pill-tab" data-img="chinese_ui_samba_remote_share.png">${theme3_tab2}</button>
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
            <h2>${theme4_heading}</h2>
            
            <div class="hotspot-container">
                <span class="badge-hotspot">${theme4_hotspot_1}</span>
                <span class="badge-hotspot">${theme4_hotspot_2}</span>
                <span class="badge-hotspot">${theme4_hotspot_3}</span>
            </div>

            <div class="tabs-container" data-target="img-system-tools">
                <button class="pill-tab active" data-img="disk_usage_analyzer.png">${theme4_tab1}</button>
                <button class="pill-tab" data-img="app_uninstaller.png">${theme4_tab2}</button>
                <button class="pill-tab" data-img="system_cleaner.png">${theme4_tab3}</button>
                <button class="pill-tab" data-img="synchronize_directories.png">${theme4_tab4}</button>
                <button class="pill-tab" data-img="system_resource_monitor.png">${theme4_tab5}</button>
                <button class="pill-tab" data-img="preferences_settings_dialog.png">${theme4_tab6}</button>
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
            <h2>${theme5_heading}</h2>
            
            <div class="hotspot-container">
                <span class="badge-hotspot">${theme5_hotspot_1}</span>
                <span class="badge-hotspot">${theme5_hotspot_2}</span>
                <span class="badge-hotspot">${theme5_hotspot_3}</span>
            </div>

            <div class="tabs-container" data-target="img-instant-search">
                <button class="pill-tab active" data-img="find_files_advanced_search.png">${theme5_tab1}</button>
                <button class="pill-tab" data-img="directory_hotlist_bookmarks.png">${theme5_tab2}</button>
                <button class="pill-tab" data-img="directory_history_dropdown.png">${theme5_tab3}</button>
                <button class="pill-tab" data-img="calculate_directory_sizes.png">${theme5_tab4}</button>
                <button class="pill-tab" data-img="directory_history_with_menu_bar.png">${theme5_tab5}</button>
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
                    <h3>${spec1_title}</h3>
                    <p>${spec1_desc}</p>
                </div>
                <div class="spec-card">
                    <h3>${spec2_title}</h3>
                    <p>${spec2_desc}</p>
                </div>
                <div class="spec-card">
                    <h3>${spec3_title}</h3>
                    <p>${spec3_desc}</p>
                </div>
                <div class="spec-card">
                    <h3>${spec4_title}</h3>
                    <p>${spec4_desc}</p>
                </div>
            </div>
        </div>
    </section>

    <section class="conversion-banner">
        <div class="container">
            <h2>${conversion_heading}</h2>
            <div style="display: flex; justify-content: center; gap: 1rem;">
                <a href="https://apps.apple.com/app/atbcmder/id6792398333" class="btn-primary" style="background: white; color: var(--text-primary);">${download_on_app_store}</a>
                <a href="https://cmder.aitobox.com" target="_blank" class="btn-primary" style="background: transparent; color: white; border: 1px solid white;">${user_guide}</a>
            </div>
        </div>
    </section>
</main>

<footer>
    <div class="container">
        <p>© 2026 ATBCmder. All rights reserved.</p>
    </div>
</footer>

<div class="lightbox-modal" id="lightbox">
    <div class="lightbox-content">
        <button class="lightbox-close" id="lightbox-close">&times;</button>
        <img src="" alt="Full Resolution" class="lightbox-img" id="lightbox-img">
    </div>
</div>

<script>
    document.querySelectorAll('.tabs-container').forEach(container => {
        const targetImgId = container.getAttribute('data-target');
        const targetImg = document.getElementById(targetImgId);
        const buttons = container.querySelectorAll('.pill-tab');
        buttons.forEach(btn => {
            const imgName = btn.getAttribute('data-img');
            const preloader = new Image();
            preloader.src = `../../../resource/images/screenshots/$${imgName}`;
            btn.addEventListener('click', () => {
                buttons.forEach(b => b.classList.remove('active'));
                btn.classList.add('active');
                targetImg.style.opacity = '0.5';
                setTimeout(() => {
                    targetImg.src = `../../../resource/images/screenshots/$${imgName}`;
                    targetImg.alt = btn.innerText;
                    targetImg.style.opacity = '1';
                }, 150);
            });
        });
    });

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

    const sections = document.querySelectorAll('.theme-section');
    const navLinks = document.querySelectorAll('nav a');

    const observer = new IntersectionObserver((entries) => {
        entries.forEach(entry => {
            if (entry.isIntersecting) {
                const id = entry.target.getAttribute('id');
                navLinks.forEach(link => {
                    link.classList.remove('active');
                    if(link.getAttribute('href') === `#$${id}`) {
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
""")

def generate_pages():
    with open('docs/landing/locales.json', 'r', encoding='utf-8') as f:
        locales = json.load(f)
        
    for lang, strings in locales.items():
        # Inject the lang code into the dictionary to populate lang="${lang}" in HTML tag
        strings_copy = strings.copy()
        strings_copy['lang'] = lang
        
        # Verify keys match base english
        if lang != 'en':
            for key in locales['en'].keys():
                if key not in strings_copy and key != 'lang':
                    print(f"Warning: Key '{key}' missing in {lang}")
                    strings_copy[key] = locales['en'][key] # Fallback
        
        html_content = HTML_TEMPLATE.safe_substitute(**strings_copy)
        
        output_dir = f"docs/landing/{lang}"
        os.makedirs(output_dir, exist_ok=True)
        
        output_path = os.path.join(output_dir, 'index.html')
        with open(output_path, 'w', encoding='utf-8') as f:
            f.write(html_content)
        print(f"Generated {output_path}")

if __name__ == '__main__':
    generate_pages()
