package uninstall

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"testing"

	"github.com/aitobox/atbcmder/mole-bridge/internal/safety"
)

func TestReviewUninstallInventoryDepthLimitPreservesSharedData(t *testing.T) {
	skipUnlessMacOS(t)
	home, err := filepath.EvalSymlinks(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	apps := filepath.Join(home, "Applications")
	makeApp := func(relative, name string) string {
		path := filepath.Join(apps, relative)
		if err := os.MkdirAll(filepath.Join(path, "Contents"), 0700); err != nil {
			t.Fatal(err)
		}
		plist := fmt.Sprintf(`<?xml version="1.0"?><plist version="1.0"><dict><key>CFBundleName</key><string>%s</string><key>CFBundleIdentifier</key><string>org.atbreview.app</string></dict></plist>`, name)
		if err := os.WriteFile(filepath.Join(path, "Contents/Info.plist"), []byte(plist), 0600); err != nil {
			t.Fatal(err)
		}
		return path
	}
	app := makeApp("Audit.app", "Audit")
	sibling := makeApp("Group/Deep/Audit Copy.app", "Audit Copy")
	cache := filepath.Join(home, "Library/Caches/org.atbreview.app")
	if err := os.MkdirAll(cache, 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(cache, "shared"), []byte("keep"), 0600); err != nil {
		t.Fatal(err)
	}
	installed, complete := inventory([]string{apps})
	if !complete || len(installed) != 2 {
		t.Fatalf("small nested inventory must find both applications completely: apps=%d complete=%v", len(installed), complete)
	}
	preview, err := PreviewUninstallWithHome(app, home, []string{apps})
	if err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(sibling); err != nil {
		t.Fatal(err)
	}
	for _, remnant := range preview.Remnants {
		if remnant.Path == cache && remnant.Selected {
			t.Fatal("depth-limited inventory treated itself as complete and selected live sibling cache")
		}
	}
}

func TestReviewUninstallPlanBindsRemnantPathToSnapshot(t *testing.T) {
	skipUnlessMacOS(t)
	home, err := filepath.EvalSymlinks(t.TempDir())
	if err != nil { t.Fatal(err) }
	app := filepath.Join(home, "Applications/Audit.app")
	if err := os.MkdirAll(filepath.Join(app, "Contents"), 0700); err != nil { t.Fatal(err) }
	plist := `<plist><dict><key>CFBundleName</key><string>Audit</string><key>CFBundleIdentifier</key><string>org.atbreview.app</string></dict></plist>`
	if err := os.WriteFile(filepath.Join(app, "Contents/Info.plist"), []byte(plist), 0600); err != nil { t.Fatal(err) }
	cache := filepath.Join(home, "Library/Caches/org.atbreview.app")
	if err := os.MkdirAll(cache, 0700); err != nil { t.Fatal(err) }
	if err := os.WriteFile(filepath.Join(cache, "temporary"), []byte("cache"), 0600); err != nil { t.Fatal(err) }
	personal := filepath.Join(home, "Documents/precious")
	if err := os.MkdirAll(filepath.Dir(personal), 0700); err != nil { t.Fatal(err) }
	if err := os.WriteFile(personal, []byte("keep"), 0600); err != nil { t.Fatal(err) }
	preview, err := PreviewUninstallWithHome(app, home, []string{filepath.Join(home, "Applications")})
	if err != nil { t.Fatal(err) }
	file := filepath.Join(home, ".cache/atbsys/uninstall-plans", preview.PlanID+".json")
	data, err := os.ReadFile(file)
	if err != nil { t.Fatal(err) }
	var plan reviewedPlan
	if err := json.Unmarshal(data, &plan); err != nil { t.Fatal(err) }
	other, err := safety.SnapshotPath(personal)
	if err != nil { t.Fatal(err) }
	plan.Remnants[cache] = other
	data, err = json.Marshal(plan)
	if err != nil { t.Fatal(err) }
	if err := os.WriteFile(file, data, 0600); err != nil { t.Fatal(err) }
	result, err := ExecuteUninstallPlanWithHome(preview.PlanID, home, []string{filepath.Join(home, "Applications")}, true, false)
	if _, err := os.Stat(personal); err != nil { t.Fatalf("plan deleted a different remnant snapshot: %v", err) }
	if err == nil && result.Success { t.Fatal("mismatched remnant snapshot must be refused") }
}

func TestReviewUninstallPlanRemovesReviewedCacheAfterTrash(t *testing.T) {
	skipUnlessMacOS(t)
	home, err := filepath.EvalSymlinks(t.TempDir())
	if err != nil { t.Fatal(err) }
	apps := filepath.Join(home, "Applications")
	app := filepath.Join(apps, "Audit.app")
	if err := os.MkdirAll(filepath.Join(app, "Contents"), 0700); err != nil { t.Fatal(err) }
	plist := `<plist><dict><key>CFBundleName</key><string>Audit</string><key>CFBundleIdentifier</key><string>org.atbreview.app</string></dict></plist>`
	if err := os.WriteFile(filepath.Join(app, "Contents/Info.plist"), []byte(plist), 0600); err != nil { t.Fatal(err) }
	cache := filepath.Join(home, "Library/Caches/org.atbreview.app")
	if err := os.MkdirAll(cache, 0700); err != nil { t.Fatal(err) }
	if err := os.WriteFile(filepath.Join(cache, "temporary"), []byte("cache"), 0600); err != nil { t.Fatal(err) }
	preview, err := PreviewUninstallWithHome(app, home, []string{apps})
	if err != nil { t.Fatal(err) }
	if len(preview.Remnants) != 1 || !preview.Remnants[0].Selected { t.Fatal("isolated complete inventory must select disposable cache") }
	if err := os.Rename(app, filepath.Join(home, "Trash.app")); err != nil { t.Fatal(err) }
	unreviewed := filepath.Join(home, "Library/Logs/org.atbreview.app/new")
	if err := os.MkdirAll(filepath.Dir(unreviewed), 0700); err != nil { t.Fatal(err) }
	if err := os.WriteFile(unreviewed, []byte("keep"), 0600); err != nil { t.Fatal(err) }
	result, err := ExecuteUninstallPlanWithHome(preview.PlanID, home, []string{apps}, true, false)
	if err != nil || !result.Success { t.Fatalf("reviewed leftovers failed after Trash: result=%+v err=%v", result, err) }
	if _, err := os.Stat(cache); !os.IsNotExist(err) { t.Fatalf("reviewed cache was retained: %v", err) }
	if _, err := os.Stat(unreviewed); err != nil { t.Fatalf("unreviewed log was removed: %v", err) }
}
