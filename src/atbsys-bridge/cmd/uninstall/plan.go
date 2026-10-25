// Reviewed uninstall plans preserve ownership and identity across one-shot processes.
package uninstall

import (
	"context"
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
	"time"

	"github.com/aitobox/atbcmder/mole-bridge/internal/diskusage"
	"github.com/aitobox/atbcmder/mole-bridge/internal/safety"
)

var bundlePattern = regexp.MustCompile(`^[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+){1,}$`)
var planPattern = regexp.MustCompile(`^[a-f0-9]{32}$`)

func canonicalSystemPath(path string) string {
	for _, prefix := range []string{"/var/", "/tmp/"} {
		if strings.HasPrefix(path, prefix) {
			return "/private" + path
		}
	}
	return filepath.Clean(path)
}

func validBundleID(id string) bool     { return bundlePattern.MatchString(id) }
func bundleChild(name, id string) bool { return name == id || strings.HasPrefix(name, id+".") }

type reviewedPlan struct {
	Preview  UninstallPreview            `json:"preview"`
	Home     string                      `json:"home"`
	App      *safety.Snapshot            `json:"app_snapshot"`
	Remnants map[string]*safety.Snapshot `json:"remnant_snapshots"`
	Siblings string                      `json:"siblings"`
	Expires  int64                       `json:"expires"`
}

// inventory avoids sizing every installed application during ownership checks.
func inventory(dirs []string) ([]AppInfo, bool) {
	apps := []AppInfo{}
	complete := true
	deadline := time.Now().Add(2 * time.Second)
	remainingDirs, remainingEntries := 4096, 50000
	var scan func(string, int)
	scan = func(dir string, depth int) {
		if depth > 16 || remainingDirs <= 0 || time.Now().After(deadline) {
			complete = false
			return
		}
		remainingDirs--
		entries, err := os.ReadDir(dir)
		if os.IsNotExist(err) {
			return
		}
		if err != nil {
			complete = false
			return
		}
		for _, entry := range entries {
			if remainingEntries <= 0 || time.Now().After(deadline) {
				complete = false
				return
			}
			remainingEntries--
			path := filepath.Join(dir, entry.Name())
			if strings.HasSuffix(entry.Name(), ".app") {
				resolved, resolveErr := filepath.EvalSymlinks(path)
				if resolveErr != nil {
					complete = false
					continue
				}
				path = resolved
				name, id, _, _ := parseInfoPlist(bundlePlistPath(path))
				if name == "" {
					name = strings.TrimSuffix(entry.Name(), ".app")
				}
				if id == "" {
					complete = false
					continue
				}
				apps = append(apps, AppInfo{Name: name, BundleID: id, Path: path})
			} else if entry.IsDir() {
				scan(path, depth+1)
			} else if entry.Type()&os.ModeSymlink != 0 {
				// App aliases above are inspected read-only. Other directory
				// aliases are not traversed, so cannot prove app absence.
				info, err := os.Stat(path)
				if err != nil || info.IsDir() {
					complete = false
				}
			}
		}
	}
	for _, dir := range dirs {
		scan(canonicalSystemPath(dir), 0)
	}
	return apps, complete
}

func siblingState(app AppInfo, dirs []string) (string, bool) {
	apps, complete := inventory(dirs)
	var rows []string
	hasSibling := !complete
	for _, other := range apps {
		if other.Path == app.Path {
			continue
		}
		if strings.EqualFold(other.BundleID, app.BundleID) || strings.EqualFold(other.Name, app.Name) {
			hasSibling = true
			snap, err := safety.SnapshotPath(other.Path, true)
			if err != nil {
				rows = append(rows, other.Path+":unavailable")
				continue
			}
			rows = append(rows, other.Path+":"+snap.Digest)
		}
	}
	if !complete {
		rows = append(rows, "inventory-incomplete")
	}
	sort.Strings(rows)
	digest := sha256.Sum256([]byte(strings.Join(rows, "\n")))
	return hex.EncodeToString(digest[:]), hasSibling
}

