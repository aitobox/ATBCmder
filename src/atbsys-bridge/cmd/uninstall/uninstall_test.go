package uninstall

import (
	"os"
	"path/filepath"
	"testing"
)

func TestReadAppBundleAndList(t *testing.T) {
	tempDir := t.TempDir()
	appDir := filepath.Join(tempDir, "TestApp.app")
	contentsDir := filepath.Join(appDir, "Contents")
	if err := os.MkdirAll(contentsDir, 0755); err != nil {
		t.Fatalf("failed to create contents dir: %v", err)
	}

	plistContent := `<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
	<key>CFBundleName</key>
	<string>TestApp</string>
	<key>CFBundleDisplayName</key>
	<string>Test App Display</string>
	<key>CFBundleIdentifier</key>
	<string>com.test.app</string>
	<key>CFBundleShortVersionString</key>
	<string>1.2.3</string>
</dict>
</plist>`

	if err := os.WriteFile(filepath.Join(contentsDir, "Info.plist"), []byte(plistContent), 0644); err != nil {
		t.Fatalf("failed to write Info.plist: %v", err)
	}

	// Add dummy binary file to measure size
	if err := os.WriteFile(filepath.Join(contentsDir, "dummy_bin"), make([]byte, 1024), 0644); err != nil {
		t.Fatalf("failed to write dummy bin: %v", err)
	}

	appInfo, err := ReadAppBundle(appDir)
	if err != nil {
		t.Fatalf("ReadAppBundle failed: %v", err)
	}

	if appInfo.Name != "Test App Display" {
		t.Errorf("expected name 'Test App Display', got '%s'", appInfo.Name)
	}
	if appInfo.BundleID != "com.test.app" {
		t.Errorf("expected bundle ID 'com.test.app', got '%s'", appInfo.BundleID)
	}
	if appInfo.Version != "1.2.3" {
		t.Errorf("expected version '1.2.3', got '%s'", appInfo.Version)
	}
	if appInfo.SizeBytes < 1024 {
		t.Errorf("expected size >= 1024, got %d", appInfo.SizeBytes)
	}

	// Test ListAppsWithDirs
	listRes, err := ListAppsWithDirs([]string{tempDir})
	if err != nil {
		t.Fatalf("ListAppsWithDirs failed: %v", err)
	}
	if len(listRes.Apps) != 1 {
		t.Fatalf("expected 1 app, got %d", len(listRes.Apps))
	}
	if listRes.Apps[0].BundleID != "com.test.app" {
		t.Errorf("expected bundle_id com.test.app, got %s", listRes.Apps[0].BundleID)
	}
}

func TestSearchRemnantsAndPreview(t *testing.T) {
	skipUnlessMacOS(t)
	tempHome := t.TempDir()
	appDirs := []string{t.TempDir()}

	// Create fake app in appDirs
	fakeApp := filepath.Join(appDirs[0], "SampleApp.app")
	cDir := filepath.Join(fakeApp, "Contents")
	_ = os.MkdirAll(cDir, 0755)
	_ = os.WriteFile(filepath.Join(cDir, "Info.plist"), []byte(`
		<plist version="1.0"><dict>
		<key>CFBundleName</key><string>SampleApp</string>
		<key>CFBundleIdentifier</key><string>org.sample.app</string>
		<key>CFBundleShortVersionString</key><string>1.0</string>
		</dict></plist>
	`), 0644)
	_ = os.WriteFile(filepath.Join(cDir, "bin"), make([]byte, 2048), 0644)

	// Create remnants in Library
	prefDir := filepath.Join(tempHome, "Library", "Preferences")
	cacheDir := filepath.Join(tempHome, "Library", "Caches", "org.sample.app")
	appSuppDir := filepath.Join(tempHome, "Library", "Application Support", "SampleApp")
	savedStateDir := filepath.Join(tempHome, "Library", "Saved Application State", "org.sample.app.savedState")

	_ = os.MkdirAll(prefDir, 0755)
	_ = os.MkdirAll(cacheDir, 0755)
	_ = os.MkdirAll(appSuppDir, 0755)
	_ = os.MkdirAll(savedStateDir, 0755)

	_ = os.WriteFile(filepath.Join(prefDir, "org.sample.app.plist"), make([]byte, 500), 0644)
	_ = os.WriteFile(filepath.Join(cacheDir, "data.cache"), make([]byte, 1500), 0644)
	_ = os.WriteFile(filepath.Join(appSuppDir, "config.json"), make([]byte, 800), 0644)
	_ = os.WriteFile(filepath.Join(savedStateDir, "state.dat"), make([]byte, 200), 0644)

	preview, err := PreviewUninstallWithHome("org.sample.app", tempHome, appDirs)
	if err != nil {
		t.Fatalf("PreviewUninstallWithHome failed: %v", err)
	}

	if preview.App.Name != "SampleApp" {
		t.Errorf("expected app name SampleApp, got %s", preview.App.Name)
	}
	if len(preview.Remnants) < 4 {
		t.Fatalf("expected at least 4 remnants, got %d", len(preview.Remnants))
	}
	if preview.TotalBytes < 5000 {
		t.Errorf("expected total bytes >= 5000, got %d", preview.TotalBytes)
	}
}

