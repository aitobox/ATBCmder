package clean

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"testing"

	"github.com/aitobox/atbcmder/mole-bridge/internal/safety"
)

func perAppFixture(t *testing.T, relative string) (string, string) {
	t.Helper()
	home, err := filepath.EvalSymlinks(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	t.Setenv("ATBSYS_PLAN_HOME", home)
	file := filepath.Join(home, relative, "payload")
	if err := os.MkdirAll(filepath.Dir(file), 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(file, []byte("disposable"), 0600); err != nil {
		t.Fatal(err)
	}
	return home, filepath.Dir(file)
}
func idleProcesses(context.Context) ([]byte, error) { return []byte("1 /sbin/launchd\n"), nil }

func TestPerAppUnknownOwnerCannotAuthorizeCache(t *testing.T) {
	home, cache := perAppFixture(t, "Library/Application Support/Slack/Cache")
	scan, err := scanCleanable(home, func(context.Context) ([]byte, error) { return nil, fmt.Errorf("process list unavailable") })
	if err != nil {
		t.Fatal(err)
	}
	found := false
	for _, item := range scan.Items {
		if item.Path == cache {
			found = true
			if item.Eligibility != "kept" || item.Selected || item.ReasonCode != "app_unknown" {
				t.Fatalf("unknown owner was authorized: %+v", item)
			}
		}
	}
	if !found {
		t.Fatal("unknown state disappeared from results")
	}
	plan, err := loadPlan(home, home, scan.PlanID)
	if err != nil {
		t.Fatal(err)
	}
	if plan.Candidates[cache] != nil {
		t.Fatal("unknown owner entered executable plan")
	}
}
func TestPerAppSharedCacheNeverInfersOneOwner(t *testing.T) {
	home, cache := perAppFixture(t, "Library/Application Support/CodeBuddyExtension/Cache")
	scan, err := scanCleanable(home, idleProcesses)
	if err != nil {
		t.Fatal(err)
	}
	for _, item := range scan.Items {
		if item.Path == cache {
			if item.Selected || item.Eligibility != "kept" {
				t.Fatalf("unresolved shared owners were authorized: %+v", item)
			}
			return
		}
	}
	t.Fatal("missing shared cache report")
}
func TestPerAppProfilesKeepLoginState(t *testing.T) {
	home, cache := perAppFixture(t, "Library/Application Support/Google/Chrome/Profile 1/Code Cache")
	login := filepath.Join(filepath.Dir(cache), "Login Data")
	if err := os.WriteFile(login, []byte("SQLite format 3\x00"), 0600); err != nil {
		t.Fatal(err)
	}
	scan, err := scanCleanable(home, idleProcesses)
	if err != nil {
		t.Fatal(err)
	}
	found := false
	for _, item := range scan.Items {
		if item.Path == cache {
			found = true
			if item.Eligibility != "ready" {
				t.Fatalf("idle disposable leaf missing: %+v", item)
			}
		}
		if safety.Contains(item.Path, login) && item.Eligibility == "ready" {
			t.Fatal("profile root could delete login data")
		}
	}
	if !found {
		t.Fatal("missing profile cache")
	}
}
func TestPerAppChangedRuleRequiresRescan(t *testing.T) {
	home, cache := perAppFixture(t, "Library/Application Support/Code/Cache")
	scan, err := scanCleanable(home, idleProcesses)
	if err != nil {
		t.Fatal(err)
	}
	plan, err := loadPlan(home, home, scan.PlanID)
	if err != nil {
		t.Fatal(err)
	}
	if plan.Candidates[cache] == nil {
		t.Fatal("test cache was not reviewed")
	}
	plan.Rules[cache] = "different-rule"
	data, _ := json.Marshal(plan)
	if err := os.WriteFile(filepath.Join(home, ".config/atbsys/clean-plans", scan.PlanID+".json"), data, 0600); err != nil {
		t.Fatal(err)
	}
	result, err := ExecuteCleanPlanWithHome([]string{cache}, home, scan.PlanID, false)
	if err == nil && len(result.Errors) == 0 {
		t.Fatal("changed rule was accepted")
	}
	if _, err := os.Stat(filepath.Join(cache, "payload")); err != nil {
		t.Fatal("changed rule deleted data")
	}
}
func TestPerAppIncompleteSnapshotHasNoExecutablePrefix(t *testing.T) {
	home, cache := perAppFixture(t, "Library/Caches/example")
	_ = home
	snapshot, err := safety.SnapshotPathBounded(context.Background(), cache, 1)
	if err == nil || snapshot != nil {
		t.Fatal("bounded traversal authorized a prefix")
	}
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	snapshot, err = safety.SnapshotPathBounded(ctx, cache, 100)
	if err == nil || snapshot != nil {
		t.Fatal("cancelled traversal authorized a prefix")
	}
}

func TestPerAppLegacySummaryNeverSelectsOptInCache(t *testing.T) {
	home, cache := perAppFixture(t, "Library/Application Support/Code/CachedExtensionVSIXs")
	scan, err := scanCleanable(home, idleProcesses)
	if err != nil {
		t.Fatal(err)
	}
	found := false
	for _, item := range scan.Items {
		if item.Path == cache {
			found = true
			if item.Selected || item.Risk != "warning" || item.Eligibility != "ready" {
				t.Fatalf("bad opt-in item: %+v", item)
			}
		}
	}
	if !found {
		t.Fatal("missing optional extension cache")
	}
	for _, category := range scan.Categories {
		if category.Selected {
			for _, path := range category.Paths {
				if path == cache {
					t.Fatal("legacy safe category silently opted into a warning item")
				}
			}
		}
	}
}

func TestPerAppActivityIsRecheckedDuringLongRemoval(t *testing.T) {
	home, cache := perAppFixture(t, "Library/Caches/long-review")
	for i := 0; i < 300; i++ {
		if err := os.WriteFile(filepath.Join(cache, fmt.Sprintf("item-%03d", i)), []byte("cache"), 0600); err != nil {
			t.Fatal(err)
		}
	}
	snapshot, err := safety.SnapshotPath(cache)
	if err != nil {
		t.Fatal(err)
	}
	root, err := os.OpenRoot(home)
	if err != nil {
		t.Fatal(err)
	}
	defer root.Close()
	calls := 0
	err = safety.RemoveReviewed(root, home, snapshot, func() error {
		calls++
		if calls >= 3 {
			return fmt.Errorf("application started")
		}
		return nil
	})
	if err == nil {
		t.Fatal("activity was not checked during removal")
	}
	remaining, err := os.ReadDir(cache)
	if err != nil || len(remaining) == 0 || len(remaining) >= 301 {
		t.Fatal("removal did not stop after a reviewed prefix")
	}
}

func TestPerAppMultilineProcessArgumentsDoNotHideIdleApps(t *testing.T) {
	home, _ := perAppFixture(t, "Library/Application Support/Slack/Cache")
	reader := func(context.Context) ([]byte, error) {
		return []byte("1 /sbin/launchd\n54321 /bin/sh -c echo\nprintf continuation\n"), nil
	}
	env := newCleanupEnvironment(context.Background(), home, reader)
	if state := env.ownerState(context.Background(), application{"com.tinyspeck.slackmacgap", "Slack", []string{"Slack"}}); state != "idle" {
		t.Fatalf("multiline unrelated args turned idle into %s", state)
	}
}

func TestPerAppFlatRunningBundleDoesNotHideOtherIdleApps(t *testing.T) {
	home, _ := perAppFixture(t, "Library/Application Support/Slack/Cache")
	root := filepath.Join(home, "Downloads", "Renamed.app")
	if err := os.MkdirAll(root, 0700); err != nil {
		t.Fatal(err)
	}
	plist := `<?xml version="1.0"?><plist><dict><key>CFBundleIdentifier</key><string>org.atbaudit.flat</string></dict></plist>`
	if err := os.WriteFile(filepath.Join(root, "Info.plist"), []byte(plist), 0600); err != nil {
		t.Fatal(err)
	}
	reader := func(context.Context) ([]byte, error) {
		return []byte("1 /sbin/launchd\n54321 " + root + "/FlatExecutable\n"), nil
	}
	env := newCleanupEnvironment(context.Background(), home, reader)
	if state := env.ownerState(context.Background(), application{"com.tinyspeck.slackmacgap", "Slack", []string{"Slack"}}); state != "idle" {
		t.Fatalf("unrelated flat bundle turned idle into %s", state)
	}
	if state := env.ownerState(context.Background(), application{"org.atbaudit.flat", "Original Name", []string{"Original Name"}}); state != "running" {
		t.Fatalf("renamed flat bundle was %s", state)
	}
}
