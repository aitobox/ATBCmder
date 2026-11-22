package clean

import (
	"context"
	"crypto/sha256"
	"encoding/json"
	"errors"
	"fmt"
	"io/fs"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"
	"time"

	"github.com/aitobox/atbcmder/mole-bridge/internal/diskusage"
	"github.com/aitobox/atbcmder/mole-bridge/internal/safety"
)

// CleanItem is a single reviewed selection; labels never authorize deletion.
type CleanItem struct {
	ID          string           `json:"id"`
	RuleID      string           `json:"rule_id"`
	AppID       string           `json:"app_id"`
	AppName     string           `json:"app_name"`
	Owners      []string         `json:"owners"`
	CategoryID  string           `json:"category_id"`
	Kind        string           `json:"kind"`
	Path        string           `json:"path"`
	SizeBytes       int64            `json:"size_bytes"`
	SizeKnown       bool             `json:"size_known"`
	SizeApproximate bool             `json:"size_approximate,omitempty"`
	Items           int              `json:"items"`
	Eligibility string           `json:"eligibility"`
	ReasonCode  string           `json:"reason_code"`
	Risk        string           `json:"risk"`
	Selected    bool             `json:"selected"`
	Allocations map[string]int64 `json:"allocations"`
}

type processReader func(context.Context) ([]byte, error)
type handleReader func(string, bool) string

type runningAppsTracker struct {
	tokens    map[string]bool
	bundleIDs []string
}

func newRunningAppsTracker(raw string) *runningAppsTracker {
	tracker := &runningAppsTracker{
		tokens: make(map[string]bool),
	}
	for _, part := range strings.FieldsFunc(raw, func(r rune) bool {
		return r == ',' || r == '\n' || r == '\r' || r == ';'
	}) {
		token := strings.TrimSpace(part)
		if token == "" {
			continue
		}
		tracker.tokens[token] = true
		tracker.tokens[strings.ToLower(token)] = true
		if strings.Contains(token, ".") {
			tracker.bundleIDs = append(tracker.bundleIDs, token)
		}
	}
	return tracker
}

func (t *runningAppsTracker) isAppRunning(app application) bool {
	if t == nil {
		return false
	}
	if app.ID != "" {
		if t.tokens[app.ID] || t.tokens[strings.ToLower(app.ID)] {
			return true
		}
		prefix := app.ID + "."
		for _, bid := range t.bundleIDs {
			if strings.HasPrefix(bid, prefix) {
				return true
			}
		}
	}
	for _, b := range app.Bundles {
		if t.tokens[b] || t.tokens[strings.ToLower(b)] {
			return true
		}
	}
	if app.Name != "" && (t.tokens[app.Name] || t.tokens[strings.ToLower(app.Name)]) {
		return true
	}
	return false
}

func isSandboxed() bool {
	return os.Getenv("APP_SANDBOX_CONTAINER_ID") != "" || strings.Contains(os.Getenv("HOME"), "/Library/Containers/")
}

type cleanupEnvironment struct {
	index           applicationIndex
	processes       processReader
	processMetadata map[string]processMetadata
	runningApps     *runningAppsTracker
	lastAt          time.Time
	lastProcesses   []byte
	lastError       error
}

