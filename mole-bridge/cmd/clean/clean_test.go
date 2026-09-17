package clean

import (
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

	res, err := ScanCleanableWithHome(tempHome)
	if err != nil {
		t.Fatalf("ScanCleanableWithHome failed: %v", err)
	}

	if res.Type != "clean_scan" {
		t.Errorf("expected type clean_scan, got %s", res.Type)
	}

	if len(res.Categories) != 5 {
		t.Errorf("expected 5 categories, got %d", len(res.Categories))
	}

	// Check caches category
	var foundCache, foundTrash, foundDev bool
	for _, c := range res.Categories {
		switch c.ID {
		case "user_caches":
			if c.SizeBytes > 0 && len(c.Paths) > 0 {
				foundCache = true
			}
			for _, p := range c.Paths {
				if filepath.Base(p) == "pip" {
					t.Errorf("expected pip cache to be excluded from user_caches, found %s", p)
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
		t.Errorf("user_caches not detected properly")
	}
	if !foundTrash {
		t.Errorf("trash not detected properly")
	}
	if !foundDev {
		t.Errorf("dev_artifacts not detected properly")
	}
}

func TestExecuteClean(t *testing.T) {
	tempDir := t.TempDir()
	f1 := filepath.Join(tempDir, "file1.log")
	d2 := filepath.Join(tempDir, "folder2")
	_ = os.WriteFile(f1, []byte("data"), 0644)
	_ = os.MkdirAll(d2, 0755)
	_ = os.WriteFile(filepath.Join(d2, "sub.txt"), []byte("subdata"), 0644)

	res, err := ExecuteClean([]string{f1, d2}, false)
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
