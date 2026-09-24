package uninstall

import (
	"encoding/json"
	"encoding/xml"
	"fmt"
	"io/fs"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
	"sync"
	"time"
)

// AppRemnant represents an associated remnant file or directory for an application.
type AppRemnant struct {
	Path      string `json:"path"`
	SizeBytes int64  `json:"size_bytes"`
	Category  string `json:"category"`
}

// AppInfo represents installed macOS application details and remnants.
type AppInfo struct {
	Name        string       `json:"name"`
	BundleID    string       `json:"bundle_id"`
	Version     string       `json:"version"`
	SizeBytes   int64        `json:"size_bytes"`
	Path        string       `json:"path"`
	IconPath    string       `json:"icon_path"`
	InstallDate string       `json:"install_date"` // ISO 8601 date: "2024-03-15" or ""
	Remnants    []AppRemnant `json:"remnants,omitempty"`
}

// AppListResult represents list of installed applications.
type AppListResult struct {
	Apps []AppInfo `json:"apps"`
}

// UninstallPreview represents dry-run preview for uninstalling an application.
type UninstallPreview struct {
	App        AppInfo      `json:"app"`
	Remnants   []AppRemnant `json:"remnants"`
	TotalBytes int64        `json:"total_bytes"`
}

// UninstallProgress represents streaming progress during execution.
type UninstallProgress struct {
	Type    string `json:"type"`
	AppName string `json:"app_name"`
	Done    int    `json:"done"`
	Total   int    `json:"total"`
}

// UninstallResult represents completion summary.
type UninstallResult struct {
	Type       string   `json:"type"`
	AppName    string   `json:"app_name"`
	FreedBytes int64    `json:"freed_bytes"`
	Success    bool     `json:"success"`
	Errors     []string `json:"errors,omitempty"`
}

// ListApps scans standard macOS application directories (/Applications and ~/Applications).
func ListApps() (*AppListResult, error) {
	home, _ := os.UserHomeDir()
	dirs := []string{"/Applications"}
	if home != "" {
		dirs = append(dirs, filepath.Join(home, "Applications"))
	}
	return ListAppsWithDirs(dirs)
}

// ListAppsWithDirs scans the specified directories for .app bundles.
func ListAppsWithDirs(dirs []string) (*AppListResult, error) {
	var appPaths []string
	for _, dir := range dirs {
		entries, err := os.ReadDir(dir)
		if err != nil {
			continue
		}
		for _, entry := range entries {
			full := filepath.Join(dir, entry.Name())
			if strings.HasSuffix(entry.Name(), ".app") {
				appPaths = append(appPaths, full)
			} else if entry.IsDir() && !strings.HasPrefix(entry.Name(), ".") {
				// Search one level deep (e.g., /Applications/Utilities/*.app)
				subEntries, err := os.ReadDir(full)
				if err == nil {
					for _, sub := range subEntries {
						if strings.HasSuffix(sub.Name(), ".app") {
							appPaths = append(appPaths, filepath.Join(full, sub.Name()))
						}
					}
				}
			}
		}
	}

	// Concurrently inspect app bundles
	type result struct {
		app AppInfo
		err error
	}

	resChan := make(chan result, len(appPaths))
	var wg sync.WaitGroup
	sem := make(chan struct{}, 8) // Limit concurrent workers

	for _, p := range appPaths {
		wg.Add(1)
		go func(appPath string) {
			defer wg.Done()
			sem <- struct{}{}
			defer func() { <-sem }()

			info, err := ReadAppBundle(appPath)
			resChan <- result{app: info, err: err}
		}(p)
	}

	wg.Wait()
	close(resChan)

	var apps []AppInfo
	for r := range resChan {
		if r.err == nil && r.app.Name != "" {
			apps = append(apps, r.app)
		}
	}

	sort.Slice(apps, func(i, j int) bool {
		return strings.ToLower(apps[i].Name) < strings.ToLower(apps[j].Name)
	})

	return &AppListResult{Apps: apps}, nil
}

