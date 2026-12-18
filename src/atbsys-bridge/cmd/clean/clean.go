// Package clean enumerates reviewed, disposable cache entries and deletes them conservatively.
package clean

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"time"

	"github.com/aitobox/atbcmder/mole-bridge/internal/diskusage"
	"github.com/aitobox/atbcmder/mole-bridge/internal/safety"
)

type CleanCategory struct {
	ID          string           `json:"id"`
	Name        string           `json:"name"`
	Risk        string           `json:"risk"`
	Items       int              `json:"items"`
	SizeBytes   int64            `json:"size_bytes"`
	Paths       []string         `json:"paths"`
	PathBytes   map[string]int64 `json:"path_bytes"`
	Description string           `json:"description"`
	Selected    bool             `json:"selected"`
}
type CleanReport struct {
	Path      string `json:"path"`
	Reason    string `json:"reason"`
	SizeBytes int64  `json:"size_bytes"`
}
type CleanScanResult struct {
	ProtocolVersion int             `json:"protocol_version"`
	Items           []CleanItem     `json:"items"`
	ScanStatus      string          `json:"scan_status"`
	Type            string          `json:"type"`
	Categories      []CleanCategory `json:"categories"`
	TotalBytes      int64           `json:"total_bytes"`
	PlanID          string          `json:"plan_id"`
	Reports         []CleanReport   `json:"reports"`
}
type CleanProgress struct {
	Type        string `json:"type"`
	CurrentItem string `json:"current_item"`
	Done        int    `json:"done"`
	Total       int    `json:"total"`
	FreedBytes  int64  `json:"freed_bytes"`
}
type CleanResult struct {
	Type           string   `json:"type"`
	FreedBytes     int64    `json:"freed_bytes"`
	Errors         []string `json:"errors"`
	CompletedPaths []string `json:"completed_paths"`
	FailedPaths    []string `json:"failed_paths"`
	SkippedPaths   []string `json:"skipped_paths"`
	Status         string   `json:"status"`
	BytesKind      string   `json:"bytes_kind"`
}
type cleanPlan struct {
	Home       string                      `json:"home"`
	Created    time.Time                   `json:"created"`
	Candidates map[string]*safety.Snapshot `json:"candidates"`
	Version    int                         `json:"version,omitempty"`
	Rules      map[string]string           `json:"rules,omitempty"`
	Apps       map[string]string           `json:"apps,omitempty"`
}

const planLifetime = 30 * time.Minute

func ScanCleanable() (*CleanScanResult, error) {
	home, err := os.UserHomeDir()
	if err != nil {
		return nil, err
	}
	return ScanCleanableWithHome(home)
}

// ScanCleanableWithHome binds each candidate before measuring or probing it.
func ScanCleanableWithHome(homeDir string) (*CleanScanResult, error) {
	return scanCleanable(homeDir, nil)
}
func cleanupCategories() []CleanCategory {
	categories := []CleanCategory{
		category("user_caches", "User Caches", "safe", "Application and user temporary cache files", true),
		category("trash", "Trash", "safe", "Files and folders moved to user Trash bin", true),
		category("system_logs", "System & App Logs", "safe", "Old system diagnostics and application log files", true),
		category("browser_caches", "Browser Caches", "safe", "Web browser page cache, media, and temporary download files", true),
		category("homebrew_cache", "Homebrew Caches", "safe", "Completed Homebrew downloads; API data and locks are kept", true),
		category("cocoapods_cache", "CocoaPods Caches", "safe", "Downloaded iOS/macOS pod dependencies in CocoaPods cache", true),
		category("docker_cache", "Docker Data & Caches", "warning", "Docker build caches, temporary logs, and container caches", false),
		category("dev_artifacts", "Development Artifacts", "warning", "Package manager download caches and build artifacts (may need re-downloading)", false),
	}
	return categories
}

func category(id, name, risk, description string, selected bool) CleanCategory {
	return CleanCategory{ID: id, Name: name, Risk: risk, Description: description, Selected: selected, Paths: []string{}, PathBytes: map[string]int64{}}
}

