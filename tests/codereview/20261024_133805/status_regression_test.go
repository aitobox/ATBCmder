package status

import (
	"context"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"syscall"
	"testing"
	"time"
)

const netHeader = "Name Mtu Network Address Ipkts Ierrs Ibytes Opkts Oerrs Obytes Coll\n"

func TestAuditDiskAvailableAccountsForOtherAPFSVolumes(t *testing.T) {
	// Data-volume Used excludes sibling volumes: 100 GiB total, 20 GiB
	// Data used, 30 GiB actually available means 70 GiB unavailable.
	raw := "Filesystem 1024-blocks Used Available Capacity iused ifree %iused Mounted on\n" +
		"/dev/disk3s1s1 104857600 10485760 31457280 25% 1 1 1% /\n" +
		"/dev/disk3s5 104857600 20971520 31457280 40% 1 1 1% /System/Volumes/Data\n" +
		"/dev/disk4s1 20971520 10485760 5242880 67% 1 1 1% /Volumes/My Disk\n"
	disks := parseDiskInfo([]byte(raw))
	if len(disks) != 2 || disks[0].UsedGB != 70 || disks[0].FreeGB != 30 || disks[0].TotalGB != 100 || disks[0].FreeKind != "available" {
		t.Fatalf("APFS actual availability lost: %+v", disks)
	}
	if disks[1].Mount != "/Volumes/My Disk" || disks[1].UsedGB != 15 || disks[1].FreeGB != 5 {
		t.Fatalf("external volume availability lost: %+v", disks[1])
	}
	malformed := "Filesystem 1024-blocks Used Available Capacity iused ifree %iused Mounted on\n/dev/bad 100 30 101 1% 1 1 1% /\n"
	if got := parseDiskInfo([]byte(malformed)); len(got) != 0 {
		t.Fatalf("invalid capacity emitted: %+v", got)
	}
}

func TestAuditTunnelCountersMissingMACAndOneWayTraffic(t *testing.T) {
	raw := netHeader + "utun4 1380 <Link#20> 0 0 0 1 0 500 0\n" +
		"en0 1500 <Link#10> aa:bb:cc:dd:ee:ff 3 0 900 4 0 1200 0\n" +
		"en0 1500 192.0.2 192.0.2.1 3 - 99999 4 - 99999 -\n"
	counters := parseNetworkCounters([]byte(raw))
	if c, ok := counters["utun4"]; !ok || c.rx != 0 || c.tx != 500 {
		t.Fatalf("tunnel counters lost: %+v", counters)
	}
	if c := counters["en0"]; c.rx != 900 || c.tx != 1200 {
		t.Fatalf("address row counted twice: %+v", c)
	}
}

func TestAuditNetworkFailureKeepsSuccessfulBaseline(t *testing.T) {
	c := newCollector(nil)
	start := time.Unix(100, 0)
	first := map[string]networkCounter{"utun4": {rx: 0, tx: 500}, "en0": {rx: 900, tx: 1200}}
	got := c.sampleNetwork("utun4", first, start)
	if !got.Available || got.TxBps != 0 {
		t.Fatalf("invalid initial sample: %+v", got)
	}
	second := map[string]networkCounter{"utun4": {rx: 0, tx: 700}, "en0": {rx: 1200, tx: 1600}}
	got = c.sampleNetwork("utun4", second, start.Add(time.Second))
	if !got.Available || got.RxBps != 0 || got.TxBps != 200 {
		t.Fatalf("one-way transfer lost: %+v", got)
	}
	got = c.sampleNetwork("utun4", nil, start.Add(2*time.Second))
	if got.Available {
		t.Fatalf("failure represented as valid idle sample: %+v", got)
	}
	third := map[string]networkCounter{"utun4": {rx: 0, tx: 1100}, "en0": {rx: 2400, tx: 3200}}
	got = c.sampleNetwork("utun4", third, start.Add(3*time.Second))
	if got.TxBps != 200 {
		t.Fatalf("recovery spike from invalid baseline: %+v", got)
	}
	got = c.sampleNetwork("en0", third, start.Add(4*time.Second))
	if got.RxBps != 0 || got.TxBps != 0 {
		t.Fatalf("interface switch spike: %+v", got)
	}
	reset := map[string]networkCounter{"en0": {rx: 1, tx: 0}}
	got = c.sampleNetwork("en0", reset, start.Add(5*time.Second))
	if got.RxBps != 0 || got.TxBps != 0 {
		t.Fatalf("negative reset rate: %+v", got)
	}
}