func newCleanupEnvironment(ctx context.Context, home string, read processReader) *cleanupEnvironment {
	var tracker *runningAppsTracker
	if raw := os.Getenv("ATBSYS_RUNNING_APPS"); raw != "" {
		tracker = newRunningAppsTracker(raw)
	} else if isSandboxed() {
		tracker = newRunningAppsTracker("")
	}
	if read == nil {
		read = func(ctx context.Context) ([]byte, error) {
			if tracker != nil || isSandboxed() {
				return nil, nil
			}
			ctx, cancel := context.WithTimeout(ctx, 10*time.Second)
			defer cancel()
			return runProcessListing(ctx)
		}
	}
	env := &cleanupEnvironment{
		index:           readApplicationIndex(ctx, home),
		processes:       read,
		processMetadata: map[string]processMetadata{},
		runningApps:     tracker,
	}
	if env.runningApps == nil {
		env.captureProcesses(ctx)
	}
	return env
}
func (env *cleanupEnvironment) ownerState(ctx context.Context, app application) string {
	if len(app.Bundles) == 0 {
		return "idle"
	}
	if env.runningApps != nil {
		if env.runningApps.isAppRunning(app) {
			return "running"
		}
		return "idle"
	}
	data, err := env.captureProcesses(ctx)
	if err != nil || len(strings.TrimSpace(string(data))) == 0 {
		return "unknown"
	}
	for _, name := range app.Bundles {
		if strings.Contains(string(data), "/"+name+".app/") {
			return "running"
		}
		pattern := regexp.MustCompile(`(?m)(?:^|\s)` + regexp.QuoteMeta(name) + `(?:\s+--|\s*$)`)
		if pattern.Match(data) {
			return "running"
		}
	}
	applications, complete := env.processApplications(ctx, data)
	for id := range applications {
		if id == app.ID || strings.HasPrefix(id, app.ID+".") {
			return "running"
		}
	}
	if !complete || strings.HasPrefix(app.ID, "shared.") {
		return "unknown"
	}
	return "idle"
}
func (env *cleanupEnvironment) owner(home, path, category string, rule *applicationRule) application {
	app := appForPath(home, path, category, env.index)
	if rule != nil && rule.App.ID != "" {
		app = rule.App
	}
	if meta, ok := env.index[app.ID]; ok {
		app.Name = meta.Name
		app.Bundles = append(append([]string{}, app.Bundles...), meta.Bundles...)
	}
	return app
}

type cleanupCandidate struct {
	path, category string
	rule           *applicationRule
	issue          string
}

func cleanupCandidates(home string, categories []CleanCategory) []cleanupCandidate {
	var result []cleanupCandidate
	seen := map[string]bool{}
	for _, candidate := range applicationCandidates(home) {
		if seen[candidate.Path] {
			continue
		}
		seen[candidate.Path] = true
		rule := candidate.Rule
		result = append(result, cleanupCandidate{candidate.Path, rule.Category, &rule, candidate.Issue})
	}
	for _, category := range categories {
		for _, path := range candidatePaths(home, category.ID) {
			if seen[path] {
				continue
			}
			overlap := false
			for _, existing := range result {
				if safety.Intersects(path, existing.path) {
					overlap = true
					break
				}
			}
			if overlap {
				continue
			}
			seen[path] = true
			result = append(result, cleanupCandidate{path, category.ID, nil, ""})
		}
	}
	return result
}

func scanCleanable(homeDir string, read processReader) (*CleanScanResult, error) {
	return scanCleanableWithProbe(homeDir, read, openHandleState)
}

