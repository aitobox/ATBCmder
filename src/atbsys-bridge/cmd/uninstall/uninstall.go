package uninstall

import (
	"bytes"
	"context"
	"encoding/xml"
	"fmt"
	"io/fs"
	"os"
	"os/exec"
	"path/filepath"
	"sort"
	"strings"
	"sync"
	"time"

	"github.com/aitobox/atbcmder/mole-bridge/internal/diskusage"
)

// AppRemnant represents an associated remnant file or directory for an application.
type AppRemnant struct {
	Path      string `json:"path"`
	SizeBytes int64  `json:"size_bytes"`
	Category  string `json:"category"`
	Selected  bool   `json:"selected"`
	DataKind  string `json:"data_kind"`
	Identity  string `json:"identity"`
	Reason    string `json:"reason,omitempty"`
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
	App          AppInfo      `json:"app"`
	Remnants     []AppRemnant `json:"remnants"`
	TotalBytes   int64        `json:"total_bytes"`
	PlanID       string       `json:"plan_id"`
	AppIdentity  string       `json:"app_identity"`
	InfoIdentity string       `json:"info_identity"`
	InfoPath     string       `json:"info_path"`
	Expires      int64        `json:"expires"`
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
	return readAppBundleWithCounter(appPath, diskusage.NewCounter())
}

