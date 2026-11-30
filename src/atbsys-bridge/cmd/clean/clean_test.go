package clean

import (
	"context"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/aitobox/atbcmder/mole-bridge/internal/safety"
)

func TestScanCleanableWithHome(t *testing.T) {
	tempHome := t.TempDir()

	// 1. Create mock caches
	cacheDir := filepath.Join(tempHome, "Library", "Caches", "test_app")
	if err := os.MkdirAll(cacheDir, 0755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(cacheDir, "cache.dat"), []byte("1234567890"), 0644); err != nil {
		t.Fatal(err)
	}

	// 1b. Create mock pip cache under Library/Caches (should be excluded from user_caches)
	pipCacheDir := filepath.Join(tempHome, "Library", "Caches", "pip")
	if err := os.MkdirAll(pipCacheDir, 0755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(pipCacheDir, "wheel.whl"), []byte("pip package"), 0644); err != nil {
		t.Fatal(err)
	}

	// 2. Create mock trash
	trashDir := filepath.Join(tempHome, ".Trash")
	if err := os.MkdirAll(trashDir, 0755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(trashDir, "deleted.txt"), []byte("hello trash"), 0644); err != nil {
		t.Fatal(err)
	}

	// 3. Create mock dev artifacts
	devDir := filepath.Join(tempHome, ".cargo", "registry", "cache")
	if err := os.MkdirAll(devDir, 0755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(devDir, "crate.crate"), []byte("mock crate content"), 0644); err != nil {
		t.Fatal(err)
	}

	// 4. Create mock homebrew, cocoapods, docker
	hbDir := filepath.Join(tempHome, "Library", "Caches", "Homebrew", "downloads")
	os.MkdirAll(hbDir, 0755)
	os.WriteFile(filepath.Join(hbDir, "bottle.tar.gz"), []byte("homebrew bottle"), 0644)

	cpDir := filepath.Join(tempHome, "Library", "Caches", "CocoaPods")
	os.MkdirAll(cpDir, 0755)
	os.WriteFile(filepath.Join(cpDir, "pod.zip"), []byte("cocoapods pod"), 0644)

	dkDir := filepath.Join(tempHome, "Library", "Caches", "com.docker.docker")
	os.MkdirAll(dkDir, 0755)
	os.WriteFile(filepath.Join(dkDir, "docker.cache"), []byte("docker cache data"), 0644)

	// Classification is independent of the host's lsof timing, permissions or
	// background indexers. Real probe behavior is covered separately below.
	probeCalls := 0
	res, err := scanCleanableWithProbe(tempHome, func(context.Context) ([]byte, error) {
		return []byte("1 /sbin/launchd\n"), nil
	}, func(string, bool) string {
		probeCalls++
		return "idle"
	})
	if err != nil {
		t.Fatalf("ScanCleanableWithHome failed: %v", err)
	}

	if res.Type != "clean_scan" {
		t.Errorf("expected type clean_scan, got %s", res.Type)
	}
	if probeCalls == 0 {
		t.Fatal("scan did not inspect open handles")
	}

	if len(res.Categories) != 8 {
		t.Errorf("expected 8 categories, got %d", len(res.Categories))
	}

	// Check caches category
	var foundCache, foundTrash, foundDev, foundHB, foundCP, foundDK bool
	for _, c := range res.Categories {
		switch c.ID {
		case "homebrew_cache":
			if c.SizeBytes > 0 && len(c.Paths) > 0 {
				foundHB = true
			}
			if !c.Selected {
				t.Errorf("expected homebrew_cache to be selected by default")
			}
		case "cocoapods_cache":
			if c.SizeBytes > 0 && len(c.Paths) > 0 {
				foundCP = true
			}
			if !c.Selected {
				t.Errorf("expected cocoapods_cache to be selected by default")
			}
		case "docker_cache":
			if c.SizeBytes > 0 && len(c.Paths) > 0 {
				foundDK = true
			}
			if c.Risk != "warning" {
				t.Errorf("expected docker_cache risk to be warning, got %s", c.Risk)
			}
			if c.Selected {
				t.Errorf("expected docker_cache to be unselected by default")
			}
		case "user_caches":
			if c.SizeBytes > 0 && len(c.Paths) > 0 {
				foundCache = true
			}
			for _, p := range c.Paths {
				if filepath.Base(p) == "pip" || filepath.Base(p) == "Homebrew" || filepath.Base(p) == "CocoaPods" || filepath.Base(p) == "com.docker.docker" {
					t.Errorf("expected %s to be excluded from user_caches", p)
				}
			}
			if !c.Selected {
				t.Errorf("expected user_caches to be selected by default")
			}
		case "trash":
			if c.SizeBytes > 0 && len(c.Paths) > 0 {
				foundTrash = true
			}
		case "dev_artifacts":
			if c.SizeBytes > 0 && len(c.Paths) > 0 {
				foundDev = true
			}
			var foundPipInDev bool
			for _, p := range c.Paths {
				if filepath.Base(p) == "pip" {
					foundPipInDev = true
				}
			}
			if !foundPipInDev {
				t.Errorf("expected pip cache to be tracked under dev_artifacts")
			}
			if c.Risk != "warning" {
				t.Errorf("expected dev_artifacts risk to be warning, got %s", c.Risk)
			}
			if c.Selected {
				t.Errorf("expected dev_artifacts to be unselected by default")
			}
		}
	}

	if !foundCache {
		t.Errorf("user_caches not detected properly: categories=%+v items=%+v", res.Categories, res.Items)
	}
	if !foundTrash {
		t.Errorf("trash not detected properly")
	}
	if !foundDev {
		t.Errorf("dev_artifacts not detected properly")
	}
	if !foundHB {
		t.Errorf("homebrew_cache not detected properly")
	}
	if !foundCP {
		t.Errorf("cocoapods_cache not detected properly")
	}
	if !foundDK {
		t.Errorf("docker_cache not detected properly")
	}
}

