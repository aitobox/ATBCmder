package status

import (
	"math"
	"testing"
)

func TestParseProcStatCPU(t *testing.T) {
	first, ok := parseProcStatCPU([]byte("cpu  100 10 50 800 20 5 5 10 0 0\ncpu0 50 5 25 400 10 2 3 5 0 0\nintr 1 2 3\n"))
	if !ok || first.total != 1000 || first.idle != 820 {
		t.Fatalf("aggregate row misread: %+v ok=%v", first, ok)
	}
	// 100 more busy jiffies (user, irq, softirq, steal) and 100 more idle (idle+iowait).
	second, ok := parseProcStatCPU([]byte("cpu  160 10 70 880 40 10 10 20 0 0\n"))
	if !ok {
		t.Fatal("second sample rejected")
	}
	usage, ok := cpuUsageBetween(first, second)
	if !ok || math.Abs(usage-50) > 1e-9 {
		t.Fatalf("expected 50%% busy, got %v ok=%v", usage, ok)
	}
	if _, ok := cpuUsageBetween(second, first); ok {
		t.Fatal("counter reset produced a reading")
	}
	if _, ok := parseProcStatCPU([]byte("cpu0 1 2 3 4\n")); ok {
		t.Fatal("per-core row taken as aggregate")
	}
	if _, ok := parseProcStatCPU([]byte("cpu  1 x 3 4 5\n")); ok {
		t.Fatal("malformed row accepted")
	}
}

func TestParseProcCPUInfoModel(t *testing.T) {
	x86 := "processor\t: 0\nvendor_id\t: AuthenticAMD\nmodel name\t: AMD Ryzen 7 7840U w/ Radeon 780M Graphics\n"
	if got := parseProcCPUInfoModel([]byte(x86)); got != "AMD Ryzen 7 7840U w/ Radeon 780M Graphics" {
		t.Fatalf("x86 model: %q", got)
	}
	arm := "processor\t: 0\nBogoMIPS\t: 108.00\n\nHardware\t: BCM2835\n"
	if got := parseProcCPUInfoModel([]byte(arm)); got != "BCM2835" {
		t.Fatalf("ARM fallback: %q", got)
	}
	if got := parseProcCPUInfoModel([]byte("processor : 0\n")); got != "" {
		t.Fatalf("invented a model: %q", got)
	}
}

func TestParseProcPIDStatAndStatm(t *testing.T) {
	// Name with spaces and parentheses; utime=300 stime=200 starttime=12345.
	stat := "1234 (Web Content (1)) S 1 1234 1234 0 -1 4194560 100 0 0 0 300 200 0 0 20 0 30 0 12345 1000000 2048 18446744073709551615\n"
	sample, ok := parseProcPIDStatAndStatm(1234, []byte(stat), []byte("250000 2048 512 10 0 1000 0\n"), 4096)
	if !ok {
		t.Fatal("valid stat rejected")
	}
	if sample.name != "Web Content (1)" || sample.sample.totalTicks != 500 || sample.sample.startSec != 12345 || sample.rssBytes != 2048*4096 {
		t.Fatalf("stat misread: %+v", sample)
	}
	if _, ok := parseProcPIDStatAndStatm(99, []byte(stat), []byte("1 2"), 4096); ok {
		t.Fatal("stat for another pid accepted")
	}
	if _, ok := parseProcPIDStatAndStatm(1234, []byte("1234 (short) S 1 2"), []byte("1 2"), 4096); ok {
		t.Fatal("truncated stat accepted")
	}
	if got := processNameFromCmdline("chrome_crashpad", []byte("/opt/google/chrome/chrome_crashpad_handler\x00--monitor")); got != "chrome_crashpad_handler" {
		t.Fatalf("truncated comm not expanded: %q", got)
	}
	if got := processNameFromCmdline("bash", []byte("/usr/bin/zsh\x00")); got != "bash" {
		t.Fatalf("short comm replaced: %q", got)
	}
	if got := processNameFromCmdline("MainThread", []byte("/usr/bin/python3.12\x00-m\x00atbcmder")); got != "python3.12" {
		t.Fatalf("MainThread comm not resolved from cmdline: %q", got)
	}
	for _, bad := range [][]byte{nil, []byte("   \x00"), []byte("/\x00")} {
		if got := processNameFromCmdline("MainThread", bad); got != "MainThread" {
			t.Fatalf("degenerate cmdline %q replaced MainThread with %q", bad, got)
		}
	}
}

func TestParseProcMeminfo(t *testing.T) {
	info, ok := parseProcMeminfo([]byte("MemTotal:       16384000 kB\nMemFree:         1000000 kB\nMemAvailable:    8192000 kB\nBuffers: 1 kB\n"))
	if !ok || info.totalBytes != 16384000*1024 || info.availableBytes != 8192000*1024 {
		t.Fatalf("meminfo misread: %+v", info)
	}
	if level := memoryPressureLevel(info); level != "nominal" {
		t.Fatalf("half free should be nominal, got %s", level)
	}
	if level := memoryPressureLevel(procMeminfo{totalBytes: 100, availableBytes: 10}); level != "warn" {
		t.Fatalf("10%% free should warn, got %s", level)
	}
	if level := memoryPressureLevel(procMeminfo{totalBytes: 100, availableBytes: 2}); level != "critical" {
		t.Fatalf("2%% free should be critical, got %s", level)
	}
	old, ok := parseProcMeminfo([]byte("MemTotal: 1000 kB\nMemFree: 100 kB\nBuffers: 50 kB\nCached: 150 kB\n"))
	if !ok || old.availableBytes != 300*1024 {
		t.Fatalf("pre-3.14 estimate wrong: %+v", old)
	}
	if _, ok := parseProcMeminfo([]byte("MemFree: 1 kB\n")); ok {
		t.Fatal("meminfo without total accepted")
	}
}