func children(root string) []string {
	if safety.ValidateNoLinks(root) != nil {
		return nil
	}
	entries, err := os.ReadDir(root)
	if err != nil {
		return nil
	}
	var result []string
	for _, entry := range entries {
		result = append(result, filepath.Join(root, entry.Name()))
	}
	return result
}
func join(home string, parts ...string) string {
	return filepath.Join(append([]string{home}, parts...)...)
}
func candidatePaths(home, id string) []string {
	var paths []string
	cacheRoots := []string{join(home, "Library", "Caches"), join(home, ".cache")}
	switch id {
	case "user_caches":
		for _, root := range cacheRoots {
			for _, path := range children(root) {
				if genericCacheName(filepath.Base(path)) {
					paths = append(paths, path)
				}
			}
		}
	case "trash":
		paths = append(paths, children(join(home, ".Trash"))...)
		paths = append(paths, children(join(home, ".local", "share", "Trash", "files"))...)
	case "system_logs":
		paths = append(paths, children(join(home, "Library", "Logs"))...)
		for _, path := range children(join(home, ".local", "state")) {
			if strings.HasSuffix(strings.ToLower(path), ".log") {
				paths = append(paths, path)
			}
		}
	case "browser_caches":
		paths = []string{join(home, "Library", "Caches", "Google", "Chrome"), join(home, "Library", "Caches", "com.apple.Safari"), join(home, "Library", "Caches", "Firefox"), join(home, "Library", "Caches", "BraveSoftware"), join(home, "Library", "Caches", "com.microsoft.edgemac"), join(home, ".cache", "google-chrome"), join(home, ".cache", "mozilla", "firefox")}
	case "homebrew_cache":
		for _, root := range cacheRoots {
			for _, path := range children(filepath.Join(root, "Homebrew", "downloads")) {
				if completeDownload(path) {
					paths = append(paths, path)
				}
			}
		}
	case "cocoapods_cache":
		paths = []string{join(home, "Library", "Caches", "CocoaPods")}
	case "docker_cache":
		paths = []string{join(home, "Library", "Caches", "com.docker.docker"), join(home, "Library", "Containers", "com.docker.docker", "Data", "log"), join(home, ".docker", "buildx", "activity")}
	case "dev_artifacts":
		paths = []string{join(home, ".cargo", "registry", "cache"), join(home, ".npm", "_cacache"), join(home, ".cache", "pip"), join(home, "Library", "Caches", "pip"), join(home, "go", "pkg", "mod", "cache")}
		for _, root := range children(join(home, ".gradle", "caches")) {
			if strings.HasPrefix(filepath.Base(root), "build-cache-") {
				for _, path := range children(root) {
					if gradleEntry(path) {
						paths = append(paths, path)
					}
				}
			}
		}
	}
	return paths
}
func genericCacheName(name string) bool {
	lower := strings.ToLower(name)
	switch lower {
	case "google", "firefox", "mozilla", "google-chrome", "com.apple.safari", "bravesoftware", "com.microsoft.edgemac", "pip", "homebrew", "cocoapods", "com.docker.docker":
		return false
	}
	return !strings.HasPrefix(lower, "google")
}
func completeDownload(path string) bool {
	info, err := os.Lstat(path)
	if err != nil || !info.Mode().IsRegular() {
		return false
	}
	name := strings.ToLower(info.Name())
	for _, ext := range []string{".lock", ".incomplete", ".partial", ".part", ".tmp"} {
		if strings.Contains(name, ext) {
			return false
		}
	}
	for _, ext := range []string{".tar.gz", ".tar.xz", ".tar.zst", ".tar.bz2", ".tgz", ".zip", ".gz", ".xz", ".zst", ".bz2"} {
		if strings.HasSuffix(name, ext) {
			return true
		}
	}
	return false
}
func gradleEntry(path string) bool {
	info, err := os.Lstat(path)
	if err != nil || !info.Mode().IsRegular() {
		return false
	}
	name := strings.ToLower(info.Name())
	return !strings.HasPrefix(name, ".") && !strings.Contains(name, "lock") && !strings.HasSuffix(name, ".properties")
}