// The classifier accepts a probe so fixture tests do not depend on host process
// permissions or load. Public scan and execution always use the real probe.
func scanCleanableWithProbe(homeDir string, read processReader, handles handleReader) (*CleanScanResult, error) {
	policy, err := safety.NewPolicy(homeDir)
	if err != nil {
		return nil, err
	}
	home := policy.Home
	ctx, cancel := context.WithTimeout(context.Background(), 90*time.Second)
	defer cancel()
	env := newCleanupEnvironment(ctx, home, read)
	categories := cleanupCategories()
	plan := cleanPlan{Home: home, Created: time.Now(), Version: 2, Candidates: map[string]*safety.Snapshot{}, Rules: map[string]string{}, Apps: map[string]string{}}
	result := &CleanScanResult{Type: "clean_scan", ProtocolVersion: 2, ScanStatus: "complete", Items: []CleanItem{}, Reports: []CleanReport{}}
	seenAllocations := map[string]bool{}
	allAllocations := map[string]bool{}
	planBytes := 0
	for _, candidate := range cleanupCandidates(home, categories) {
		if ctx.Err() != nil || len(result.Items) >= 4096 {
			result.ScanStatus = "partial"
			break
		}
		path := candidate.path
		if _, err := os.Lstat(path); os.IsNotExist(err) && candidate.issue == "" {
			continue
		}
		app := env.owner(home, path, candidate.category, candidate.rule)
		ruleID, kind, risk, selected := "legacy", "cache", "safe", true
		for _, category := range categories {
			if category.ID == candidate.category {
				risk, selected = category.Risk, category.Selected
			}
		}
		if candidate.category == "system_logs" {
			kind = "logs"
		}
		if candidate.rule != nil {
			ruleID, kind, risk, selected = candidate.rule.ID, candidate.rule.Kind, candidate.rule.Risk, candidate.rule.Selected
		}
		if strings.HasPrefix(app.ID, "shared.") {
			risk, selected = "warning", false
		}
		key := sha256.Sum256([]byte(ruleID + ":" + path))
		item := CleanItem{ID: fmt.Sprintf("%x", key[:16]), RuleID: ruleID, AppID: app.ID, AppName: app.Name, Owners: app.Bundles, CategoryID: candidate.category, Kind: kind, Path: path, Risk: risk, Eligibility: "kept", Allocations: map[string]int64{}}
		if candidate.issue != "" {
			item.ReasonCode = candidate.issue
			result.Items = append(result.Items, item)
			if candidate.issue == "unavailable" || candidate.issue == "scan_incomplete" {
				result.ScanStatus = "partial"
			}
			continue
		}
		var snapshot *safety.Snapshot
		check := func() error {
			if err := validateCandidate(policy, path); err != nil {
				return err
			}
			if state := env.ownerState(ctx, app); state != "idle" {
				return fmt.Errorf("app_%s", state)
			}
			var err error
			snapshot, err = safety.SnapshotPathBounded(ctx, path, 25000)
			if err != nil {
				return err
			}
			if err := protectContentsWithProbe(home, path, snapshot, len(app.Bundles) > 0, handles); err != nil {
				return err
			}
			if err := snapshot.Validate(); err != nil {
				return err
			}
			if state := env.ownerState(ctx, app); state != "idle" {
				return fmt.Errorf("app_%s", state)
			}
			return nil
		}
		if err := check(); err != nil {
			item.ReasonCode = cleanupReason(err)
			if item.ReasonCode == "scan_incomplete" || item.ReasonCode == "too_many_files" || item.ReasonCode == "unavailable" {
				result.ScanStatus = "partial"
			}
			measureKeptItem(ctx, &item, snapshot)
			result.Items = append(result.Items, item)
			continue
		}
		measureOK := true
		for _, node := range snapshot.Nodes {
			info, err := os.Lstat(node.Path)
			if err != nil {
				measureOK = false
				break
			}
			if info.IsDir() {
				continue
			}
			key, size := diskusage.Contribution(node.Path, info)
			item.Allocations[key] = size
		}
		if !measureOK || snapshot.Validate() != nil {
			item.ReasonCode = "changed"
			item.Allocations = map[string]int64{}
			measureKeptItem(ctx, &item, snapshot)
			if item.SizeKnown {
				item.SizeApproximate = true
			}
			result.Items = append(result.Items, item)
			continue
		}
		for _, size := range item.Allocations {
			item.SizeBytes += size
		}
		item.SizeKnown, item.Eligibility, item.Selected, item.Items = true, "ready", selected, len(snapshot.Nodes)
		encoded, _ := json.Marshal(snapshot)
		if len(plan.Candidates) >= 512 || len(encoded) > 24<<20-planBytes {
			item.Eligibility, item.Selected, item.ReasonCode = "kept", false, "scan_incomplete"
			item.Allocations = map[string]int64{}
			result.ScanStatus = "partial"
			result.Items = append(result.Items, item)
			continue
		}
		planBytes += len(encoded)
		plan.Candidates[path], plan.Rules[path], plan.Apps[path] = snapshot, ruleID, app.ID
		result.Items = append(result.Items, item)
		for key, size := range item.Allocations {
			if !allAllocations[key] {
				result.TotalBytes += size
				allAllocations[key] = true
			}
		}
		for i := range categories {
			if categories[i].ID == candidate.category {
				// Legacy category-only clients cannot opt into a warning
				// leaf individually, so do not hide one in a safe summary.
				if categories[i].Selected && item.Risk != "safe" {
					continue
				}
				attributed := int64(0)
				for key, size := range item.Allocations {
					if !seenAllocations[key] {
						attributed += size
						seenAllocations[key] = true
					}
				}
				categories[i].Paths = append(categories[i].Paths, path)
				categories[i].PathBytes[path] = attributed
				categories[i].SizeBytes += attributed
				categories[i].Items += item.Items
			}
		}
	}
	planHome, err := safety.PlanHome(home)
	if err != nil {
		return nil, err
	}
	id, err := savePlan(planHome, &plan)
	if err != nil {
		return nil, fmt.Errorf("cannot save reviewed cleanup plan: %w", err)
	}
	result.Categories, result.PlanID = categories, id
	maven := filepath.Join(home, ".m2/repository")
	if safety.ValidateNoLinks(maven) == nil {
		size, _ := measurePath(maven)
		result.Reports = append(result.Reports, CleanReport{maven, "maven_repository_report_only", size})
	}
	return result, nil
}
var (
	keptMeasureMaxNodes = 200_000
	keptMeasureTimeout  = 1500 * time.Millisecond
)

