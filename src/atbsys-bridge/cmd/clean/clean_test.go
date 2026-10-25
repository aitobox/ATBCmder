package clean

import (
	"context"
	"os"
	"path/filepath"
	"testing"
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