// ReadAppBundle inspects a single .app bundle directory and returns AppInfo.
func ReadAppBundle(appPath string) (AppInfo, error) {
	fi, err := os.Stat(appPath)
	if err != nil || !fi.IsDir() {
		return AppInfo{}, fmt.Errorf("invalid app path: %s", appPath)
	}

	baseName := strings.TrimSuffix(filepath.Base(appPath), ".app")
	plistPath := filepath.Join(appPath, "Contents", "Info.plist")

	name, bundleID, version, iconFile := parseInfoPlist(plistPath)
	if name == "" {
		name = baseName
	}

	size, _ := measurePath(appPath)

	iconPath := ""
	if iconFile != "" {
		cand := filepath.Join(appPath, "Contents", "Resources", iconFile)
		if _, err := os.Stat(cand); err == nil {
			iconPath = cand
		} else if !strings.HasSuffix(iconFile, ".icns") {
			candIcns := cand + ".icns"
			if _, err := os.Stat(candIcns); err == nil {
				iconPath = candIcns
			}
		}
	}

	return AppInfo{
		Name:        name,
		BundleID:    bundleID,
		Version:     version,
		SizeBytes:   size,
		Path:        appPath,
		IconPath:    iconPath,
		InstallDate: appInstallDate(appPath),
	}, nil
}

// appInstallDate returns the installation date of an .app bundle as "YYYY-MM-DD".
// Strategy:
//  1. mdls -name kMDItemDateAdded — Spotlight metadata, most accurate "added" timestamp.
//  2. os.Stat ModTime fallback — .app directory modification time.
//  3. Returns "" if both fail.
func appInstallDate(appPath string) string {
	// 1. Try mdls kMDItemDateAdded
	if _, err := exec.LookPath("mdls"); err == nil {
		out, err := exec.Command("mdls", "-name", "kMDItemDateAdded", "-raw", appPath).Output()
		if err == nil {
			raw := strings.TrimSpace(string(out))
			// mdls -raw returns "(null)" when unavailable
			if raw != "" && raw != "(null)" {
				// Format: "2024-03-15 10:23:45 +0000"
				for _, layout := range []string{
					"2006-01-02 15:04:05 -0700",
					"2006-01-02 15:04:05 +0000",
					time.RFC3339,
				} {
					if t, err := time.Parse(layout, raw); err == nil {
						return t.Local().Format("2006-01-02")
					}
				}
			}
		}
	}

	// 2. Fallback: directory modification time
	if fi, err := os.Stat(appPath); err == nil {
		return fi.ModTime().Local().Format("2006-01-02")
	}

	return ""
}

// parseInfoPlist extracts metadata from Info.plist via plutil or fallback regex/XML parsing.
func parseInfoPlist(plistPath string) (name, bundleID, version, iconFile string) {
	data, err := os.ReadFile(plistPath)
	if err != nil {
		return "", "", "", ""
	}

	// 1. Try plutil -convert json -o - (built-in on macOS, handles binary plist)
	if _, err := exec.LookPath("plutil"); err == nil {
		cmd := exec.Command("plutil", "-convert", "json", "-o", "-", plistPath)
		out, err := cmd.Output()
		if err == nil {
			var m map[string]any
			if json.Unmarshal(out, &m) == nil {
				if dName, ok := m["CFBundleDisplayName"].(string); ok && dName != "" {
					name = dName
				} else if cName, ok := m["CFBundleName"].(string); ok && cName != "" {
					name = cName
				}
				if bID, ok := m["CFBundleIdentifier"].(string); ok {
					bundleID = bID
				}
				if v, ok := m["CFBundleShortVersionString"].(string); ok && v != "" {
					version = v
				} else if v, ok := m["CFBundleVersion"].(string); ok {
					version = v
				}
				if icon, ok := m["CFBundleIconFile"].(string); ok {
					iconFile = icon
				}
				return name, bundleID, version, iconFile
			}
		}
	}

	// 2. Fallback text/XML extraction
	strData := string(data)
	name = extractPlistKey(strData, "CFBundleDisplayName")
	if name == "" {
		name = extractPlistKey(strData, "CFBundleName")
	}
	bundleID = extractPlistKey(strData, "CFBundleIdentifier")
	version = extractPlistKey(strData, "CFBundleShortVersionString")
	if version == "" {
		version = extractPlistKey(strData, "CFBundleVersion")
	}
	iconFile = extractPlistKey(strData, "CFBundleIconFile")

	return name, bundleID, version, iconFile
}