func TestParseProcMountinfoTargets(t *testing.T) {
	data := "" +
		"22 1 259:2 / / rw,relatime shared:1 - ext4 /dev/nvme0n1p2 rw\n" +
		"23 22 0:21 / /proc rw shared:5 - proc proc rw\n" +
		"24 22 0:5 / /dev rw shared:2 - devtmpfs udev rw\n" +
		"25 22 0:26 / /run rw shared:6 - tmpfs tmpfs rw\n" +
		"26 22 7:1 / /snap/core/123 ro shared:7 - squashfs /dev/loop1 ro\n" +
		"27 22 259:1 / /boot/efi rw shared:8 - vfat /dev/nvme0n1p1 rw\n" +
		"28 22 259:3 / /home rw shared:9 - ext4 /dev/nvme0n1p3 rw\n" +
		"29 28 259:3 /alice/shared /srv/shared rw shared:9 - ext4 /dev/nvme0n1p3 rw\n" +
		"30 22 8:17 / /run/media/alice/USB\\040Stick rw shared:10 - vfat /dev/sdb1 rw\n" +
		"31 22 0:60 / /mnt/nas rw shared:11 - nfs4 nas:/export rw\n" +
		"32 22 0:61 / /mnt/backup rw shared:12 - cifs //nas/backup rw\n" +
		"33 22 0:40 / /var/lib/docker/overlay2/x/merged rw - overlay overlay rw\n" +
		"34 22 0:41 / /sys/fs/cgroup rw - cgroup2 cgroup2 rw\n"
	mounts := parseProcMountinfoTargets([]byte(data))
	want := []string{"/", "/home", "/run/media/alice/USB Stick", "/mnt/nas", "/mnt/backup"}
	if len(mounts) != len(want) {
		t.Fatalf("expected %v, got %+v", want, mounts)
	}
	for i, m := range mounts {
		if m.mountPoint != want[i] {
			t.Fatalf("mount %d: expected %q got %q", i, want[i], m.mountPoint)
		}
	}
	if mounts[0].fsType != "ext4" || mounts[0].device != "259:2" || mounts[3].source != "nas:/export" {
		t.Fatalf("mount details lost: %+v", mounts)
	}
}

func TestParseProcNetRouteAndDev(t *testing.T) {
	route := "Iface\tDestination\tGateway \tFlags\tRefCnt\tUse\tMetric\tMask\t\tMTU\tWindow\tIRTT\n" +
		"wlp2s0\t00000000\t0101A8C0\t0003\t0\t0\t600\t00000000\t0\t0\t0\n" +
		"enp3s0\t00000000\t0101A8C0\t0003\t0\t0\t100\t00000000\t0\t0\t0\n" +
		"docker0\t000011AC\t00000000\t0001\t0\t0\t0\t0000FFFF\t0\t0\t0\n" +
		"tun0\t00000000\t00000000\t0000\t0\t0\t0\t00000000\t0\t0\t0\n"
	dev := "Inter-|   Receive                                                |  Transmit\n" +
		" face |bytes    packets errs drop fifo frame compressed multicast|bytes    packets errs drop fifo colls carrier compressed\n" +
		"    lo:  1000      10    0    0    0     0          0         0     1000      10    0    0    0     0       0          0\n" +
		"enp3s0: 987654   1000    0    0    0     0          0         0   123456     900    0    0    0     0       0          0\n"
	iface, counters := parseProcNetRouteAndDev([]byte(route), []byte(dev))
	if iface != "enp3s0" {
		t.Fatalf("lowest-metric default route not chosen: %q", iface)
	}
	if c, ok := counters["enp3s0"]; !ok || c.rx != 987654 || c.tx != 123456 {
		t.Fatalf("counters misread: %+v", counters)
	}
	if none, _ := parseProcNetRouteAndDev([]byte("Iface\tDestination\n"), nil); none != "unknown" {
		t.Fatalf("missing route must stay unknown: %q", none)
	}
}

func TestParseSysfsBattery(t *testing.T) {
	charging := parseSysfsBattery("81\n", "Charging\n", "45000000", "50000000")
	if charging == nil || charging.Pct != 81 || !charging.Charging || charging.Health != "normal" {
		t.Fatalf("charging battery misread: %+v", charging)
	}
	worn := parseSysfsBattery("40", "Discharging", "3500000", "5000000")
	if worn == nil || worn.Charging || worn.Health != "service_recommended" {
		t.Fatalf("worn battery misread: %+v", worn)
	}
	full := parseSysfsBattery("100", "Full", "", "")
	if full == nil || full.Charging || full.Health != "unknown" {
		t.Fatalf("missing design capacity must stay unknown: %+v", full)
	}
	if parseSysfsBattery("", "Charging", "1", "1") != nil || parseSysfsBattery("120", "Full", "1", "1") != nil {
		t.Fatal("invalid capacity accepted")
	}
}

func TestParseDRMGPU(t *testing.T) {
	if got := parseDRMGPU("", "0x1002\n", "35\n"); got == nil || got.Model != "AMD GPU" || !got.UsageAvailable || got.Usage != 35 {
		t.Fatalf("amdgpu misread: %+v", got)
	}
	if got := parseDRMGPU("", "0x8086", ""); got == nil || got.UsageAvailable {
		t.Fatalf("missing busy file must not read as idle: %+v", got)
	}
	if parseDRMGPU("", "0xffff", "") != nil {
		t.Fatal("unknown card without usage should be omitted")
	}
}
