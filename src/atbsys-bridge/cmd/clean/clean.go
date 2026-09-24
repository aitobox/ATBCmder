package clean

import (
	"encoding/json"
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
	"runtime"
	"strings"
)

// CleanCategory represents a category of cleanable files.
type CleanCategory struct {
	ID          string   `json:"id"`
	Name        string   `json:"name"`
	Risk        string   `json:"risk"` // "safe", "warning", "high"
	Items       int      `json:"items"`
	SizeBytes   int64    `json:"size_bytes"`
	Paths       []string `json:"paths"`
	Description string   `json:"description"`
	Selected    bool     `json:"selected"`
}

// CleanScanResult represents the result of a dry-run scan.
type CleanScanResult struct {
	Type       string          `json:"type"`
	Categories []CleanCategory `json:"categories"`
	TotalBytes int64           `json:"total_bytes"`
}

// CleanProgress represents streaming progress during execution.
type CleanProgress struct {
	Type        string `json:"type"`
	CurrentItem string `json:"current_item"`
	Done        int    `json:"done"`
	Total       int    `json:"total"`
	FreedBytes  int64  `json:"freed_bytes"`
}

// CleanResult represents final completion output.
type CleanResult struct {
	Type       string   `json:"type"`
	FreedBytes int64    `json:"freed_bytes"`
	Errors     []string `json:"errors"`
}

// ScanCleanable performs a safe dry-run scan using default user directories.
func ScanCleanable() (*CleanScanResult, error) {
	home, err := os.UserHomeDir()
	if err != nil {
		return nil, fmt.Errorf("failed to get user home dir: %w", err)
	}
	return ScanCleanableWithHome(home)
}

// ScanCleanableWithHome allows specifying a home directory for testing.
func ScanCleanableWithHome(homeDir string) (*CleanScanResult, error) {
	categories := []CleanCategory{
		scanUserCaches(homeDir),
		scanTrash(homeDir),
		scanLogs(homeDir),
		scanBrowserCaches(homeDir),
		scanHomebrew(homeDir),
		scanCocoaPods(homeDir),
		scanDocker(homeDir),
		scanDevArtifacts(homeDir),
	}

	var totalBytes int64
	for _, c := range categories {
		totalBytes += c.SizeBytes
	}

	return &CleanScanResult{
		Type:       "clean_scan",
		Categories: categories,
		TotalBytes: totalBytes,
	}, nil
}

func scanUserCaches(homeDir string) CleanCategory {
	cat := CleanCategory{
		ID:          "user_caches",
		Name:        "User Caches",
		Risk:        "safe",
		Paths:       []string{},
		Description: "Application and user temporary cache files",
		Selected:    true,
	}

	cacheDir := filepath.Join(homeDir, "Library", "Caches")
	if runtime.GOOS != "darwin" {
		cacheDir = filepath.Join(homeDir, ".cache")
	}

	entries, err := os.ReadDir(cacheDir)
	if err != nil {
		return cat
	}

	skipDirs := map[string]bool{
		"google":                true,
		"firefox":               true,
		"com.apple.safari":      true,
		"bravesoftware":         true,
		"com.microsoft.edgemac": true,
		"pip":                   true,
		"go-build":              true,
		"node-gyp":              true,
		"pnpm":                  true,
		"yarn":                  true,
		"homebrew":              true,
		"cocoapods":             true,
		"com.docker.docker":     true,
	}

	for _, entry := range entries {
		name := entry.Name()
		lowerName := strings.ToLower(name)
		if skipDirs[lowerName] || strings.HasPrefix(lowerName, "google") {
			continue // Handled in browser caches or dev artifacts
		}
		path := filepath.Join(cacheDir, name)
		size, items := measurePath(path)
		if items > 0 && size > 0 {
			cat.Items += items
			cat.SizeBytes += size
			cat.Paths = append(cat.Paths, path)
		}
	}

	return cat
}

func scanTrash(homeDir string) CleanCategory {
	cat := CleanCategory{
		ID:          "trash",
		Name:        "Trash",
		Risk:        "safe",
		Paths:       []string{},
		Description: "Files and folders moved to user Trash bin",
		Selected:    true,
	}

	trashDir := filepath.Join(homeDir, ".Trash")
	if runtime.GOOS != "darwin" {
		trashDir = filepath.Join(homeDir, ".local", "share", "Trash", "files")
	}

	entries, err := os.ReadDir(trashDir)
	if err != nil {
		return cat
	}

	for _, entry := range entries {
		path := filepath.Join(trashDir, entry.Name())
		size, items := measurePath(path)
		if items > 0 {
			cat.Items += items
			cat.SizeBytes += size
			cat.Paths = append(cat.Paths, path)
		}
	}

	return cat
}