func TestScanCleanableRetainsUncertainOrActiveHandles(t *testing.T) {
	for _, state := range []string{"unknown", "active"} {
		t.Run(state, func(t *testing.T) {
			home, err := filepath.EvalSymlinks(t.TempDir())
			if err != nil {
				t.Fatal(err)
			}
			cache := filepath.Join(home, "Library", "Caches", "test_app")
			if err := os.MkdirAll(cache, 0700); err != nil {
				t.Fatal(err)
			}
			if err := os.WriteFile(filepath.Join(cache, "cache.dat"), []byte("disposable"), 0600); err != nil {
				t.Fatal(err)
			}
			res, err := scanCleanableWithProbe(home, func(context.Context) ([]byte, error) {
				return []byte("1 /sbin/launchd\n"), nil
			}, func(string, bool) string { return state })
			if err != nil {
				t.Fatal(err)
			}
			if len(res.Items) != 1 || res.Items[0].Path != cache || res.Items[0].Eligibility != "kept" || res.Items[0].Selected {
				t.Fatalf("%s handles were authorized: %+v", state, res.Items)
			}
			plan, err := loadPlan(home, home, res.PlanID)
			if err != nil {
				t.Fatal(err)
			}
			if plan.Candidates[cache] != nil {
				t.Fatalf("%s handles entered executable plan", state)
			}
		})
	}
}