func extractPlistKey(xmlContent, key string) string {
	pattern := fmt.Sprintf(`<key>%s</key>\s*<string>([^<]+)</string>`, regexp.QuoteMeta(key))
	re := regexp.MustCompile(pattern)
	matches := re.FindStringSubmatch(xmlContent)
	if len(matches) > 1 {
		return strings.TrimSpace(matches[1])
	}
	return ""
}

// PreviewUninstall inspects an app and searches for associated remnants.
func PreviewUninstall(target string) (*UninstallPreview, error) {
	home, _ := os.UserHomeDir()
	appDirs := []string{"/Applications"}
	if home != "" {
		appDirs = append(appDirs, filepath.Join(home, "Applications"))
	}
	return PreviewUninstallWithHome(target, home, appDirs)
}

// PreviewUninstallWithHome allows specifying home and app directory search paths.
func PreviewUninstallWithHome(target, homeDir string, appDirs []string) (*UninstallPreview, error) {
	app := AppInfo{Name: target, BundleID: target}

	// Check if target is a direct path to an app
	if strings.HasSuffix(target, ".app") {
		app.Path = target
		if fi, err := os.Stat(target); err == nil && fi.IsDir() {
			if info, err := ReadAppBundle(target); err == nil {
				app = info
			}
		}
	}

	// If not found yet, scan appDirs for matching bundle_id or name
	if app.Path == "" || app.BundleID == target {
		listRes, err := ListAppsWithDirs(appDirs)
		if err == nil {
			targetLower := strings.ToLower(strings.TrimSpace(target))
			// Match bundle ID exact or case-insensitive
			for _, a := range listRes.Apps {
				if strings.ToLower(a.BundleID) == targetLower {
					app = a
					break
				}
			}
			// Match app name exact or case-insensitive
			if app.Path == "" {
				for _, a := range listRes.Apps {
					if strings.ToLower(a.Name) == targetLower {
						app = a
						break
					}
				}
			}
		}
	}

	// Search remnants
	remnants := SearchRemnants(app, homeDir)

	var totalBytes int64 = app.SizeBytes
	for _, r := range remnants {
		totalBytes += r.SizeBytes
	}

	return &UninstallPreview{
		App:        app,
		Remnants:   remnants,
		TotalBytes: totalBytes,
	}, nil
}

