package status

import (
	"context"
	"os"
	"os/exec"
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
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	// Cancel once the child exists; a fixed delay may expire before a busy
	// machine has started the shell.
	cancelled := make(chan time.Time, 1)
	go func() {
		for ctx.Err() == nil {
			if data, _ := os.ReadFile(pidFile); len(data) > 0 {
				break
			}
			time.Sleep(5 * time.Millisecond)
		}
		cancelled <- time.Now()
		cancel()
	}()
	_, err = runSystemProbe(ctx, "/bin/sh", "-c", script)
	finished := time.Now()
	cancel()
	if err == nil || finished.Sub(<-cancelled) > time.Second {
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
	running := processStillRunning(pid)
	for running && time.Now().Before(deadline) {
		time.Sleep(10 * time.Millisecond)
		running = processStillRunning(pid)
	}
	if running {
		_ = syscall.Kill(pid, syscall.SIGKILL)
		t.Fatalf("probe descendant still alive: %d", pid)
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

// processStillRunning treats a killed child that waits to be reaped as gone:
// in a container whose init does not reap, a zombie still answers kill(pid, 0).
func processStillRunning(pid int) bool {
	return stillRunning(pid, func() ([]byte, error) {
		return os.ReadFile("/proc/" + strconv.Itoa(pid) + "/stat")
	})
}

func stillRunning(pid int, readStat func() ([]byte, error)) bool {
	if syscall.Kill(pid, 0) != nil {
		return false
	}
	stat, err := readStat()
	if err != nil {
		// No /proc (macOS), or the process was reaped since the first check:
		// asking again tells the two apart.
		return syscall.Kill(pid, 0) == nil
	}
	if closing := strings.LastIndexByte(string(stat), ')'); closing >= 0 && closing+2 < len(stat) {
		state := stat[closing+2]
		return state != 'Z' && state != 'X' // zombie, or dead and being removed
	}
	return true
}

// The child may be reaped after kill(pid, 0) succeeds but before its /proc
// entry is read. The failed read must not be taken for a system without /proc.
func TestAuditProcessReapedDuringLivenessCheckIsGone(t *testing.T) {
	child := exec.Command("/bin/sleep", "30")
	if err := child.Start(); err != nil {
		t.Fatal(err)
	}
	reapThenFail := func() ([]byte, error) {
		_ = child.Process.Kill()
		_ = child.Wait()
		return nil, os.ErrNotExist
	}
	if stillRunning(child.Process.Pid, reapThenFail) {
		t.Fatal("reaped process reported as running")
	}
}

func TestAuditProcessStateDecidesLiveness(t *testing.T) {
	self := os.Getpid()
	for state, want := range map[string]bool{"S": true, "R": true, "Z": false, "X": false} {
		got := stillRunning(self, func() ([]byte, error) { return []byte("1 (a) b) " + state + " 1"), nil })
		if got != want {
			t.Errorf("state %s: running = %v, want %v", state, got, want)
		}
	}
	noProc := func() ([]byte, error) { return nil, os.ErrNotExist }
	if !stillRunning(self, noProc) {
		t.Error("live process reported as gone on a system without /proc")
	}
}