func planDirectory(home string) (string, error) {
	root, err := os.OpenRoot(home)
	if err != nil {
		return "", err
	}
	defer root.Close()
	const relative = ".cache/atbsys/uninstall-plans"
	for _, component := range []string{".cache", ".cache/atbsys", relative} {
		info, err := root.Lstat(component)
		if os.IsNotExist(err) {
			err = root.Mkdir(component, 0700)
			if err == nil {
				info, err = root.Lstat(component)
			}
		}
		if err != nil {
			return "", err
		}
		if !info.IsDir() || info.Mode()&os.ModeSymlink != 0 {
			return "", fmt.Errorf("unsafe uninstall plan directory")
		}
	}
	dir := filepath.Join(home, relative)
	if err := safety.ValidateNoLinks(dir); err != nil {
		return "", err
	}
	info, err := os.Stat(dir)
	if err != nil {
		return "", err
	}
	if info.Mode().Perm()&0077 != 0 {
		return "", fmt.Errorf("uninstall plan directory is not private")
	}
	return dir, nil
}

func buildPreview(target, home string, dirs []string) (*UninstallPreview, error) {
	policy, err := safety.NewPolicy(home)
	if err != nil {
		return nil, err
	}
	var app AppInfo
	counter := diskusage.NewCounter()
	if filepath.IsAbs(target) && strings.HasSuffix(target, ".app") {
		target = canonicalSystemPath(target)
		if err := safety.ValidateNoLinks(target); err != nil {
			return nil, err
		}
		app, err = readAppBundleWithCounter(target, counter)
		if err != nil {
			return nil, err
		}
	} else {
		apps, _ := inventory(dirs)
		for _, candidate := range apps {
			if strings.EqualFold(candidate.BundleID, target) || strings.EqualFold(candidate.Name, target) {
				if app.Path != "" {
					return nil, fmt.Errorf("ambiguous application; select an exact path")
				}
				app = candidate
			}
		}
		if app.Path == "" {
			return nil, fmt.Errorf("application identity not found; select an installed app")
		}
		app, err = readAppBundleWithCounter(app.Path, counter)
		if err != nil {
			return nil, err
		}
	}
	if !validBundleID(app.BundleID) {
		return nil, fmt.Errorf("invalid application bundle identifier")
	}
	if !permittedApp(app.Path, dirs) {
		return nil, fmt.Errorf("application is outside approved application directories")
	}
	if IsSystemApp(app) || officialUninstaller(app.BundleID) {
		return nil, fmt.Errorf("application requires its system or official uninstaller")
	}
	snapshot, err := safety.SnapshotPath(app.Path, true)
	if err != nil {
		return nil, err
	}
	siblings, shared := siblingState(app, dirs)
	remnants := searchRemnantsWithCounter(app, policy.Home, counter)
	plan := reviewedPlan{Home: policy.Home, App: snapshot, Remnants: map[string]*safety.Snapshot{}, Siblings: siblings, Expires: time.Now().Add(30 * time.Minute).Unix()}
	preview := UninstallPreview{App: app, Remnants: []AppRemnant{}, TotalBytes: app.SizeBytes}
	for _, r := range remnants {
		if err := policy.Validate(r.Path); err != nil {
			continue
		}
		snap, err := safety.SnapshotPath(r.Path)
		if err != nil {
			continue
		}
		r.Identity = snap.Digest
		if r.Selected {
			r.DataKind = "disposable"
		} else {
			r.Reason = "personal_data"
		}
		lower := strings.ToLower(r.Path)
		if shared {
			r.Selected = false
			r.Reason = "shared_data"
		}
		// These cache roots contain authored/offline state despite their names.
		if strings.Contains(lower, "com.spotify.client") || strings.Contains(lower, "com.raycast.macos") || strings.Contains(lower, "mullvadbrowser") {
			r.Selected = false
			r.DataKind = "personal"
			r.Reason = "personal_data"
		}
		if strings.EqualFold(app.BundleID, "com.valvesoftware.steam") && strings.Contains(lower, "application support/steam") {
			r.Selected = false
			r.Reason = "protected_library"
		}
		preview.Remnants = append(preview.Remnants, r)
		plan.Remnants[r.Path] = snap
		preview.TotalBytes += r.SizeBytes
	}
	key := make([]byte, 16)
	if _, err := rand.Read(key); err != nil {
		return nil, err
	}
	appInfo, err := os.Lstat(app.Path)
	if err != nil {
		return nil, err
	}
	infoPath := bundlePlistPath(app.Path)
	if err := safety.ValidateNoLinks(infoPath); err != nil {
		return nil, fmt.Errorf("application metadata is redirected: %w", err)
	}
	plistInfo, err := os.Lstat(infoPath)
	if err != nil || !plistInfo.Mode().IsRegular() {
		return nil, fmt.Errorf("application metadata is not a regular file")
	}
	preview.AppIdentity = fmt.Sprintf("%s:%d", safety.Identity(appInfo), appInfo.ModTime().UnixNano())
	preview.InfoIdentity = fmt.Sprintf("%s:%d", safety.Identity(plistInfo), plistInfo.ModTime().UnixNano())
	preview.InfoPath = infoPath
	preview.Expires = plan.Expires
	preview.PlanID = hex.EncodeToString(key)
	plan.Preview = preview
	planHome, err := safety.PlanHome(policy.Home)
	if err != nil {
		return nil, err
	}
	dir, err := planDirectory(planHome)
	if err != nil {
		return nil, err
	}
	data, err := json.Marshal(plan)
	if err != nil {
		return nil, err
	}
	if len(data) > 16<<20 {
		return nil, fmt.Errorf("uninstall plan too large; selected app kept")
	}
	file, err := os.OpenFile(filepath.Join(dir, preview.PlanID+".json"), os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
	if err != nil {
		return nil, err
	}
	_, writeErr := file.Write(data)
	closeErr := file.Close()
	if writeErr != nil {
		return nil, writeErr
	}
	if closeErr != nil {
		return nil, closeErr
	}
	return &preview, nil
}

func permittedApp(path string, dirs []string) bool {
	if !filepath.IsAbs(path) || !strings.HasSuffix(path, ".app") {
		return false
	}
	for _, dir := range dirs {
		if safety.Contains(canonicalSystemPath(dir), canonicalSystemPath(path)) && canonicalSystemPath(path) != canonicalSystemPath(dir) {
			return true
		}
	}
	return false
}

func officialUninstaller(id string) bool {
	id = strings.ToLower(id)
	for _, prefix := range []string{"com.crowdstrike.", "com.sentinelone.", "com.symantec.", "com.broadcom.", "com.alibaba.security.", "com.sophos.", "com.carbonblack.", "com.vmware.carbonblack.", "com.microsoft.wdav"} {
		if strings.HasPrefix(id, prefix) {
			return true
		}
	}
	return false
}

func appIdle(app AppInfo) error {
	if _, err := os.Stat("/bin/ps"); err != nil {
		return fmt.Errorf("process inventory unavailable")
	}
	ctx, cancel := context.WithTimeout(context.Background(), time.Second)
	defer cancel()
	output, err := exec.CommandContext(ctx, "/bin/ps", "-wwaxo", "comm=").Output()
	if err != nil {
		return fmt.Errorf("process inventory unavailable: %w", err)
	}
	for _, line := range strings.Split(string(output), "\n") {
		if safety.Contains(app.Path, strings.TrimSpace(line)) {
			return fmt.Errorf("application is running; quit it before uninstalling")
		}
	}
	return nil
}

// ExecuteUninstallPlanWithHome consumes only candidates captured by an earlier preview.
func ExecuteUninstallPlanWithHome(id, home string, dirs []string, remnantsOnly, stream bool) (*UninstallResult, error) {
	policy, err := safety.NewPolicy(home)
	if err != nil {
		return nil, err
	}
	if !planPattern.MatchString(id) {
		return nil, fmt.Errorf("invalid reviewed uninstall plan")
	}
	planHome, err := safety.PlanHome(policy.Home)
	if err != nil {
		return nil, err
	}
	dir, err := planDirectory(planHome)
	if err != nil {
		return nil, err
	}
	path := filepath.Join(dir, id+".json")
	if err := safety.ValidateNoLinks(path); err != nil {
		return nil, err
	}
	info, err := os.Lstat(path)
	if err != nil {
		return nil, err
	}
	if !info.Mode().IsRegular() || info.Mode().Perm()&0077 != 0 {
		return nil, fmt.Errorf("unsafe uninstall plan file")
	}
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	var plan reviewedPlan
	decodeErr := json.NewDecoder(io.LimitReader(f, 16<<20)).Decode(&plan)
	f.Close()
	if decodeErr != nil {
		return nil, decodeErr
	}
	if plan.Home != policy.Home || plan.Expires < time.Now().Unix() || plan.App == nil || plan.Preview.PlanID != id {
		return nil, fmt.Errorf("uninstall preview expired; rescan required")
	}
	app := plan.Preview.App
	result := &UninstallResult{Type: "uninstall_done", AppName: app.Name, Errors: []string{}}
	fail := func(err error) (*UninstallResult, error) {
		result.Success = false
		result.Errors = append(result.Errors, err.Error())
		if stream {
			data, _ := json.Marshal(result)
			fmt.Println(string(data))
		}
		return result, nil
	}
	if !validBundleID(app.BundleID) || !permittedApp(app.Path, dirs) || IsSystemApp(app) || officialUninstaller(app.BundleID) {
		return fail(fmt.Errorf("application is protected"))
	}
	if plan.App.Path != app.Path {
		return fail(fmt.Errorf("application snapshot does not match reviewed target"))
	}
	for _, remnant := range plan.Preview.Remnants {
		if !remnant.Selected {
			continue
		}
		snapshot := plan.Remnants[remnant.Path]
		if snapshot == nil || snapshot.Path != remnant.Path || snapshot.Digest != remnant.Identity {
			return fail(fmt.Errorf("remnant snapshot does not match reviewed target"))
		}
	}
	siblings, _ := siblingState(app, dirs)
	if siblings != plan.Siblings {
		return fail(fmt.Errorf("application installation set changed; rescan required"))
	}
	if err := appIdle(app); err != nil {
		return fail(err)
	}
	if _, err := os.Lstat(app.Path); err == nil {
		if err := plan.App.Validate(); err != nil {
			return fail(err)
		}
	} else if !os.IsNotExist(err) || !remnantsOnly {
		return fail(fmt.Errorf("selected app changed; rescan required"))
	}
	if !remnantsOnly {
		root, err := os.OpenRoot(filepath.Dir(app.Path))
		if err != nil {
			return fail(err)
		}
		err = safety.RemoveReviewed(root, filepath.Dir(app.Path), plan.App, func() error { return appIdle(app) })
		root.Close()
		if err != nil {
			return fail(err)
		}
		result.FreedBytes += app.SizeBytes
	}
	root, err := os.OpenRoot(policy.Home)
	if err != nil {
		return fail(err)
	}
	defer root.Close()
	done := 0
	for _, r := range plan.Preview.Remnants {
		if !r.Selected {
			continue
		}
		snap := plan.Remnants[r.Path]
		if snap == nil {
			return fail(fmt.Errorf("reviewed candidate identity missing"))
		}
		guard := func() error {
			p, e := safety.NewPolicy(home)
			if e != nil {
				return e
			}
			if e = p.Validate(r.Path); e != nil {
				return e
			}
			if e = appIdle(app); e != nil {
				return e
			}
			if current, _ := siblingState(app, dirs); current != plan.Siblings {
				return fmt.Errorf("installation set changed")
			}
			return nil
		}
		if err := safety.RemoveReviewed(root, policy.Home, snap, guard); err != nil {
			result.Errors = append(result.Errors, fmt.Sprintf("%s: %v", r.Path, err))
		} else {
			result.FreedBytes += r.SizeBytes
		}
		done++
		if stream {
			data, _ := json.Marshal(UninstallProgress{Type: "uninstall_progress", AppName: app.Name, Done: done, Total: len(plan.Preview.Remnants)})
			fmt.Println(string(data))
		}
	}
	result.Success = len(result.Errors) == 0
	// Plans are single-use after effects; an error requires a new preview too.
	_ = os.Remove(path)
	if stream {
		data, _ := json.Marshal(result)
		fmt.Println(string(data))
	}
	return result, nil
}