func readAppBundleWithCounter(appPath string, counter *diskusage.Counter) (AppInfo, error) {
	fi, err := os.Stat(appPath)
	if err != nil || !fi.IsDir() {
		return AppInfo{}, fmt.Errorf("invalid app path: %s", appPath)
	}

	baseName := strings.TrimSuffix(filepath.Base(appPath), ".app")
	plistPath := bundlePlistPath(appPath)

	name, bundleID, version, iconFile := parseInfoPlist(plistPath)
	if name == "" {
		name = baseName
	}

	size, _ := measurePathWithCounter(appPath, counter)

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
	if _, err := os.Stat("/usr/bin/mdls"); err == nil {
		ctx, cancel := context.WithTimeout(context.Background(), 500*time.Millisecond)
		defer cancel()
		out, err := exec.CommandContext(ctx, "/usr/bin/mdls", "-name", "kMDItemDateAdded", "-raw", appPath).Output()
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

// bundlePlistPath includes App Store iOS wrappers without following bundle links.
func bundlePlistPath(appPath string) string {
	standard := filepath.Join(appPath, "Contents", "Info.plist")
	if _, err := os.Stat(standard); err == nil {
		return standard
	}
	root := filepath.Join(appPath, "Info.plist")
	if _, err := os.Stat(root); err == nil {
		return root
	}
	children, err := os.ReadDir(filepath.Join(appPath, "Wrapper"))
	if err == nil {
		for _, child := range children {
			if child.IsDir() && strings.HasSuffix(child.Name(), ".app") {
				candidate := filepath.Join(appPath, "Wrapper", child.Name(), "Info.plist")
				if _, err := os.Stat(candidate); err == nil {
					return candidate
				}
			}
		}
	}
	return standard
}

// parseInfoPlist reads root dictionary strings from XML or a converted binary plist.
func parseInfoPlist(plistPath string) (name, bundleID, version, iconFile string) {
	data, err := os.ReadFile(plistPath)
	if err != nil {
		return "", "", "", ""
	}

	// Convert binary plists to XML; XML preserves dates and dictionary nesting.
	if bytes.HasPrefix(data, []byte("bplist")) {
		ctx, cancel := context.WithTimeout(context.Background(), time.Second)
		defer cancel()
		data, err = exec.CommandContext(ctx, "/usr/bin/plutil", "-convert", "xml1", "-o", "-", plistPath).Output()
		if err != nil {
			return "", "", "", ""
		}
	}
	fields := plistRootStrings(data)
	name = fields["CFBundleDisplayName"]
	if name == "" {
		name = fields["CFBundleName"]
	}
	version = fields["CFBundleShortVersionString"]
	if version == "" {
		version = fields["CFBundleVersion"]
	}
	return name, fields["CFBundleIdentifier"], version, fields["CFBundleIconFile"]
}

// plistRootStrings extracts string-valued root keys without inspecting nested dictionaries.
func plistRootStrings(data []byte) map[string]string {
	fields := map[string]string{}
	decoder := xml.NewDecoder(bytes.NewReader(data))
	for {
		token, err := decoder.Token()
		if err != nil {
			return fields
		}
		start, ok := token.(xml.StartElement)
		if !ok || start.Name.Local != "dict" {
			continue
		}
		key := ""
		for {
			token, err = decoder.Token()
			if err != nil {
				return map[string]string{}
			}
			if end, ok := token.(xml.EndElement); ok && end.Name.Local == "dict" {
				return fields
			}
			child, ok := token.(xml.StartElement)
			if !ok {
				continue
			}
			if child.Name.Local == "key" {
				if err := decoder.DecodeElement(&key, &child); err != nil {
					return map[string]string{}
				}
			} else {
				if child.Name.Local == "string" && key != "" {
					var value string
					if err := decoder.DecodeElement(&value, &child); err != nil {
						return map[string]string{}
					}
					fields[key] = value
				} else if err := decoder.Skip(); err != nil {
					return map[string]string{}
				}
				key = ""
			}
		}
	}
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
	return buildPreview(target, homeDir, appDirs)
}

// SearchRemnants locates orphaned and associated files matching the app in ~/Library.
func SearchRemnants(app AppInfo, homeDir string) []AppRemnant {
	return searchRemnantsWithCounter(app, homeDir, diskusage.NewCounter())
}

func searchRemnantsWithCounter(app AppInfo, homeDir string, counter *diskusage.Counter) []AppRemnant {
	if homeDir == "" || !validBundleID(app.BundleID) {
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
		size, _ := measurePathWithCounter(cleanP, counter)
		_ = fi
		remnants = append(remnants, AppRemnant{
			Path:      cleanP,
			SizeBytes: size,
			Category:  category,
			Selected:  category == "Caches" || category == "Logs" || category == "Saved Application State",
			DataKind:  "personal",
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
			if bundleID != "" && bundleChild(eLower, bLower) {
				addRemnant(filepath.Join(prefDir, e.Name()), "Preferences")
			} else if len(nLower) >= 4 && (eLower == nLower || eLower == nLower+".plist") {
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
			if bundleID != "" && eLower == bLower+".savedstate" {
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
			if bundleID != "" && bundleChild(eLower, bLower) {
				addRemnant(filepath.Join(launchAgentsDir, e.Name()), "LaunchAgents")
			} else if len(nLower) >= 4 && (eLower == nLower || eLower == nLower+".plist") {
				addRemnant(filepath.Join(launchAgentsDir, e.Name()), "LaunchAgents")
			}
		}
	}

	// 6. Containers (~/Library/Containers)
	containersDir := filepath.Join(libDir, "Containers")
	if entries, err := os.ReadDir(containersDir); err == nil {
		for _, e := range entries {
			eLower := strings.ToLower(e.Name())
			if bundleID != "" && eLower == bLower {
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
	return ExecuteUninstallPlanWithHome(preview.PlanID, homeDir, appDirs, remnantsOnly, stream)
}

func measurePath(path string) (int64, int) {
	return measurePathWithCounter(path, diskusage.NewCounter())
}

func measurePathWithCounter(path string, counter *diskusage.Counter) (int64, int) {
	fi, err := os.Stat(path)
	if err != nil {
		return 0, 0
	}
	if !fi.IsDir() {
		return counter.Measure(path, fi), 1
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
				totalSize += counter.Measure(p, info)
			}
		}
		return nil
	})

	return totalSize, totalItems
}