func TestScanCleanableWithHomeRetainsOpenFile(t *testing.T) {
	home, err := filepath.EvalSymlinks(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	cache := filepath.Join(home, "Library", "Caches", "test_app")
	if err := os.MkdirAll(cache, 0700); err != nil {
		t.Fatal(err)
	}
	file, err := os.Create(filepath.Join(cache, "cache.dat"))
	if err != nil {
		t.Fatal(err)
	}
	defer file.Close()
	if _, err := file.WriteString("open cache must be kept"); err != nil {
		t.Fatal(err)
	}
	res, err := ScanCleanableWithHome(home)
	if err != nil {
		t.Fatal(err)
	}
	if len(res.Items) != 1 || res.Items[0].Eligibility != "kept" || res.Items[0].Selected {
		t.Fatalf("public scan ignored its real open-handle probe: %+v", res.Items)
	}
	plan, err := loadPlan(home, home, res.PlanID)
	if err != nil {
		t.Fatal(err)
	}
	if plan.Candidates[cache] != nil {
		t.Fatal("open file entered the executable plan")
	}
}

func TestExecuteClean(t *testing.T) {
	tempDir := t.TempDir()
	root := filepath.Join(tempDir, "Library", "Caches")
	_ = os.MkdirAll(root, 0755)
	f1 := filepath.Join(root, "file1.log")
	d2 := filepath.Join(root, "folder2")
	_ = os.WriteFile(f1, []byte("data"), 0644)
	_ = os.MkdirAll(d2, 0755)
	_ = os.WriteFile(filepath.Join(d2, "sub.txt"), []byte("subdata"), 0644)

	res, err := ExecuteCleanWithHome([]string{f1, d2}, tempDir, false)
	if err != nil {
		t.Fatalf("ExecuteClean failed: %v", err)
	}

	if res.FreedBytes != 11 { // 4 + 7 bytes
		t.Errorf("expected 11 freed bytes, got %d", res.FreedBytes)
	}

	if _, err := os.Stat(f1); !os.IsNotExist(err) {
		t.Errorf("expected file1.log to be removed")
	}
	if _, err := os.Stat(d2); !os.IsNotExist(err) {
		t.Errorf("expected folder2 to be removed")
	}
}

func TestExecuteCleanGuardsHomeDir(t *testing.T) {
	home, err := os.UserHomeDir()
	if err != nil || home == "" {
		return
	}

	// Passing user home dir or root should be ignored and never deleted
	res, err := ExecuteClean([]string{home, "/", "."}, false)
	if err != nil {
		t.Fatalf("ExecuteClean error: %v", err)
	}
	if res.FreedBytes != 0 {
		t.Errorf("expected 0 freed bytes when home/root passed, got %d", res.FreedBytes)
	}
	if _, err := os.Stat(home); os.IsNotExist(err) {
		t.Fatalf("CRITICAL: home directory was deleted!")
	}
}

func TestOwnerStateWithRunningAppsEnv(t *testing.T) {
	tempHome := t.TempDir()
	t.Setenv("ATBSYS_RUNNING_APPS", "com.apple.dt.Xcode,Xcode,com.tencent.xinWeChat.WeChatAppEx")

	env := newCleanupEnvironment(context.Background(), tempHome, nil)
	if env.runningApps == nil {
		t.Fatal("expected env.runningApps to be populated from ATBSYS_RUNNING_APPS")
	}

	// 1. Exact match on app.ID / app.Name / Bundles
	xcode := application{ID: "com.apple.dt.Xcode", Name: "Xcode", Bundles: []string{"Xcode"}}
	if state := env.ownerState(context.Background(), xcode); state != "running" {
		t.Errorf("expected Xcode to be running, got %s", state)
	}

	// 2. Prefix match on helper process (com.tencent.xinWeChat.WeChatAppEx matches prefix com.tencent.xinWeChat.)
	wechat := application{ID: "com.tencent.xinWeChat", Name: "WeChat", Bundles: []string{"WeChat"}}
	if state := env.ownerState(context.Background(), wechat); state != "running" {
		t.Errorf("expected WeChat to be running via helper prefix, got %s", state)
	}

	// 3. App not in ATBSYS_RUNNING_APPS should be idle
	chrome := application{ID: "com.google.Chrome", Name: "Google Chrome", Bundles: []string{"Google Chrome"}}
	if state := env.ownerState(context.Background(), chrome); state != "idle" {
		t.Errorf("expected Chrome to be idle, got %s", state)
	}
}

func TestScanCleanableSandboxNoSUID(t *testing.T) {
	tempHome := t.TempDir()
	t.Setenv("APP_SANDBOX_CONTAINER_ID", "com.aitobox.atbcmder")
	t.Setenv("ATBSYS_RUNNING_APPS", "com.tencent.xinWeChat,WeChat")

	// Create mock cache for Xcode (idle)
	xcodeCache := filepath.Join(tempHome, "Library", "Caches", "com.apple.dt.Xcode")
	if err := os.MkdirAll(xcodeCache, 0755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(xcodeCache, "build.cache"), []byte(strings.Repeat("X", 100)), 0644); err != nil {
		t.Fatal(err)
	}

	// Create mock cache for WeChat (running)
	wechatCache := filepath.Join(tempHome, "Library", "Caches", "com.tencent.xinWeChat")
	if err := os.MkdirAll(wechatCache, 0755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(wechatCache, "session.cache"), []byte(strings.Repeat("W", 200)), 0644); err != nil {
		t.Fatal(err)
	}

	res, err := scanCleanableWithProbe(tempHome, nil, func(string, bool) string {
		return "idle"
	})
	if err != nil {
		t.Fatalf("scanCleanableWithProbe failed: %v", err)
	}

	if res.ScanStatus != "complete" {
		t.Errorf("expected ScanStatus complete, got %s", res.ScanStatus)
	}

	var foundXcode, foundWeChat bool
	for _, item := range res.Items {
		if strings.Contains(item.Path, "com.apple.dt.Xcode") {
			foundXcode = true
			if !item.SizeKnown {
				t.Errorf("expected Xcode item.SizeKnown to be true, got false")
			}
			if item.SizeBytes != 100 {
				t.Errorf("expected Xcode item.SizeBytes to be 100, got %d", item.SizeBytes)
			}
			if item.Eligibility != "ready" {
				t.Errorf("expected Xcode item.Eligibility to be ready, got %s", item.Eligibility)
			}
		}
		if strings.Contains(item.Path, "com.tencent.xinWeChat") {
			foundWeChat = true
			if item.ReasonCode != "app_running" {
				t.Errorf("expected WeChat item.ReasonCode to be app_running, got %s", item.ReasonCode)
			}
			if item.Eligibility != "kept" {
				t.Errorf("expected WeChat item.Eligibility to be kept, got %s", item.Eligibility)
			}
		}
	}
	if !foundXcode {
		t.Error("expected to find Xcode clean item")
	}
	if !foundWeChat {
		t.Error("expected to find WeChat clean item")
	}
}

func TestApplicationCandidatesUnreadableWildcardParent(t *testing.T) {
	tempHome := t.TempDir()

	// Create an unreadable directory simulating sandbox / TCC restriction on Microsoft Edge parent dir
	edgeDir := filepath.Join(tempHome, "Library", "Application Support", "Microsoft Edge")
	if err := os.MkdirAll(edgeDir, 0755); err != nil {
		t.Fatal(err)
	}
	if err := os.Chmod(edgeDir, 0000); err != nil {
		t.Skip("chmod 0000 not supported in current environment")
	}
	defer os.Chmod(edgeDir, 0755)

	candidates := applicationCandidates(tempHome)
	for _, c := range candidates {
		if c.Path == edgeDir && c.Issue == "unavailable" {
			t.Fatalf("applicationCandidates should silently skip unreadable wildcard parent, but returned: %+v", c)
		}
	}
}

func TestPerAppUnreadableBundleDoesNotHideOtherIdleApps(t *testing.T) {
	home := t.TempDir()
	dummy := filepath.Join(home, "Dummy.app")
	os.MkdirAll(dummy, 0755) // Directory without Info.plist!
	reader := func(context.Context) ([]byte, error) {
		return []byte("1 /sbin/launchd\n54321 " + dummy + "/executable\n"), nil
	}
	env := newCleanupEnvironment(context.Background(), home, reader)
	state := env.ownerState(context.Background(), application{"com.tinyspeck.slackmacgap", "Slack", []string{"Slack"}})
	if state != "idle" {
		t.Fatalf("expected idle, got %s", state)
	}
}

func idleProcessReader(context.Context) ([]byte, error) {
	return []byte("1 /sbin/launchd\n"), nil
}

func TestKeptItemSizesAndReasons(t *testing.T) {
	t.Run("contains_database_measures_size_and_stays_kept", func(t *testing.T) {
		home, err := filepath.EvalSymlinks(t.TempDir())
		if err != nil {
			t.Fatal(err)
		}
		cache := filepath.Join(home, "Library", "Caches", "org.atbtest.db")
		if err := os.MkdirAll(cache, 0755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(filepath.Join(cache, "payload.bin"), []byte(strings.Repeat("A", 512)), 0644); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(filepath.Join(cache, "Cache.db"), []byte("SQLite format 3\x00"), 0644); err != nil {
			t.Fatal(err)
		}
		res, err := scanCleanableWithProbe(home, idleProcessReader, func(string, bool) string { return "idle" })
		if err != nil {
			t.Fatal(err)
		}
		if len(res.Items) != 1 {
			t.Fatalf("expected 1 item, got %d: %+v", len(res.Items), res.Items)
		}
		item := res.Items[0]
		if item.Eligibility != "kept" || item.Selected || item.ReasonCode != "contains_database" {
			t.Fatalf("unexpected item state: %+v", item)
		}
		if !item.SizeKnown || item.SizeBytes <= 0 || item.SizeApproximate {
			t.Fatalf("expected exact known size > 0, got %+v", item)
		}
		if len(item.Allocations) != 0 {
			t.Fatalf("expected kept item Allocations empty, got %+v", item.Allocations)
		}
		if res.TotalBytes != 0 {
			t.Fatalf("expected TotalBytes=0 when all items kept, got %d", res.TotalBytes)
		}
		plan, err := loadPlan(home, home, res.PlanID)
		if err != nil {
			t.Fatal(err)
		}
		if plan.Candidates[cache] != nil {
			t.Fatalf("kept item entered plan.Candidates")
		}
	})

	t.Run("handle_states_map_to_in_use_and_handle_unknown_with_size", func(t *testing.T) {
		for state, wantReason := range map[string]string{
			"active":  "in_use",
			"unknown": "handle_unknown",
		} {
			t.Run(state, func(t *testing.T) {
				home, err := filepath.EvalSymlinks(t.TempDir())
				if err != nil {
					t.Fatal(err)
				}
				cache := filepath.Join(home, "Library", "Caches", "org.atbtest.handle")
				if err := os.MkdirAll(cache, 0755); err != nil {
					t.Fatal(err)
				}
				if err := os.WriteFile(filepath.Join(cache, "data.bin"), []byte("handle payload"), 0644); err != nil {
					t.Fatal(err)
				}
				res, err := scanCleanableWithProbe(home, idleProcessReader, func(string, bool) string { return state })
				if err != nil {
					t.Fatal(err)
				}
				if len(res.Items) != 1 {
					t.Fatalf("expected 1 item, got %d", len(res.Items))
				}
				item := res.Items[0]
				if item.Eligibility != "kept" || item.ReasonCode != wantReason || !item.SizeKnown || item.SizeBytes <= 0 || item.SizeApproximate {
					t.Fatalf("unexpected item for %s: %+v", state, item)
				}
			})
		}
	})

	t.Run("inner_symlink_measures_dir_without_following_target", func(t *testing.T) {
		home, err := filepath.EvalSymlinks(t.TempDir())
		if err != nil {
			t.Fatal(err)
		}
		bigTarget := filepath.Join(home, "big_outside.bin")
		if err := os.WriteFile(bigTarget, make([]byte, 256*1024), 0644); err != nil {
			t.Fatal(err)
		}
		cache := filepath.Join(home, "Library", "Caches", "org.atbtest.symlink")
		if err := os.MkdirAll(cache, 0755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(filepath.Join(cache, "small.dat"), []byte("12345"), 0644); err != nil {
			t.Fatal(err)
		}
		if err := os.Symlink(bigTarget, filepath.Join(cache, "link_out")); err != nil {
			t.Fatal(err)
		}
		res, err := scanCleanableWithProbe(home, idleProcessReader, func(string, bool) string { return "idle" })
		if err != nil {
			t.Fatal(err)
		}
		if len(res.Items) != 1 {
			t.Fatalf("expected 1 item, got %d", len(res.Items))
		}
		item := res.Items[0]
		if item.Eligibility != "kept" || item.ReasonCode != "contains_symlink" {
			t.Fatalf("expected kept/contains_symlink, got %+v", item)
		}
		if !item.SizeKnown || item.SizeBytes <= 0 || item.SizeBytes >= 256*1024 {
			t.Fatalf("expected known size excluding external symlink target, got %+v", item)
		}
	})

	t.Run("unwritable_subdir_is_not_partial_and_measures_size", func(t *testing.T) {
		home, err := filepath.EvalSymlinks(t.TempDir())
		if err != nil {
			t.Fatal(err)
		}
		cache := filepath.Join(home, "Library", "Caches", "org.atbtest.unwritable")
		sub := filepath.Join(cache, "ro")
		if err := os.MkdirAll(sub, 0755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(filepath.Join(sub, "data.bin"), []byte("readonly"), 0644); err != nil {
			t.Fatal(err)
		}
		if err := os.Chmod(sub, 0555); err != nil {
			t.Skip("chmod 0555 not supported")
		}
		t.Cleanup(func() { _ = os.Chmod(sub, 0755) })

		res, err := scanCleanableWithProbe(home, idleProcessReader, func(string, bool) string { return "idle" })
		if err != nil {
			t.Fatal(err)
		}
		if len(res.Items) != 1 {
			t.Fatalf("expected 1 item, got %d", len(res.Items))
		}
		item := res.Items[0]
		if item.ReasonCode != "unwritable" || !item.SizeKnown || item.SizeBytes <= 0 || item.SizeApproximate {
			t.Fatalf("expected unwritable with exact size, got %+v", item)
		}
		if res.ScanStatus != "complete" {
			t.Fatalf("expected ScanStatus complete for unwritable subdir, got %s", res.ScanStatus)
		}
	})

	t.Run("app_running_with_unreadable_child_sets_size_approximate", func(t *testing.T) {
		home, err := filepath.EvalSymlinks(t.TempDir())
		if err != nil {
			t.Fatal(err)
		}
		appContents := filepath.Join(home, "Applications", "TestRunner.app", "Contents")
		if err := os.MkdirAll(appContents, 0755); err != nil {
			t.Fatal(err)
		}
		plist := `<?xml version="1.0" encoding="UTF-8"?><!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd"><plist version="1.0"><dict><key>CFBundleIdentifier</key><string>org.atbtest.runner</string><key>CFBundleName</key><string>TestRunner</string></dict></plist>`
		if err := os.WriteFile(filepath.Join(appContents, "Info.plist"), []byte(plist), 0644); err != nil {
			t.Fatal(err)
		}
		cache := filepath.Join(home, "Library", "Caches", "org.atbtest.runner")
		blocked := filepath.Join(cache, "locked")
		if err := os.MkdirAll(blocked, 0755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(filepath.Join(cache, "visible.dat"), []byte("visible"), 0644); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(filepath.Join(blocked, "secret.dat"), []byte("secret"), 0644); err != nil {
			t.Fatal(err)
		}
		if err := os.Chmod(blocked, 0000); err != nil {
			t.Skip("chmod 0000 not supported")
		}
		t.Cleanup(func() { _ = os.Chmod(blocked, 0755) })
		t.Setenv("ATBSYS_RUNNING_APPS", "org.atbtest.runner,TestRunner")

		res, err := scanCleanableWithProbe(home, nil, func(string, bool) string { return "idle" })
		if err != nil {
			t.Fatal(err)
		}
		if len(res.Items) != 1 {
			t.Fatalf("expected 1 item, got %d", len(res.Items))
		}
		item := res.Items[0]
		if item.ReasonCode != "app_running" || !item.SizeKnown || !item.SizeApproximate || item.SizeBytes <= 0 {
			t.Fatalf("expected app_running with approximate size > 0, got %+v", item)
		}
	})

	t.Run("measure_kept_item_truncation_marks_approximate", func(t *testing.T) {
		home, err := filepath.EvalSymlinks(t.TempDir())
		if err != nil {
			t.Fatal(err)
		}
		cache := filepath.Join(home, "Library", "Caches", "org.atbtest.big")
		if err := os.MkdirAll(cache, 0755); err != nil {
			t.Fatal(err)
		}
		for i := 0; i < 6; i++ {
			if err := os.WriteFile(filepath.Join(cache, fmt.Sprintf("f%d.bin", i)), []byte("payload"), 0644); err != nil {
				t.Fatal(err)
			}
		}
		prevMax := keptMeasureMaxNodes
		prevTimeout := keptMeasureTimeout
		keptMeasureMaxNodes = 3
		keptMeasureTimeout = time.Second
		t.Cleanup(func() {
			keptMeasureMaxNodes = prevMax
			keptMeasureTimeout = prevTimeout
		})
		item := CleanItem{Path: cache, Allocations: map[string]int64{}}
		measureKeptItem(context.Background(), &item, nil)
		if !item.SizeKnown || !item.SizeApproximate || item.SizeBytes <= 0 {
			t.Fatalf("expected truncated measure to set SizeKnown & SizeApproximate, got %+v", item)
		}
	})
}

func TestCleanupReasonMappings(t *testing.T) {
	cases := []struct {
		err  error
		want string
	}{
		{errors.New("app_running"), "app_running"},
		{errors.New("app_unknown"), "app_unknown"},
		{context.DeadlineExceeded, "scan_incomplete"},
		{errors.New("snapshot traversal limit exceeded"), "too_many_files"},
		{errors.New("target intersects a whitelist exclusion"), "whitelisted"},
		{errors.New("reviewed target changed; rescan required"), "changed"},
		{errors.New("database family retained; idle ownership cannot be established"), "contains_database"},
		{errors.New("SQLite family is protected"), "contains_database"},
		{errors.New("open-handle state is active; keeping target"), "in_use"},
		{errors.New("open-handle state is unknown; keeping target"), "handle_unknown"},
		{errors.New("open-handle probe unavailable"), "handle_unknown"},
		{errors.New("symbolic link refused: /tmp/x"), "contains_symlink"},
		{errors.New("unwritable directory: /tmp/x"), "unwritable"},
		{errors.New("cache entry cannot be inspected: permission denied"), "unavailable"},
		{errors.New("permission denied"), "unavailable"},
		{errors.New("offline media and model storage is protected"), "protected"},
	}
	for _, tc := range cases {
		if got := cleanupReason(tc.err); got != tc.want {
			t.Errorf("cleanupReason(%q) = %q, want %q", tc.err, got, tc.want)
		}
	}
}

func TestApplicationCandidatesSkipsWildcardSymlinkButFlagsFixedLeafSymlink(t *testing.T) {
	tempHome, err := filepath.EvalSymlinks(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	edgeDefaultCache := filepath.Join(tempHome, "Library", "Application Support", "Microsoft Edge", "Default", "Cache")
	if err := os.MkdirAll(edgeDefaultCache, 0755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(edgeDefaultCache, "entry"), []byte("ok"), 0644); err != nil {
		t.Fatal(err)
	}
	singletonLock := filepath.Join(tempHome, "Library", "Application Support", "Microsoft Edge", "SingletonLock")
	if err := os.Symlink("/nonexistent-lock-target", singletonLock); err != nil {
		t.Fatal(err)
	}

	codeParent := filepath.Join(tempHome, "Library", "Application Support", "Code")
	if err := os.MkdirAll(codeParent, 0755); err != nil {
		t.Fatal(err)
	}
	codeCacheSymlink := filepath.Join(codeParent, "Cache")
	if err := os.Symlink("/tmp", codeCacheSymlink); err != nil {
		t.Fatal(err)
	}

	candidates := applicationCandidates(tempHome)
	var sawEdgeCache, sawCodeSymlink bool
	for _, c := range candidates {
		if c.Path == singletonLock {
			t.Fatalf("wildcard symlink %s should be skipped silently, got %+v", singletonLock, c)
		}
		if c.Path == edgeDefaultCache && c.Issue == "" {
			sawEdgeCache = true
		}
		if c.Path == codeCacheSymlink && c.Issue == "contains_symlink" {
			sawCodeSymlink = true
		}
	}
	if !sawEdgeCache {
		t.Errorf("expected to discover %s", edgeDefaultCache)
	}
	if !sawCodeSymlink {
		t.Errorf("expected fixed leaf symlink %s to report contains_symlink", codeCacheSymlink)
	}
}

func TestOpenHandleStateIdleAndActive(t *testing.T) {
	dir, err := filepath.EvalSymlinks(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	t.Setenv("APP_SANDBOX_CONTAINER_ID", "")
	t.Setenv("HOME", dir)

	sample := filepath.Join(dir, "sample.dat")
	if err := os.WriteFile(sample, []byte("data"), 0600); err != nil {
		t.Fatal(err)
	}
	if got := openHandleState(dir, false); got != "idle" {
		t.Fatalf("expected idle for closed directory, got %q", got)
	}

	handle, err := os.Open(sample)
	if err != nil {
		t.Fatal(err)
	}
	defer handle.Close()
	if got := openHandleState(dir, false); got != "active" {
		t.Fatalf("expected active while file handle is open, got %q", got)
	}

	if err := handle.Close(); err != nil {
		t.Fatal(err)
	}
	if got := openHandleState(dir, false); got != "idle" {
		t.Fatalf("expected idle after closing file handle, got %q", got)
	}
}

func TestExecuteCleanPlanReportsMissingPathBeforeIdentityError(t *testing.T) {
	home, err := filepath.EvalSymlinks(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	t.Setenv("ATBSYS_PLAN_HOME", home)

	cache := filepath.Join(home, "Library", "Caches", "Disposable")
	if err := os.MkdirAll(cache, 0755); err != nil {
		t.Fatal(err)
	}
	payload := filepath.Join(cache, "payload")
	if err := os.WriteFile(payload, []byte("cache"), 0600); err != nil {
		t.Fatal(err)
	}

	plan := &cleanPlan{
		Home:       home,
		Created:    time.Now(),
		Version:    2,
		Candidates: map[string]*safety.Snapshot{},
		Rules:      map[string]string{},
		Apps:       map[string]string{},
	}
	planID, err := savePlan(home, plan)
	if err != nil {
		t.Fatal(err)
	}

	result, err := ExecuteCleanPlanWithHome([]string{cache}, home, planID, false)
	if err != nil {
		t.Fatalf("ExecuteCleanPlanWithHome returned error: %v", err)
	}
	if len(result.Errors) != 1 {
		t.Fatalf("expected 1 error, got %v", result.Errors)
	}
	if !strings.Contains(result.Errors[0], "path was not in the reviewed plan") {
		t.Fatalf("expected missing-plan-path error, got %q", result.Errors[0])
	}
	if strings.Contains(result.Errors[0], "reviewed application identity changed") {
		t.Fatalf("unexpected identity-changed error: %q", result.Errors[0])
	}
	if _, err := os.Stat(payload); err != nil {
		t.Fatalf("unreviewed cache payload was removed: %v", err)
	}
}



