package status

// These tests drive the macOS probe collectors (sysctl, vm_stat, pmset, ...),
// which only exist in the darwin build. The file name limits them to darwin.

import (
	"context"
	"encoding/json"
	"errors"
	"strings"
	"sync"
	"testing"
	"time"
)

func TestAuditSnapshotReturnsPartialAndCachesStaticProbes(t *testing.T) {
	var mu sync.Mutex
	calls := map[string]int{}
	runner := func(ctx context.Context, path string, args ...string) ([]byte, error) {
		key := strings.TrimSpace(path + " " + strings.Join(args, " "))
		mu.Lock()
		calls[key]++
		mu.Unlock()
		switch key {
		case "/usr/sbin/sysctl -n machdep.cpu.brand_string":
			return []byte("Apple M1"), nil
		case "/usr/sbin/sysctl -n hw.memsize":
			return []byte("17179869184"), nil
		case "/usr/bin/vm_stat":
			return []byte("Mach Virtual Memory Statistics: (page size of 16384 bytes)\nPages active: 65536.\nPages wired down: 65536.\nPages occupied by compressor: 0.\n"), nil
		case "/usr/sbin/sysctl -n kern.memorystatus_vm_pressure_level":
			return []byte("1"), nil
		case "/bin/ps -arcwwwxo pid,%cpu,rss,comm":
			return []byte("PID %CPU RSS COMM\n42 12.5 1024 /Applications/My App\n"), nil
		case "/bin/df -k":
			return []byte("Filesystem 1024-blocks Used Available Capacity iused ifree %iused Mounted on\n/dev/disk 104857600 20971520 31457280 40% 1 1 1% /\n"), nil
		case "/sbin/route -n get default":
			return []byte("interface: utun4\n"), nil
		case "/usr/sbin/netstat -ib -n":
			return []byte(netHeader + "utun4 1380 <Link#20> 0 0 0 1 0 500 0\n"), nil
		case "/usr/sbin/ioreg -r -d 1 -c IOAccelerator":
			return []byte(`"model" = "Apple M1 GPU"`), nil
		case "/usr/bin/pmset -g batt":
			<-ctx.Done()
			return nil, ctx.Err()
		}
		return nil, errors.New("unexpected probe: " + key)
	}
	c := newCollector(runner)
	started := time.Now()
	snap := c.snapshot(context.Background())
	if time.Since(started) > 1200*time.Millisecond {
		t.Fatal("hung battery stalled first frame")
	}
	if !snap.CPU.Available || !snap.Memory.Available || snap.Memory.TotalGB != 16 || len(snap.TopProcesses) != 1 || snap.Battery != nil || len(snap.Disk) != 1 {
		t.Fatalf("healthy partial metrics dropped: %+v", snap)
	}
	_ = c.snapshot(context.Background())
	mu.Lock()
	defer mu.Unlock()
	if calls["/usr/sbin/sysctl -n machdep.cpu.brand_string"] != 1 || calls["/usr/sbin/sysctl -n hw.memsize"] != 1 {
		t.Fatalf("static probes repeated: %+v", calls)
	}
}

func TestAuditFailedMetricsExposeAvailability(t *testing.T) {
	c := newCollector(func(context.Context, string, ...string) ([]byte, error) { return nil, errors.New("denied") })
	snap := c.snapshot(context.Background())
	if snap.Memory.Available || snap.Memory.Pressure != "unknown" || snap.Network.Available || snap.GPU != nil || snap.Battery != nil {
		t.Fatalf("failed probes fabricated readings: %+v", snap)
	}
	data, err := json.Marshal(snap)
	if err != nil {
		t.Fatal(err)
	}
	var decoded map[string]any
	if err := json.Unmarshal(data, &decoded); err != nil {
		t.Fatal(err)
	}
	memory := decoded["memory"].(map[string]any)
	if value, ok := memory["available"].(bool); !ok || value {
		t.Fatalf("availability missing in protocol: %s", data)
	}
}

func TestAuditBatteryConditionCacheKeepsLivePercentage(t *testing.T) {
	conditionCalls := 0
	percentage := "70%"
	c := newCollector(func(_ context.Context, path string, args ...string) ([]byte, error) {
		switch path {
		case "/usr/bin/pmset":
			return []byte("Now drawing from 'Battery Power'\n-InternalBattery-0 (id=1) " + percentage + "; discharging; 1:30 remaining present: true\n"), nil
		case "/usr/sbin/system_profiler":
			conditionCalls++
			return []byte(`{"SPPowerDataType":[{"sppower_battery_health_info":{"sppower_battery_health":"Service Recommended"}}]}`), nil
		}
		return nil, errors.New("unexpected probe")
	})
	first := c.batteryInfo(context.Background())
	percentage = "69%"
	second := c.batteryInfo(context.Background())
	if first == nil || second == nil || first.Pct != 70 || second.Pct != 69 || second.Health != "service_recommended" || conditionCalls != 1 {
		t.Fatalf("slow condition cached incorrectly: first=%+v second=%+v probes=%d", first, second, conditionCalls)
	}
}

func TestCollectNativeDisksDarwin(t *testing.T) {
	disks, ok := collectNativeDisksDarwin(context.Background())
	if !ok {
		t.Fatal("collectNativeDisksDarwin returned ok=false")
	}
	var root *DiskInfo
	for i := range disks {
		if disks[i].Mount == "/" {
			root = &disks[i]
			break
		}
	}
	if root == nil {
		t.Fatalf("root mount missing from native disks: %+v", disks)
	}
	if root.TotalGB <= 0 || root.FreeGB < 0 || root.UsedGB < 0 || root.FreeKind != "available" {
		t.Fatalf("unexpected root disk info: %+v", *root)
	}

	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	if _, ok := collectNativeDisksDarwin(ctx); ok {
		t.Fatal("expected ok=false for pre-cancelled context")
	}
}
