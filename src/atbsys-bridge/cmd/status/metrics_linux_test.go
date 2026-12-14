package status

import (
	"context"
	"os"
	"path/filepath"
	"testing"
)

func writeFixture(t *testing.T, root, rel, content string) {
	t.Helper()
	path := filepath.Join(root, rel)
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, []byte(content), 0o644); err != nil {
		t.Fatal(err)
	}
}

func TestLinuxCollectorsReadFixtureTree(t *testing.T) {
	root := t.TempDir()
	writeFixture(t, root, "proc/cpuinfo", "model name\t: Test CPU 9000\n")
	writeFixture(t, root, "proc/meminfo", "MemTotal: 16777216 kB\nMemAvailable: 8388608 kB\n")
	writeFixture(t, root, "proc/net/route", "Iface\tDestination\tGateway\tFlags\tRefCnt\tUse\tMetric\tMask\n eth0\t00000000\t01010101\t0003\t0\t0\t0\t00000000\n")
	writeFixture(t, root, "proc/net/dev", "h\nh\n  eth0: 100 1 0 0 0 0 0 0 200 1 0 0 0 0 0 0\n")
	writeFixture(t, root, "proc/self/mountinfo", "22 1 8:1 / / rw - ext4 /dev/sda1 rw\n23 22 0:21 / /proc rw - proc proc rw\n")
	writeFixture(t, root, "sys/class/power_supply/AC/type", "Mains\n")
	writeFixture(t, root, "sys/class/power_supply/BAT0/type", "Battery\n")
	writeFixture(t, root, "sys/class/power_supply/BAT0/capacity", "55\n")
	writeFixture(t, root, "sys/class/power_supply/BAT0/status", "Discharging\n")
	writeFixture(t, root, "sys/class/power_supply/BAT0/charge_full", "4000\n")
	writeFixture(t, root, "sys/class/power_supply/BAT0/charge_full_design", "5000\n")
	writeFixture(t, root, "sys/class/power_supply/hidpp_battery_0/type", "Battery\n")
	writeFixture(t, root, "sys/class/power_supply/hidpp_battery_0/scope", "Device\n")
	writeFixture(t, root, "sys/class/drm/card0/device/vendor", "0x1002\n")
	writeFixture(t, root, "sys/class/drm/card0/device/gpu_busy_percent", "12\n")

	c := newCollector(nil)
	c.fsRoot = root
	ctx := context.Background()
	if got := c.model(ctx); got != "Test CPU 9000" {
		t.Fatalf("model: %q", got)
	}
	if mem := c.memoryInfo(ctx); !mem.Available || mem.TotalGB != 16 || mem.UsedGB != 8 || mem.Pressure != "nominal" {
		t.Fatalf("memory: %+v", mem)
	}
	if net := c.networkInfo(ctx); !net.Available || net.Interface != "eth0" {
		t.Fatalf("network: %+v", net)
	}
	disks := c.diskInfo(ctx)
	if len(disks) != 1 || disks[0].Mount != "/" || disks[0].TotalGB <= 0 || disks[0].FreeKind != "available" {
		t.Fatalf("disks: %+v", disks)
	}
	if bat := c.batteryInfo(ctx); bat == nil || bat.Pct != 55 || bat.Charging || bat.Health != "normal" {
		t.Fatalf("battery: %+v", bat)
	}
	if gpu := c.gpuInfo(ctx); gpu == nil || gpu.Model != "AMD GPU" || gpu.Usage != 12 {
		t.Fatalf("gpu: %+v", gpu)
	}
}

func TestLinuxCollectorsReportMissingFilesAsUnavailable(t *testing.T) {
	c := newCollector(nil)
	c.fsRoot = t.TempDir()
	snap := c.snapshot(context.Background())
	if snap.Memory.Available || snap.Memory.Pressure != "unknown" || snap.Network.Available || snap.GPU != nil || snap.Battery != nil || len(snap.Disk) != 0 {
		t.Fatalf("missing /proc fabricated readings: %+v", snap)
	}
}

func TestLinuxNativeProcessesUseProc(t *testing.T) {
	c := newCollector(nil)
	if !c.preferNative || c.nativeProcesses == nil {
		t.Fatal("Linux collector should read /proc instead of running ps")
	}
	procs, sum, ok := c.processes(context.Background())
	if !ok || len(procs) == 0 || sum < 0 {
		t.Fatalf("no processes from /proc: ok=%v procs=%d", ok, len(procs))
	}
	for _, p := range procs {
		if p.PID <= 0 || p.Name == "" || p.MemMB < 0 || p.CPUPct < 0 {
			t.Fatalf("invalid row: %+v", p)
		}
	}
	again, _, ok := c.processes(context.Background())
	if !ok || len(again) == 0 {
		t.Fatal("second sample failed")
	}
}
