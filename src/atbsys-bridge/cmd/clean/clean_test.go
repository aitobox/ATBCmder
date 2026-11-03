package clean

import (
	"context"
	"os"
	"path/filepath"
	"strings"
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