func scanLogs(homeDir string) CleanCategory {
	cat := CleanCategory{
		ID:          "system_logs",
		Name:        "System & App Logs",
		Risk:        "safe",
		Paths:       []string{},
		Description: "Old system diagnostics and application log files",
		Selected:    true,
	}

	logDirs := []string{
		filepath.Join(homeDir, "Library", "Logs"),
	}
	if runtime.GOOS != "darwin" {
		logDirs = []string{
			filepath.Join(homeDir, ".local", "state"),
		}
	}

	for _, logDir := range logDirs {
		entries, err := os.ReadDir(logDir)
		if err != nil {
			continue
		}
		for _, entry := range entries {
			path := filepath.Join(logDir, entry.Name())
			size, items := measurePath(path)
			if items > 0 && size > 0 {
				cat.Items += items
				cat.SizeBytes += size
				cat.Paths = append(cat.Paths, path)
			}
		}
	}

	return cat
}

func scanBrowserCaches(homeDir string) CleanCategory {
	cat := CleanCategory{
		ID:          "browser_caches",
		Name:        "Browser Caches",
		Risk:        "safe",
		Paths:       []string{},
		Description: "Web browser page cache, media, and temporary download files",
		Selected:    true,
	}

	var candidates []string
	if runtime.GOOS == "darwin" {
		candidates = []string{
			filepath.Join(homeDir, "Library", "Caches", "Google", "Chrome"),
			filepath.Join(homeDir, "Library", "Caches", "com.apple.Safari"),
			filepath.Join(homeDir, "Library", "Caches", "Firefox"),
			filepath.Join(homeDir, "Library", "Caches", "BraveSoftware"),
			filepath.Join(homeDir, "Library", "Caches", "com.microsoft.edgemac"),
		}
	} else {
		candidates = []string{
			filepath.Join(homeDir, ".cache", "google-chrome"),
			filepath.Join(homeDir, ".cache", "mozilla", "firefox"),
		}
	}

	for _, p := range candidates {
		if fi, err := os.Stat(p); err == nil && fi.IsDir() {
			size, items := measurePath(p)
			if items > 0 && size > 0 {
				cat.Items += items
				cat.SizeBytes += size
				cat.Paths = append(cat.Paths, p)
			}
		}
	}

	return cat
}

func scanDevArtifacts(homeDir string) CleanCategory {
	cat := CleanCategory{
		ID:          "dev_artifacts",
		Name:        "Development Artifacts",
		Risk:        "warning", // Warning badge: unchecked by default
		Paths:       []string{},
		Description: "Package manager download caches and build artifacts (may need re-downloading)",
		Selected:    false,
	}

	candidates := []string{
		filepath.Join(homeDir, ".cargo", "registry", "cache"),
		filepath.Join(homeDir, ".npm", "_cacache"),
		filepath.Join(homeDir, ".gradle", "caches"),
		filepath.Join(homeDir, ".m2", "repository"),
		filepath.Join(homeDir, ".cache", "pip"),
		filepath.Join(homeDir, "Library", "Caches", "pip"),
		filepath.Join(homeDir, "go", "pkg", "mod", "cache"),
	}

	for _, p := range candidates {
		if fi, err := os.Stat(p); err == nil && fi.IsDir() {
			size, items := measurePath(p)
			if items > 0 && size > 0 {
				cat.Items += items
				cat.SizeBytes += size
				cat.Paths = append(cat.Paths, p)
			}
		}
	}

	return cat
}

func scanHomebrew(homeDir string) CleanCategory {
	cat := CleanCategory{
		ID:          "homebrew_cache",
		Name:        "Homebrew Caches",
		Risk:        "safe",
		Paths:       []string{},
		Description: "Downloaded bottle archives and git repositories in Homebrew cache",
		Selected:    true,
	}

	candidates := []string{
		filepath.Join(homeDir, "Library", "Caches", "Homebrew"),
		filepath.Join(homeDir, ".cache", "Homebrew"),
	}

	for _, p := range candidates {
		if fi, err := os.Stat(p); err == nil && fi.IsDir() {
			size, items := measurePath(p)
			if items > 0 && size > 0 {
				cat.Items += items
				cat.SizeBytes += size
				cat.Paths = append(cat.Paths, p)
			}
		}
	}
	return cat
}

