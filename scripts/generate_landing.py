import os
import json

HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>ATBCmder — Two panels. Zero clicks. 专为 macOS 打造的高能双面板文件指挥中心</title>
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
            <a href="#dual-panel">双面板</a>
            <a href="#universal-preview">全能预览</a>
            <a href="#remote-vfs">远程文件</a>
            <a href="#system-tools">系统工具</a>
            <a href="#instant-search">极速搜索</a>
        </nav>
        <div style="display: flex; gap: 1rem; align-items: center;">
            <a href="https://apps.apple.com/app/atbcmder/id6792398333" class="btn-app-store">在 Mac App Store 下载</a>
            <a href="https://cmder.aitobox.com" target="_blank" class="btn-app-store" style="background-color: transparent; border: 1px solid var(--text-primary); color: var(--text-primary);">User Guide</a>
            <a href="mailto:cmder@aitobox.com" style="color: var(--text-secondary); text-decoration: none; font-size: 0.9rem; font-weight: 500; transition: color 0.2s;" onmouseover="this.style.color='var(--accent-blue)'" onmouseout="this.style.color='var(--text-secondary)'">Contact</a>
        </div>
    </div>
</header>

<main>
    <!-- Hero -->
    <section class="hero container">
        <div class="hero-banner">🚀 专为 macOS 深度打造 · 原生支持 Apple Silicon (M1-M4) & Intel (x86_64) 双架构 · 极客双面板效率利器</div>
        <h1>Two panels. Zero clicks.</h1>
        <h2>重新掌控你的 Mac 文件系统</h2>
        <p>告别传统访达的窗口散乱与无休止的鼠标拖拽。融合经典 Commander 全键盘盲操精髓与现代 macOS 视网膜设计，将数万文件调度、格式直读与跨云端数据协同，凝聚于指尖方寸。</p>
        
        <div class="hero-actions">
            <a href="https://apps.apple.com/app/atbcmder/id6792398333" class="btn-primary">在 Mac App Store 下载</a>
            <a href="https://cmder.aitobox.com" target="_blank" class="btn-secondary">User Guide</a>
            <a href="#dual-panel" class="btn-secondary">探索 5 大核心工作流 ↓</a>
        </div>

        <div class="hotspot-container">
            <span class="badge-hotspot">⚡ 100% 全键盘驱动 · 手不离键盘</span>
            <span class="badge-hotspot">📁 30+ 格式毫秒免开预览</span>
            <span class="badge-hotspot">🌐 NAS / 远程服务器零延迟直连</span>
        </div>

        <div class="mac-window">
            <div class="title-bar">
                <div class="traffic-lights">
                    <div class="traffic-light red"></div>
                    <div class="traffic-light yellow"></div>
                    <div class="traffic-light green"></div>
                </div>
            </div>
            <img src="../../resource/images/screenshots/dual_panel_list_and_thumbnails.png" alt="Hero Showcase" class="gallery-img">
        </div>
    </section>

    <!-- Theme 1: Dual Panel -->
    <section id="dual-panel" class="theme-section">
        <div class="container">
            <h2>双列并驱，零次点击。纯键盘盲操重构文件流转速度</h2>
            <p style="text-align: center; margin-bottom: 2rem;">Apple Silicon 和 Intel 架构双端优化，带来极致流畅的体验。</p>
            
            <div class="hotspot-container">
                <span class="badge-hotspot">[Tab] 焦点双向瞬切</span>
                <span class="badge-hotspot">[Cmd+B] 一秒穿透嵌套子目录</span>
                <span class="badge-hotspot">[Alt+F1/F2] 快速磁盘与卷选择</span>
            </div>

            <div class="tabs-container" data-target="img-dual-panel">
                <button class="pill-tab active" data-img="dual_panel_list_and_thumbnails.png">列表与缩略图</button>
                <button class="pill-tab" data-img="vertical_split_tree_thumbnails.png">目录树 + 缩略图</button>
                <button class="pill-tab" data-img="branch_view_flat_mode.png">平铺穿透模式</button>
                <button class="pill-tab" data-img="horizontal_split_thumbnails.png">上下水平分屏</button>
                <button class="pill-tab" data-img="dual_panel_tree_views.png">双独立目录树</button>
                <button class="pill-tab" data-img="horizontal_split_quick_view.png">上下快速预览</button>
            </div>

            <div class="mac-window">
                <div class="title-bar">
                    <div class="traffic-lights"><div class="traffic-light red"></div><div class="traffic-light yellow"></div><div class="traffic-light green"></div></div>
                </div>
                <img id="img-dual-panel" src="../../resource/images/screenshots/dual_panel_list_and_thumbnails.png" alt="Theme 1" class="gallery-img">
            </div>
        </div>
    </section>

    <!-- Theme 2: Universal Preview -->
    <section id="universal-preview" class="theme-section">
        <div class="container">
            <h2>告别繁重独立应用。轻敲按键，视网膜大图、文档与音视频跃然屏上</h2>
            
            <div class="hotspot-container">
                <span class="badge-hotspot">[Cmd+Q / 空格] 100ms 防抖即时预览</span>
                <span class="badge-hotspot">[F3] 30+ 格式原样直读</span>
                <span class="badge-hotspot">[F4] 原生语法高亮编辑</span>
            </div>

            <div class="tabs-container" data-target="img-universal-preview">
                <button class="pill-tab active" data-img="quick_view_image_preview.png">快速预览</button>
                <button class="pill-tab" data-img="pdf_document_viewer.png">PDF 文档</button>
                <button class="pill-tab" data-img="excel_spreadsheet_viewer.png">Excel 表格</button>
                <button class="pill-tab" data-img="video_player_viewer.png">视频播放</button>
                <button class="pill-tab" data-img="audio_player.png">音乐播放</button>
                <button class="pill-tab" data-img="markdown_viewer_toc.png">Markdown 大纲</button>
                <button class="pill-tab" data-img="epub_ebook_reader.png">EPUB 电子书</button>
                <button class="pill-tab" data-img="sqlite_database_viewer.png">SQLite 数据库</button>
                <button class="pill-tab" data-img="image_editor.png">图片标注编辑</button>
                <button class="pill-tab" data-img="text_file_editor.png">代码文本编辑</button>
                <button class="pill-tab" data-img="image_viewer.png">图片查看器</button>
                <button class="pill-tab" data-img="word_document_viewer.png">Word 文档</button>
                <button class="pill-tab" data-img="markdown_source_editor.png">Markdown 源码编辑</button>
                <button class="pill-tab" data-img="text_file_viewer.png">文本阅读器</button>
            </div>

            <div class="mac-window">
                <div class="title-bar">
                    <div class="traffic-lights"><div class="traffic-light red"></div><div class="traffic-light yellow"></div><div class="traffic-light green"></div></div>
                </div>
                <img id="img-universal-preview" src="../../resource/images/screenshots/quick_view_image_preview.png" alt="Theme 2" class="gallery-img">
            </div>
        </div>
    </section>

    <!-- Theme 3: Remote VFS -->
    <section id="remote-vfs" class="theme-section">
        <div class="container">
            <h2>本地、NAS 与云服务器融于一处。如同访问本地磁盘般丝滑</h2>
            
            <div class="hotspot-container">
                <span class="badge-hotspot">SSH 密钥 / 密码安全接入</span>
                <span class="badge-hotspot">局域网 SMB 自动发现</span>
                <span class="badge-hotspot">多线程断点续传队列</span>
            </div>

            <div class="tabs-container" data-target="img-remote-vfs">
                <button class="pill-tab active" data-img="manage_network_connections.png">连接管理器</button>
                <button class="pill-tab" data-img="chinese_ui_samba_remote_share.png">Samba 远程共享实机</button>
            </div>

            <div class="mac-window">
                <div class="title-bar">
                    <div class="traffic-lights"><div class="traffic-light red"></div><div class="traffic-light yellow"></div><div class="traffic-light green"></div></div>
                </div>
                <img id="img-remote-vfs" src="../../resource/images/screenshots/manage_network_connections.png" alt="Theme 3" class="gallery-img">
            </div>
        </div>
    </section>

    <!-- Theme 4: System Tools -->
    <section id="system-tools" class="theme-section">
        <div class="container">
            <h2>洞悉每一吉字节。全盘空间全景透视、应用深度清理与精准同步</h2>
            
            <div class="hotspot-container">
                <span class="badge-hotspot">毫秒级全盘大文件透视</span>
                <span class="badge-hotspot">残留配置与缓存连根拔起</span>
                <span class="badge-hotspot">CRC32 / MD5 字节级一致性校验</span>
            </div>

            <div class="tabs-container" data-target="img-system-tools">
                <button class="pill-tab active" data-img="disk_usage_analyzer.png">磁盘空间分析</button>
                <button class="pill-tab" data-img="app_uninstaller.png">应用深度卸载</button>
                <button class="pill-tab" data-img="system_cleaner.png">系统垃圾清理</button>
                <button class="pill-tab" data-img="synchronize_directories.png">目录双向同步</button>
                <button class="pill-tab" data-img="system_resource_monitor.png">系统硬件监视</button>
                <button class="pill-tab" data-img="preferences_settings_dialog.png">偏好设置</button>
            </div>

            <div class="mac-window">
                <div class="title-bar">
                    <div class="traffic-lights"><div class="traffic-light red"></div><div class="traffic-light yellow"></div><div class="traffic-light green"></div></div>
                </div>
                <img id="img-system-tools" src="../../resource/images/screenshots/disk_usage_analyzer.png" alt="Theme 4" class="gallery-img">
            </div>
        </div>
    </section>

    <!-- Theme 5: Instant Search -->
    <section id="instant-search" class="theme-section">
        <div class="container">
            <h2>千万级文件毫秒直达。指尖未离键盘，直奔思维目的地</h2>
            
            <div class="hotspot-container">
                <span class="badge-hotspot">[Cmd+F] 多条件秒级匹配</span>
                <span class="badge-hotspot">[Ctrl+D] 常用目录弹出书签</span>
                <span class="badge-hotspot">搜索结果直接投送至列表箱操作</span>
            </div>

            <div class="tabs-container" data-target="img-instant-search">
                <button class="pill-tab active" data-img="find_files_advanced_search.png">多条件复合搜索</button>
                <button class="pill-tab" data-img="directory_hotlist_bookmarks.png">常用目录书签</button>
                <button class="pill-tab" data-img="directory_history_dropdown.png">历史足迹回溯</button>
                <button class="pill-tab" data-img="calculate_directory_sizes.png">目录容量计算</button>
                <button class="pill-tab" data-img="directory_history_with_menu_bar.png">带菜单栏的历史记录</button>
            </div>

            <div class="mac-window">
                <div class="title-bar">
                    <div class="traffic-lights"><div class="traffic-light red"></div><div class="traffic-light yellow"></div><div class="traffic-light green"></div></div>
                </div>
                <img id="img-instant-search" src="../../resource/images/screenshots/find_files_advanced_search.png" alt="Theme 5" class="gallery-img">
            </div>

            <!-- Specs Matrix -->
            <div class="spec-matrix">
                <div class="spec-card">
                    <h3>双架构原生支持</h3>
                    <p>Apple Silicon (M1-M4) 与 Intel x86_64 全面原生优化。</p>
                </div>
                <div class="spec-card">
                    <h3>系统兼容要求</h3>
                    <p>macOS 12.0 (Monterey) 至 macOS 15+ (Sequoia)。</p>
                </div>
                <div class="spec-card">
                    <h3>官方安全保障</h3>
                    <p>专享 Mac App Store 沙盒隔离、恶意代码公证与自动静默升级。</p>
                </div>
                <div class="spec-card">
                    <h3>双矩阵键盘流</h3>
                    <p>经典 Total Commander (F3-F10) 与原生 macOS (Cmd/Opt) 键位无缝切换。</p>
                </div>
            </div>
        </div>
    </section>

    <!-- Conversion Banner -->
    <section class="conversion-banner">
        <div class="container">
            <h2>准备好升级你的 Mac 文件管理体验了吗？</h2>
            <div style="display: flex; justify-content: center; gap: 1rem;">
                <a href="https://apps.apple.com/app/atbcmder/id6792398333" class="btn-primary" style="background: white; color: var(--text-primary);">在 Mac App Store 下载</a>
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
            preloader.src = `../../resource/images/screenshots/${imgName}`;
            
            btn.addEventListener('click', () => {
                // Update active class
                buttons.forEach(b => b.classList.remove('active'));
                btn.classList.add('active');
                
                // Update image
                targetImg.style.opacity = '0.5';
                setTimeout(() => {
                    targetImg.src = `../../resource/images/screenshots/${imgName}`;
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

os.makedirs('docs/landing', exist_ok=True)
with open('docs/landing/index.html', 'w', encoding='utf-8') as f:
    f.write(HTML_TEMPLATE)

with open('landing_page.html', 'w', encoding='utf-8') as f:
    f.write('<meta http-equiv="refresh" content="0; url=docs/landing/index.html" />')

print("Successfully generated docs/landing/index.html and landing_page.html")