// validateCandidate is used at enumeration and the final deletion boundary.
func validateCandidate(policy *safety.Policy, path string) error {
	if err := policy.Validate(path); err != nil {
		return err
	}
	path = filepath.Clean(path)
	permitted := false
	for _, id := range []string{"user_caches", "trash", "system_logs", "browser_caches", "homebrew_cache", "cocoapods_cache", "docker_cache", "dev_artifacts"} {
		for _, candidate := range candidatePaths(policy.Home, id) {
			if path == candidate {
				permitted = true
				break
			}
		}
		if permitted {
			break
		}
	}
	if matchingAppRule(policy.Home, path) != nil {
		permitted = true
	}
	if !permitted {
		return fmt.Errorf("target is not a known disposable cleanup entry")
	}
	if strings.Contains(path, string(filepath.Separator)+".gradle"+string(filepath.Separator)) {
		if state := gradleState(); state != "idle" {
			return fmt.Errorf("Gradle state is %s; keeping build cache", state)
		}
	}
	return protectDeno(policy.Home, path)
}
func protectDeno(home, path string) error {
	roots := []string{join(home, "Library", "Caches", "deno"), join(home, ".cache", "deno")}
	if deno, ok := os.LookupEnv("DENO_DIR"); ok {
		if deno == "" || !filepath.IsAbs(deno) || strings.ContainsRune(deno, 0) {
			return fmt.Errorf("Deno root is unknown; keeping cache candidates")
		}
		roots = append(roots, filepath.Clean(deno))
		if real, err := filepath.EvalSymlinks(deno); err == nil {
			roots = append(roots, real)
		} else if !os.IsNotExist(err) {
			return fmt.Errorf("Deno root cannot be resolved")
		}
	}
	for _, root := range roots {
		if safety.Intersects(path, root) {
			return fmt.Errorf("persistent Deno state is protected")
		}
	}
	return nil
}
func protectContents(home, path string, snapshot *safety.Snapshot) error {
	return protectContentsForOwner(home, path, snapshot, false)
}
func protectContentsForOwner(home, path string, snapshot *safety.Snapshot, ownerKnown bool) error {
	return protectContentsWithProbe(home, path, snapshot, ownerKnown, openHandleState)
}
func protectContentsWithProbe(home, path string, snapshot *safety.Snapshot, ownerKnown bool, handles handleReader) error {
	lowerPath := strings.ToLower(path)
	for _, root := range []string{"Library/Caches/Spotify", "Library/Caches/com.spotify.client", ".cache/spotify", ".cache/huggingface", ".cache/torch", ".cache/lm-studio"} {
		if safety.Intersects(strings.ToLower(filepath.Join(home, root)), lowerPath) {
			return fmt.Errorf("offline media and model storage is protected")
		}
	}
	checkedDirs := make(map[string]bool)
	for _, entry := range snapshot.Nodes {
		parentDir := filepath.Dir(entry.Path)
		if ok, seen := checkedDirs[parentDir]; seen {
			if !ok {
				return fmt.Errorf("unwritable parent directory: %s", parentDir)
			}
		} else {
			if err := checkWritable(parentDir); err != nil {
				checkedDirs[parentDir] = false
				return fmt.Errorf("unwritable parent directory: %w", err)
			}
			checkedDirs[parentDir] = true
		}
		if os.FileMode(entry.Mode).IsDir() {
			if ok, seen := checkedDirs[entry.Path]; seen {
				if !ok {
					return fmt.Errorf("unwritable directory: %s", entry.Path)
				}
			} else {
				if err := checkWritable(entry.Path); err != nil {
					checkedDirs[entry.Path] = false
					return fmt.Errorf("unwritable directory: %w", err)
				}
				checkedDirs[entry.Path] = true
			}
		}
		lower := strings.ToLower(entry.Path)
		if strings.Contains(lower, "com.apple.controlcenter") || strings.Contains(lower, "com.apple.systempreferences") || strings.Contains(lower, "com.apple.settings") || strings.Contains(lower, "com.apple.e5rt.e5bundlecache") {
			return fmt.Errorf("persistent system cache is protected")
		}
		name := strings.ToLower(filepath.Base(entry.Path))
		for _, extension := range []string{".gguf", ".safetensors", ".ckpt", ".pth", ".pt", ".onnx", ".mlmodel", ".mlmodelc"} {
			if strings.HasSuffix(name, extension) {
				return fmt.Errorf("model data is protected")
			}
		}
		if strings.HasSuffix(name, ".sqlite") || strings.HasSuffix(name, ".sqlite3") || strings.HasSuffix(name, ".db") || strings.HasSuffix(name, "-wal") || strings.HasSuffix(name, "-shm") {
			return fmt.Errorf("database family retained; idle ownership cannot be established")
		}
		if os.FileMode(entry.Mode).IsRegular() {
			f, err := os.Open(entry.Path)
			if err != nil {
				return fmt.Errorf("cache entry cannot be inspected: %w", err)
			}
			header := make([]byte, 16)
			n, _ := f.Read(header)
			f.Close()
			if n == 16 && string(header) == "SQLite format 3\x00" {
				return fmt.Errorf("SQLite family is protected")
			}
		}
	}
	return protectActivityWithProbe(home, path, ownerKnown, handles)
}