func TestAuditGPUIdleDiffersFromUnavailable(t *testing.T) {
	missing := parseGPUInfo([]byte(`"model" = "Apple M1 GPU"`))
	idle := parseGPUInfo([]byte(`"model" = "Apple M1 GPU"` + "\n" + `"PerformanceStatistics" = {"Device Utilization %"=0}`))
	busy := parseGPUInfo([]byte(`"model" = "Apple M1 GPU"` + "\n" + `"PerformanceStatistics" = {"Device Utilization %"=35}`))
	if missing == nil || missing.UsageAvailable || idle == nil || !idle.UsageAvailable || idle.Usage != 0 || busy == nil || !busy.UsageAvailable || busy.Usage != 35 {
		t.Fatalf("GPU unsupported confused with idle: missing=%+v idle=%+v busy=%+v", missing, idle, busy)
	}
	invalid := parseGPUInfo([]byte(`"model" = "GPU"` + "\n" + `"Device Utilization %"=150`))
	if invalid == nil || invalid.UsageAvailable {
		t.Fatalf("invalid GPU utilization accepted: %+v", invalid)
	}
}

func TestAuditBatteryConditionIsMeasuredOrUnknown(t *testing.T) {
	power := []byte("Now drawing from 'Battery Power'\n -InternalBattery-0 (id=1) 70%; discharging; 1:30 remaining present: true\n")
	unknown := parseBatteryInfo(power, "")
	if unknown == nil || unknown.Health != "unknown" || unknown.Charging {
		t.Fatalf("fabricated battery health: %+v", unknown)
	}
	actual := parseBatteryInfo(power, parseBatteryHealth([]byte(`{"SPPowerDataType":[{"sppower_battery_health_info":{"sppower_battery_health":"Service Recommended"}}]}`)))
	if actual == nil || actual.Health != "service_recommended" {
		t.Fatalf("real battery condition lost: %+v", actual)
	}
	if parseBatteryHealth([]byte(`{"SPPowerDataType":[{"sppower_battery_health_info":{"sppower_battery_health":"Good"}}]}`)) != "normal" {
		t.Fatal("system good condition not recognized")
	}
	if parseBatteryHealth([]byte(`{"SPPowerDataType":[{"sppower_battery_health_info":{"sppower_battery_health":"unexpected"}}]}`)) != "unknown" {
		t.Fatal("unrecognized condition should stay unknown")
	}
}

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

func TestAuditProbeEnvironmentAndCancellationReapDescendants(t *testing.T) {
	t.Setenv("LC_ALL", "ru_RU.UTF-8")
	t.Setenv("LC_NUMERIC", "ru_RU.UTF-8")
	t.Setenv("PATH", t.TempDir())
	out, err := runSystemProbe(context.Background(), "/bin/sh", "-c", "printf '%s' \"$LC_ALL\"")
	if err != nil || string(out) != "C" {
		t.Fatalf("probe locale is not stable: %q %v", out, err)
	}
	pidFile := filepath.Join(t.TempDir(), "child.pid")
	script := "/bin/sleep 30 & child=$!; printf '%s' \"$child\" > '" + pidFile + "'; wait"
	ctx, cancel := context.WithTimeout(context.Background(), 120*time.Millisecond)
	defer cancel()
	start := time.Now()
	_, err = runSystemProbe(ctx, "/bin/sh", "-c", script)
	if err == nil || time.Since(start) > time.Second {
		t.Fatalf("probe did not cancel promptly: %v", err)
	}
	data, readErr := os.ReadFile(pidFile)
	if readErr != nil {
		t.Fatal(readErr)
	}
	pid, parseErr := strconv.Atoi(string(data))
	if parseErr != nil {
		t.Fatal(parseErr)
	}
	deadline := time.Now().Add(time.Second)
	for syscall.Kill(pid, 0) == nil && time.Now().Before(deadline) {
		time.Sleep(10 * time.Millisecond)
	}
	if syscall.Kill(pid, 0) == nil {
		_ = syscall.Kill(pid, syscall.SIGKILL)
		t.Fatalf("probe descendant still alive: %d", pid)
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

func TestAuditCancelledStreamPublishesNoStaleFrame(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	started := make(chan struct{})
	var notify sync.Once
	c := newCollector(func(ctx context.Context, _ string, _ ...string) ([]byte, error) {
		notify.Do(func() { close(started) })
		<-ctx.Done()
		return nil, ctx.Err()
	})
	var output strings.Builder
	done := make(chan error, 1)
	go func() { done <- streamStatus(ctx, c, time.Second, false, &output) }()
	<-started
	cancel()
	select {
	case err := <-done:
		if err != nil {
			t.Fatal(err)
		}
	case <-time.After(250 * time.Millisecond):
		t.Fatal("cancelled stream stayed blocked in a probe")
	}
	if output.Len() != 0 {
		t.Fatalf("cancelled request published a stale frame: %s", output.String())
	}
}