func TestExecuteUninstallRemnantsOnly(t *testing.T) {
	skipUnlessMacOS(t)
	tempHome := t.TempDir()
	appDirs := []string{t.TempDir()}

	fakeApp := filepath.Join(appDirs[0], "OrphanApp.app")
	cDir := filepath.Join(fakeApp, "Contents")
	_ = os.MkdirAll(cDir, 0755)
	_ = os.WriteFile(filepath.Join(cDir, "Info.plist"), []byte(`
		<plist version="1.0"><dict>
		<key>CFBundleName</key><string>OrphanApp</string>
		<key>CFBundleIdentifier</key><string>com.orphan.app</string>
		</dict></plist>
	`), 0644)

	cacheDir := filepath.Join(tempHome, "Library", "Caches", "com.orphan.app")
	_ = os.MkdirAll(cacheDir, 0755)
	_ = os.WriteFile(filepath.Join(cacheDir, "cached_file"), []byte("remnant"), 0644)

	// Execute with remnantsOnly = true
	res, err := ExecuteUninstallWithHome("com.orphan.app", tempHome, appDirs, true, false)
	if err != nil {
		t.Fatalf("ExecuteUninstallWithHome remnantsOnly failed: %v", err)
	}
	if !res.Success {
		t.Errorf("expected success true, got false")
	}

	// Verify remnants deleted
	if _, err := os.Stat(cacheDir); !os.IsNotExist(err) {
		t.Errorf("expected cacheDir to be removed")
	}

	// Verify app bundle still exists
	if _, err := os.Stat(fakeApp); err != nil {
		t.Errorf("expected app bundle to remain intact when remnantsOnly=true")
	}
}

func TestExecuteUninstallFull(t *testing.T) {
	skipUnlessMacOS(t)
	tempHome := t.TempDir()
	appDirs := []string{t.TempDir()}

	fakeApp := filepath.Join(appDirs[0], "CleanMe.app")
	cDir := filepath.Join(fakeApp, "Contents")
	_ = os.MkdirAll(cDir, 0755)
	_ = os.WriteFile(filepath.Join(cDir, "Info.plist"), []byte(`
		<plist version="1.0"><dict>
		<key>CFBundleName</key><string>CleanMe</string>
		<key>CFBundleIdentifier</key><string>com.clean.me</string>
		</dict></plist>
	`), 0644)

	cacheDir := filepath.Join(tempHome, "Library", "Caches", "com.clean.me")
	_ = os.MkdirAll(cacheDir, 0755)

	res, err := ExecuteUninstallWithHome("com.clean.me", tempHome, appDirs, false, false)
	if err != nil {
		t.Fatalf("ExecuteUninstallWithHome full failed: %v", err)
	}
	if !res.Success {
		t.Errorf("expected success true")
	}

	// Verify both app and cache deleted
	if _, err := os.Stat(fakeApp); !os.IsNotExist(err) {
		t.Errorf("expected app bundle to be removed")
	}
	if _, err := os.Stat(cacheDir); !os.IsNotExist(err) {
		t.Errorf("expected cache dir to be removed")
	}
}

func TestSystemAppProtection(t *testing.T) {
	sysApp := AppInfo{
		Name:     "Safari",
		BundleID: "com.apple.Safari",
		Path:     "/System/Applications/Safari.app",
	}
	if !IsSystemApp(sysApp) {
		t.Errorf("expected Safari to be identified as system app")
	}

	// Attempt execute on system app should be blocked
	res, err := ExecuteUninstallWithHome("/System/Applications/Safari.app", "/tmp/fake_home", []string{"/System/Applications"}, false, false)
	if err == nil {
		t.Errorf("expected error executing uninstall on system app")
	}
	if res != nil && res.Success {
		t.Errorf("expected success to be false for system app")
	}
}