func scanCocoaPods(homeDir string) CleanCategory {
	cat := CleanCategory{
		ID:          "cocoapods_cache",
		Name:        "CocoaPods Caches",
		Risk:        "safe",
		Paths:       []string{},
		Description: "Downloaded iOS/macOS pod dependencies in CocoaPods cache",
		Selected:    true,
	}

	candidates := []string{
		filepath.Join(homeDir, "Library", "Caches", "CocoaPods"),
	}

	for _, p := range candidates {
		if fi, err := os.Stat(p); err == nil && fi.IsDir() {
			size, items := measurePath(p)
			if items > 0 && size > 0 {
				cat.Items += items
				cat.SizeBytes += size
				cat.Paths = append(cat.Paths, p)
			}
		}
	}
	return cat
}

func scanDocker(homeDir string) CleanCategory {
	cat := CleanCategory{
		ID:          "docker_cache",
		Name:        "Docker Data & Caches",
		Risk:        "warning",
		Paths:       []string{},
		Description: "Docker build caches, temporary logs, and container caches",
		Selected:    false,
	}

	candidates := []string{
		filepath.Join(homeDir, "Library", "Caches", "com.docker.docker"),
		filepath.Join(homeDir, "Library", "Containers", "com.docker.docker", "Data", "log"),
		filepath.Join(homeDir, ".docker", "buildx", "activity"),
	}

	for _, p := range candidates {
		if fi, err := os.Stat(p); err == nil && fi.IsDir() {
			size, items := measurePath(p)
			if items > 0 && size > 0 {
				cat.Items += items
				cat.SizeBytes += size
				cat.Paths = append(cat.Paths, p)
			}
		}
	}
	return cat
}

func measurePath(path string) (int64, int) {
	fi, err := os.Lstat(path)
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

// ExecuteClean removes the specified paths, streaming progress and returning completion summary.
func ExecuteClean(paths []string, stream bool) (*CleanResult, error) {
	homeDir, _ := os.UserHomeDir()
	return ExecuteCleanWithHome(paths, homeDir, stream)
}

// ExecuteCleanWithHome removes the specified paths using the given home directory for safety checks.
func ExecuteCleanWithHome(paths []string, homeDir string, stream bool) (*CleanResult, error) {
	var totalFreed int64
	var errs []string
	total := len(paths)

	cleanHome := ""
	trashDir := ""
	if homeDir != "" {
		cleanHome = filepath.Clean(homeDir)
		trashDir = filepath.Clean(filepath.Join(homeDir, ".Trash"))
	}

	for i, p := range paths {
		cleanP := filepath.Clean(p)
		if cleanP == "" || cleanP == "/" || cleanP == "." || (cleanHome != "" && cleanP == cleanHome) {
			continue // Guard against hazardous root or home paths
		}

		size, _ := measurePath(cleanP)

		var removeErr error
		if trashDir != "" && cleanP == trashDir {
			// Don't remove the .Trash folder itself; remove its contents
			entries, err := os.ReadDir(cleanP)
			if err == nil {
				for _, e := range entries {
					if err := os.RemoveAll(filepath.Join(cleanP, e.Name())); err != nil {
						removeErr = err
					}
				}
			}
		} else {
			removeErr = os.RemoveAll(cleanP)
		}

		if removeErr != nil {
			errs = append(errs, fmt.Sprintf("%s: %v", cleanP, removeErr))
		} else {
			totalFreed += size
		}

		if stream {
			prog := CleanProgress{
				Type:        "clean_progress",
				CurrentItem: cleanP,
				Done:        i + 1,
				Total:       total,
				FreedBytes:  totalFreed,
			}
			data, _ := json.Marshal(prog)
			fmt.Println(string(data))
		}
	}

	result := &CleanResult{
		Type:       "clean_done",
		FreedBytes: totalFreed,
		Errors:     errs,
	}

	if stream {
		data, _ := json.Marshal(result)
		fmt.Println(string(data))
	}

	return result, nil
}