// SearchRemnants locates orphaned and associated files matching the app in ~/Library.
func SearchRemnants(app AppInfo, homeDir string) []AppRemnant {
	if homeDir == "" {
		return nil
	}

	libDir := filepath.Join(homeDir, "Library")
	if _, err := os.Stat(libDir); err != nil {
		return nil
	}

	var remnants []AppRemnant
	seen := make(map[string]bool)

	addRemnant := func(path, category string) {
		cleanP := filepath.Clean(path)
		if cleanP == "" || cleanP == "/" || cleanP == homeDir || cleanP == libDir {
			return
		}
		if seen[cleanP] {
			return
		}
		fi, err := os.Stat(cleanP)
		if err != nil {
			return
		}
		seen[cleanP] = true
		size, _ := measurePath(cleanP)
		_ = fi
		remnants = append(remnants, AppRemnant{
			Path:      cleanP,
			SizeBytes: size,
			Category:  category,
		})
	}

	bundleID := strings.TrimSpace(app.BundleID)
	name := strings.TrimSpace(app.Name)
	bLower := strings.ToLower(bundleID)
	nLower := strings.ToLower(name)

	// 1. Preferences (~/Library/Preferences)
	prefDir := filepath.Join(libDir, "Preferences")
	if entries, err := os.ReadDir(prefDir); err == nil {
		for _, e := range entries {
			eLower := strings.ToLower(e.Name())
			if bundleID != "" && strings.Contains(eLower, bLower) {
				addRemnant(filepath.Join(prefDir, e.Name()), "Preferences")
			} else if len(nLower) >= 4 && strings.HasPrefix(eLower, nLower) {
				addRemnant(filepath.Join(prefDir, e.Name()), "Preferences")
			}
		}
	}

	// 2. Caches (~/Library/Caches)
	cacheDir := filepath.Join(libDir, "Caches")
	if entries, err := os.ReadDir(cacheDir); err == nil {
		for _, e := range entries {
			eLower := strings.ToLower(e.Name())
			if (bundleID != "" && eLower == bLower) || (nLower != "" && eLower == nLower) {
				addRemnant(filepath.Join(cacheDir, e.Name()), "Caches")
			} else if bundleID != "" && strings.Contains(eLower, bLower) {
				addRemnant(filepath.Join(cacheDir, e.Name()), "Caches")
			}
		}
	}

	// 3. Application Support (~/Library/Application Support)
	appSupportDir := filepath.Join(libDir, "Application Support")
	if entries, err := os.ReadDir(appSupportDir); err == nil {
		for _, e := range entries {
			eLower := strings.ToLower(e.Name())
			if (bundleID != "" && eLower == bLower) || (nLower != "" && eLower == nLower) {
				addRemnant(filepath.Join(appSupportDir, e.Name()), "Application Support")
			}
		}
	}

	// 4. Saved Application State (~/Library/Saved Application State)
	savedStateDir := filepath.Join(libDir, "Saved Application State")
	if entries, err := os.ReadDir(savedStateDir); err == nil {
		for _, e := range entries {
			eLower := strings.ToLower(e.Name())
			if bundleID != "" && (eLower == bLower+".savedstate" || strings.HasPrefix(eLower, bLower)) {
				addRemnant(filepath.Join(savedStateDir, e.Name()), "Saved Application State")
			} else if nLower != "" && eLower == nLower+".savedstate" {
				addRemnant(filepath.Join(savedStateDir, e.Name()), "Saved Application State")
			}
		}
	}

	// 5. LaunchAgents (~/Library/LaunchAgents)
	launchAgentsDir := filepath.Join(libDir, "LaunchAgents")
	if entries, err := os.ReadDir(launchAgentsDir); err == nil {
		for _, e := range entries {
			eLower := strings.ToLower(e.Name())
			if bundleID != "" && strings.Contains(eLower, bLower) {
				addRemnant(filepath.Join(launchAgentsDir, e.Name()), "LaunchAgents")
			} else if len(nLower) >= 4 && strings.HasPrefix(eLower, nLower) {
				addRemnant(filepath.Join(launchAgentsDir, e.Name()), "LaunchAgents")
			}
		}
	}

	// 6. Containers (~/Library/Containers)
	containersDir := filepath.Join(libDir, "Containers")
	if entries, err := os.ReadDir(containersDir); err == nil {
		for _, e := range entries {
			eLower := strings.ToLower(e.Name())
			if bundleID != "" && (eLower == bLower || strings.Contains(eLower, bLower)) {
				addRemnant(filepath.Join(containersDir, e.Name()), "Containers")
			}
		}
	}

	// 7. Logs (~/Library/Logs)
	logsDir := filepath.Join(libDir, "Logs")
	if entries, err := os.ReadDir(logsDir); err == nil {
		for _, e := range entries {
			eLower := strings.ToLower(e.Name())
			if (bundleID != "" && eLower == bLower) || (nLower != "" && eLower == nLower) {
				addRemnant(filepath.Join(logsDir, e.Name()), "Logs")
			}
		}
	}

	return remnants
}