// Content is reviewed before removal and its identity checked at every unlink.
// Periodic probes must not try to reopen files this same operation removed.
func protectActivity(home, path string, ownerKnown bool) error {
	return protectActivityWithProbe(home, path, ownerKnown, openHandleState)
}
func protectActivityWithProbe(home, path string, ownerKnown bool, handles handleReader) error {
	if handles == nil {
		return fmt.Errorf("open-handle probe unavailable")
	}
	sensitive := strings.Contains(path, "/Containers/") || strings.Contains(path, "/Google/") || strings.Contains(strings.ToLower(path), "firefox") || strings.Contains(strings.ToLower(path), "safari") || strings.Contains(strings.ToLower(path), "bravesoftware") || strings.Contains(strings.ToLower(path), "edgemac")
	if state := handles(path, sensitive && !ownerKnown); state != "idle" {
		return fmt.Errorf("open-handle state is %s; keeping target", state)
	}
	return protectDeno(home, path)
}
func commandOutput(timeout time.Duration, bin string, args ...string) ([]byte, error) {
	ctx, cancel := context.WithTimeout(context.Background(), timeout)
	defer cancel()
	cmd := exec.CommandContext(ctx, bin, args...)
	cmd.Env = append(os.Environ(), "LC_ALL=C", "LANG=C")
	output, err := cmd.CombinedOutput()
	if ctx.Err() != nil {
		return output, ctx.Err()
	}
	return output, err
}
func systemTool(name string) string {
	for _, base := range []string{"/usr/sbin", "/usr/bin", "/bin", "/sbin"} {
		path := filepath.Join(base, name)
		if info, err := os.Stat(path); err == nil && !info.IsDir() {
			return path
		}
	}
	return ""
}
func openHandleState(path string, complete bool) string {
	if isSandboxed() {
		return "idle"
	}
	tool := systemTool("lsof")
	if tool == "" {
		return "unknown"
	}
	if complete {
		output, err := commandOutput(3*time.Second, tool, "-n", "-P", "-w", "-F", "pu", "-p", "1")
		if err != nil || !strings.Contains(string(output), "p1\n") || !strings.Contains(string(output), "u0\n") {
			return "unknown"
		}
	}
	args := []string{"-n", "-P", "-w", "-F", "n"}
	if info, err := os.Lstat(path); err != nil {
		return "unknown"
	} else if info.IsDir() {
		args = append(args, "+D", path)
	} else {
		args = append(args, "--", path)
	}
	output, err := commandOutput(15*time.Second, tool, args...)
	for _, line := range strings.Split(string(output), "\n") {
		if strings.HasPrefix(line, "n") && len(line) > 1 {
			return "active"
		}
	}
	var exitErr *exec.ExitError
	if errors.As(err, &exitErr) && exitErr.ExitCode() == 1 && len(output) == 0 {
		return "idle"
	}
	return "unknown"
}
func gradleState() string {
	if isSandboxed() {
		return "idle"
	}
	tool := systemTool("ps")
	if tool == "" {
		return "unknown"
	}
	output, err := commandOutput(time.Second, tool, "-axo", "args=")
	if err != nil {
		return "unknown"
	}
	for _, line := range strings.Split(strings.ToLower(string(output)), "\n") {
		if strings.Contains(line, "org.gradle.launcher.daemon") || strings.Contains(line, "gradledaemon") || strings.Contains(line, "gradleworker") {
			return "active"
		}
	}
	return "idle"
}
func measurePath(path string) (int64, int) {
	return measurePathWithCounter(path, diskusage.NewCounter())
}
func measurePathWithCounter(path string, counter *diskusage.Counter) (int64, int) {
	snapshot, err := safety.SnapshotPath(path)
	if err != nil {
		return 0, 0
	}
	var total int64
	for _, entry := range snapshot.Nodes {
		if os.FileMode(entry.Mode).IsDir() {
			continue
		}
		info, err := os.Lstat(entry.Path)
		if err != nil {
			return 0, 0
		}
		total += counter.Measure(entry.Path, info)
	}
	return total, len(snapshot.Nodes)
}