func measureKeptItem(ctx context.Context, item *CleanItem, snapshot *safety.Snapshot) {
	item.Allocations = map[string]int64{}
	if snapshot != nil {
		counter := diskusage.NewCounter()
		var total int64
		approximate := false
		for _, node := range snapshot.Nodes {
			if os.FileMode(node.Mode).IsDir() {
				continue
			}
			info, err := os.Lstat(node.Path)
			if err != nil {
				approximate = true
				continue
			}
			total += counter.Measure(node.Path, info)
		}
		item.SizeBytes = total
		item.Items = len(snapshot.Nodes)
		item.SizeKnown = true
		item.SizeApproximate = approximate
		return
	}
	if ctx.Err() != nil {
		return
	}
	if err := safety.ValidateNoLinks(item.Path); err != nil {
		return
	}
	info, err := os.Lstat(item.Path)
	if err != nil || info.Mode()&os.ModeSymlink != 0 {
		return
	}
	if !info.IsDir() {
		item.SizeBytes = diskusage.AllocatedBytes(info)
		item.Items = 1
		item.SizeKnown = true
		item.SizeApproximate = false
		return
	}
	walkCtx, cancel := context.WithTimeout(ctx, keptMeasureTimeout)
	defer cancel()
	counter := diskusage.NewCounter()
	var total int64
	visited := 0
	approximate := false
	rootFailed := false
	_ = filepath.WalkDir(item.Path, func(cur string, d fs.DirEntry, walkErr error) error {
		if walkCtx.Err() != nil || visited >= keptMeasureMaxNodes {
			approximate = true
			return fs.SkipAll
		}
		if walkErr != nil {
			if cur == item.Path {
				rootFailed = true
				return fs.SkipAll
			}
			approximate = true
			return nil
		}
		if d.Type()&os.ModeSymlink != 0 {
			return nil
		}
		visited++
		if d.IsDir() {
			return nil
		}
		entryInfo, err := d.Info()
		if err != nil {
			approximate = true
			return nil
		}
		total += counter.Measure(cur, entryInfo)
		return nil
	})
	if rootFailed {
		return
	}
	item.SizeBytes = total
	item.Items = visited
	item.SizeKnown = true
	item.SizeApproximate = approximate
}

func cleanupReason(err error) string {
	text := err.Error()
	switch {
	case text == "app_running":
		return "app_running"
	case text == "app_unknown":
		return "app_unknown"
	case errors.Is(err, context.DeadlineExceeded):
		return "scan_incomplete"
	case strings.Contains(text, "traversal limit"):
		return "too_many_files"
	case strings.Contains(text, "whitelist"):
		return "whitelisted"
	case strings.Contains(text, "changed"):
		return "changed"
	case strings.Contains(text, "database family") || strings.Contains(text, "SQLite family"):
		return "contains_database"
	case strings.Contains(text, "open-handle state is active"):
		return "in_use"
	case strings.Contains(text, "open-handle state is unknown") || strings.Contains(text, "open-handle probe unavailable"):
		return "handle_unknown"
	case strings.Contains(text, "symbolic link"):
		return "contains_symlink"
	case strings.Contains(text, "unwritable"):
		return "unwritable"
	case strings.Contains(text, "permission") || strings.Contains(text, "unavailable") || strings.Contains(text, "cannot inspect") || strings.Contains(text, "cannot be inspected"):
		return "unavailable"
	default:
		return "protected"
	}
}

func runProcessListing(ctx context.Context) ([]byte, error) {
	if isSandboxed() {
		return nil, fmt.Errorf("process listing unavailable in sandbox")
	}
	tool := systemTool("ps")
	if tool == "" {
		return nil, fmt.Errorf("process tool unavailable")
	}
	command := exec.CommandContext(ctx, tool, "-ww", "-axo", "pid=,args=")
	command.Env = append(os.Environ(), "LC_ALL=C", "LANG=C")
	return command.Output()
}