// IsSystemApp checks if the app is a macOS system application or protected Apple bundle.
func IsSystemApp(app AppInfo) bool {
	p := filepath.Clean(app.Path)
	if strings.HasPrefix(p, "/System/") || p == "/System" || strings.HasPrefix(p, "/System/Cryptexes/") {
		return true
	}
	if resolved, err := filepath.EvalSymlinks(p); err == nil {
		if strings.HasPrefix(resolved, "/System/") || strings.HasPrefix(resolved, "/System/Cryptexes/") {
			return true
		}
	}
	if strings.HasPrefix(p, "/Library/Apple/") {
		return true
	}
	if strings.HasPrefix(p, "/usr/") || strings.HasPrefix(p, "/bin/") || strings.HasPrefix(p, "/sbin/") {
		return true
	}

	bLower := strings.ToLower(app.BundleID)
	if strings.HasPrefix(bLower, "com.apple.") {
		// Allow test apps created in /tmp or user home directory
		home, _ := os.UserHomeDir()
		if home != "" && strings.HasPrefix(p, home) {
			return false
		}
		if strings.HasPrefix(p, "/tmp/") || strings.HasPrefix(p, os.TempDir()) {
			return false
		}
		return true
	}
	return false
}

// ExecuteUninstall removes the application bundle and/or its remnants.
func ExecuteUninstall(target string, remnantsOnly bool, stream bool) (*UninstallResult, error) {
	home, _ := os.UserHomeDir()
	appDirs := []string{"/Applications"}
	if home != "" {
		appDirs = append(appDirs, filepath.Join(home, "Applications"))
	}
	return ExecuteUninstallWithHome(target, home, appDirs, remnantsOnly, stream)
}

// ExecuteUninstallWithHome removes the application and remnants, streaming progress.
func ExecuteUninstallWithHome(target, homeDir string, appDirs []string, remnantsOnly bool, stream bool) (*UninstallResult, error) {
	preview, err := PreviewUninstallWithHome(target, homeDir, appDirs)
	if err != nil {
		return nil, err
	}

	app := preview.App
	appName := app.Name
	if appName == "" {
		appName = target
	}

	// Guard against system apps
	if !remnantsOnly && IsSystemApp(app) {
		errRes := &UninstallResult{
			Type:       "uninstall_done",
			AppName:    appName,
			FreedBytes: 0,
			Success:    false,
			Errors:     []string{"cannot uninstall protected system application"},
		}
		if stream {
			data, _ := json.Marshal(errRes)
			fmt.Println(string(data))
		}
		return errRes, fmt.Errorf("cannot uninstall system application: %s", app.Path)
	}

	var targets []string
	if !remnantsOnly && app.Path != "" {
		targets = append(targets, app.Path)
	}
	for _, r := range preview.Remnants {
		targets = append(targets, r.Path)
	}

	total := len(targets)
	var totalFreed int64
	var errs []string

	libDir := ""
	if homeDir != "" {
		libDir = filepath.Clean(filepath.Join(homeDir, "Library"))
	}

	for i, p := range targets {
		cleanP := filepath.Clean(p)
		if cleanP == "" || cleanP == "/" || (homeDir != "" && cleanP == homeDir) || (libDir != "" && cleanP == libDir) {
			continue // Strict safety guard
		}

		size, _ := measurePath(cleanP)
		if err := os.RemoveAll(cleanP); err != nil {
			errs = append(errs, fmt.Sprintf("%s: %v", cleanP, err))
		} else {
			totalFreed += size
		}

		if stream {
			prog := UninstallProgress{
				Type:    "uninstall_progress",
				AppName: appName,
				Done:    i + 1,
				Total:   total,
			}
			data, _ := json.Marshal(prog)
			fmt.Println(string(data))
		}
	}

	result := &UninstallResult{
		Type:       "uninstall_done",
		AppName:    appName,
		FreedBytes: totalFreed,
		Success:    len(errs) == 0,
		Errors:     errs,
	}

	if stream {
		data, _ := json.Marshal(result)
		fmt.Println(string(data))
	}

	return result, nil
}

func measurePath(path string) (int64, int) {
	fi, err := os.Stat(path)
	if err != nil {
		return 0, 0
	}
	if !fi.IsDir() {
		return fi.Size(), 1
	}

	var totalSize int64
	var totalItems int

	_ = filepath.WalkDir(path, func(p string, d fs.DirEntry, err error) error {
		if err != nil {
			return nil
		}
		totalItems++
		if !d.IsDir() {
			info, err := d.Info()
			if err == nil {
				totalSize += info.Size()
			}
		}
		return nil
	})

	return totalSize, totalItems
}

// Ensure xml package is referenced if needed for XML doc handling
var _ = xml.Name{}