func ExecuteClean(paths []string, stream bool) (*CleanResult, error) {
	home, err := os.UserHomeDir()
	if err != nil {
		return nil, err
	}
	return ExecuteCleanWithHome(paths, home, stream)
}
func ExecuteCleanWithHome(paths []string, homeDir string, stream bool) (*CleanResult, error) {
	return ExecuteCleanPlanWithHome(paths, homeDir, "", stream)
}
func ExecuteCleanPlanWithHome(paths []string, homeDir, planID string, stream bool) (*CleanResult, error) {
	policy, err := safety.NewPolicy(homeDir)
	if err != nil {
		return nil, err
	}
	root, err := os.OpenRoot(policy.Home)
	if err != nil {
		return nil, err
	}
	defer root.Close()
	var plan *cleanPlan
	if planID != "" {
		planHome, resolveErr := safety.PlanHome(policy.Home)
		if resolveErr != nil {
			return nil, resolveErr
		}
		plan, err = loadPlan(policy.Home, planHome, planID)
		if err != nil {
			return nil, err
		}
	}
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	environment := newCleanupEnvironment(ctx, policy.Home, nil)
	result := &CleanResult{Type: "clean_done", Errors: []string{}, CompletedPaths: []string{}, FailedPaths: []string{}, SkippedPaths: []string{}, Status: "complete", BytesKind: "allocated_removed_estimate"}
	seen := map[string]bool{}
	counter := diskusage.NewCounter()
	for i, path := range paths {
		var snapshot *safety.Snapshot
		failure := func() error {
			if !filepath.IsAbs(path) {
				return fmt.Errorf("path must be absolute")
			}
			path = filepath.Clean(path)
			originalHome := filepath.Clean(homeDir)
			if originalHome != policy.Home && safety.Contains(originalHome, path) {
				relative, err := filepath.Rel(originalHome, path)
				if err != nil {
					return err
				}
				path = filepath.Join(policy.Home, relative)
			}
			if seen[path] {
				return fmt.Errorf("duplicate target")
			}
			seen[path] = true
			fresh, err := safety.NewPolicy(policy.Home)
			if err != nil {
				return err
			}
			if err := validateCandidate(fresh, path); err != nil {
				return err
			}
			rule := matchingAppRule(policy.Home, path)
			if rule != nil && (plan == nil || plan.Version != 2 || plan.Rules[path] != rule.ID) {
				return fmt.Errorf("application cleanup requires its current reviewed rule; rescan required")
			}
			if plan != nil {
				snapshot = plan.Candidates[path]
				if snapshot == nil || snapshot.Path != path {
					return fmt.Errorf("path was not in the reviewed plan")
				}
			} else {
				snapshot, err = safety.SnapshotPath(path)
				if err != nil {
					return err
				}
			}
			owner := environment.owner(policy.Home, path, "", rule)
			if plan != nil && plan.Version == 2 {
				expected := plan.Apps[path]
				if expected == "" || (expected != "system" && expected != "unidentified" && expected != owner.ID) {
					return fmt.Errorf("reviewed application identity changed; rescan required")
				}
			}
			if state := environment.ownerState(ctx, owner); state != "idle" {
				return fmt.Errorf("application state is %s; keeping target", state)
			}
			if err := snapshot.Validate(); err != nil {
				return err
			}
			if err := protectContentsForOwner(policy.Home, path, snapshot, len(owner.Bundles) > 0); err != nil {
				return err
			}
			size, _ := measurePathWithCounter(path, counter)
			guard := func() error {
				environment.lastAt = time.Time{}
				final, err := safety.NewPolicy(policy.Home)
				if err != nil {
					return err
				}
				if err := validateCandidate(final, path); err != nil {
					return err
				}
				if state := environment.ownerState(ctx, owner); state != "idle" {
					return fmt.Errorf("application state is %s; keeping target", state)
				}
				return protectActivity(policy.Home, path, len(owner.Bundles) > 0)
			}
			if err := safety.RemoveReviewed(root, policy.Home, snapshot, guard); err != nil {
				return err
			}
			result.FreedBytes += size
			return nil
		}()
		if failure != nil {
			result.Errors = append(result.Errors, fmt.Sprintf("%s: %v", path, failure))
			result.FailedPaths = append(result.FailedPaths, path)
		} else {
			result.CompletedPaths = append(result.CompletedPaths, path)
		}
		if stream {
			emit(CleanProgress{Type: "clean_progress", CurrentItem: path, Done: i + 1, Total: len(paths), FreedBytes: result.FreedBytes})
		}
	}
	if len(result.Errors) > 0 {
		result.Status = "failed"
		if len(result.CompletedPaths) > 0 {
			result.Status = "partial"
		}
	}
	if stream {
		emit(result)
	}
	return result, nil
}
func emit(value any) { data, _ := json.Marshal(value); fmt.Println(string(data)) }
func planRoot(home string) (*os.Root, error) {
	root, err := os.OpenRoot(home)
	if err != nil {
		return nil, err
	}
	for _, relative := range []string{".config", ".config/atbsys", ".config/atbsys/clean-plans"} {
		info, err := root.Lstat(relative)
		if os.IsNotExist(err) {
			err = root.Mkdir(relative, 0700)
			if err == nil {
				info, err = root.Lstat(relative)
			}
		}
		if err != nil {
			root.Close()
			return nil, err
		}
		if !info.IsDir() || info.Mode()&os.ModeSymlink != 0 {
			root.Close()
			return nil, fmt.Errorf("unsafe cleanup plan directory")
		}
		if relative == ".config/atbsys/clean-plans" && info.Mode().Perm()&0077 != 0 {
			root.Close()
			return nil, fmt.Errorf("cleanup plan directory is not private")
		}
	}
	plans, err := root.OpenRoot(".config/atbsys/clean-plans")
	root.Close()
	return plans, err
}
func savePlan(home string, plan *cleanPlan) (string, error) {
	root, err := planRoot(home)
	if err != nil {
		return "", err
	}
	defer root.Close()
	token := make([]byte, 24)
	if _, err := rand.Read(token); err != nil {
		return "", err
	}
	id := hex.EncodeToString(token)
	data, err := json.Marshal(plan)
	if len(data) > 30<<20 {
		return "", fmt.Errorf("cleanup plan too large; reduce scan scope")
	}
	if err != nil {
		return "", err
	}
	file, err := root.OpenFile(id+".json", os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
	if err != nil {
		return "", err
	}
	_, writeErr := file.Write(data)
	closeErr := file.Close()
	if writeErr != nil {
		return "", writeErr
	}
	if closeErr != nil {
		return "", closeErr
	}
	return id, nil
}
func loadPlan(home, planHome, id string) (*cleanPlan, error) {
	token, err := hex.DecodeString(id)
	if err != nil || len(token) != 24 {
		return nil, fmt.Errorf("invalid cleanup plan identifier")
	}
	root, err := planRoot(planHome)
	if err != nil {
		return nil, err
	}
	defer root.Close()
	info, err := root.Lstat(id + ".json")
	if err != nil {
		return nil, err
	}
	if !info.Mode().IsRegular() || info.Mode().Perm()&0077 != 0 {
		return nil, fmt.Errorf("unsafe cleanup plan file")
	}
	file, err := root.Open(id + ".json")
	if err != nil {
		return nil, err
	}
	defer file.Close()
	data, err := io.ReadAll(io.LimitReader(file, 32<<20))
	if err != nil {
		return nil, err
	}
	var plan cleanPlan
	if err := json.Unmarshal(data, &plan); err != nil {
		return nil, err
	}
	age := time.Since(plan.Created)
	if (plan.Version != 0 && plan.Version != 2) || plan.Home != home || age < 0 || age > planLifetime {
		return nil, fmt.Errorf("cleanup plan expired or belongs to another home; rescan required")
	}
	return &plan, nil
}
