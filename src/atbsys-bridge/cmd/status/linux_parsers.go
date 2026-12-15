package status

// Pure parsers for Linux /proc and /sys text. They carry no build tag so their
// tests run on macOS too; only metrics_linux.go, cpu_linux.go and
// processes_linux.go read the real files.

import (
	"bytes"
	"math"
	"path/filepath"
	"strconv"
	"strings"
)

// procCPUTimes is the aggregate jiffy count from the "cpu" line of /proc/stat.
type procCPUTimes struct {
	total uint64
	idle  uint64
}

// parseProcStatCPU reads the aggregate "cpu" row. Idle includes iowait; busy
// time includes irq, softirq and steal. guest/guest_nice are already counted
// in user/nice, so they are left out to avoid double counting.
func parseProcStatCPU(data []byte) (procCPUTimes, bool) {
	for _, line := range strings.Split(string(data), "\n") {
		fields := strings.Fields(line)
		if len(fields) < 5 || fields[0] != "cpu" {
			continue
		}
		var values [8]uint64
		count := 0
		for i := 1; i < len(fields) && count < len(values); i++ {
			v, err := strconv.ParseUint(fields[i], 10, 64)
			if err != nil {
				return procCPUTimes{}, false
			}
			values[count] = v
			count++
		}
		var times procCPUTimes
		for i := 0; i < count; i++ {
			times.total += values[i]
		}
		times.idle = values[3]
		if count > 4 {
			times.idle += values[4]
		}
		return times, times.total > 0
	}
	return procCPUTimes{}, false
}

// cpuUsageBetween is the busy share of the jiffies elapsed between two samples.
func cpuUsageBetween(prev, curr procCPUTimes) (float64, bool) {
	if curr.total < prev.total || curr.idle < prev.idle {
		return 0, false
	}
	total := float64(curr.total - prev.total)
	if total <= 0 {
		return 0, true
	}
	idle := float64(curr.idle - prev.idle)
	pct := (total - idle) / total * 100
	return math.Max(0, math.Min(pct, 100)), true
}

// parseProcCPUInfoModel returns the CPU model from /proc/cpuinfo. x86 uses
// "model name"; many ARM kernels only report "Hardware" or "Processor".
func parseProcCPUInfoModel(data []byte) string {
	fallback := ""
	for _, line := range strings.Split(string(data), "\n") {
		key, value, ok := strings.Cut(line, ":")
		if !ok {
			continue
		}
		key, value = strings.TrimSpace(key), strings.TrimSpace(value)
		if value == "" {
			continue
		}
		switch key {
		case "model name":
			return value
		case "Hardware", "Processor", "cpu model", "uarch":
			if fallback == "" {
				fallback = value
			}
		}
	}
	return fallback
}

// linuxProcSample is one /proc/[pid] reading.
type linuxProcSample struct {
	sample   rawProcSample
	name     string
	rssBytes int64
}

// parseProcPIDStatAndStatm parses /proc/[pid]/stat and /proc/[pid]/statm.
// The command name sits between the first "(" and the LAST ")", because a
// name may itself contain spaces and parentheses ("Web Content (1)").
func parseProcPIDStatAndStatm(pid int, stat, statm []byte, pageSize int64) (linuxProcSample, bool) {
	open := bytes.IndexByte(stat, '(')
	closing := bytes.LastIndexByte(stat, ')')
	if open < 0 || closing <= open {
		return linuxProcSample{}, false
	}
	if head := strings.TrimSpace(string(stat[:open])); head != strconv.Itoa(pid) {
		return linuxProcSample{}, false
	}
	name := string(stat[open+1 : closing])
	// Fields after the name, starting with state (field 3 of proc(5)).
	rest := strings.Fields(string(stat[closing+1:]))
	// utime=14, stime=15, starttime=22 in proc(5) numbering; rest[0] is field 3.
	if len(rest) < 20 {
		return linuxProcSample{}, false
	}
	utime, err1 := strconv.ParseUint(rest[11], 10, 64)
	stime, err2 := strconv.ParseUint(rest[12], 10, 64)
	start, err3 := strconv.ParseUint(rest[19], 10, 64)
	if err1 != nil || err2 != nil || err3 != nil {
		return linuxProcSample{}, false
	}
	statmFields := strings.Fields(string(statm))
	if len(statmFields) < 2 || pageSize <= 0 {
		return linuxProcSample{}, false
	}
	resident, err := strconv.ParseInt(statmFields[1], 10, 64)
	if err != nil || resident < 0 {
		return linuxProcSample{}, false
	}
	if name == "" {
		name = "pid-" + strconv.Itoa(pid)
	}
	return linuxProcSample{
		sample:   rawProcSample{pid: pid, startSec: start, totalTicks: utime + stime},
		name:     name,
		rssBytes: resident * pageSize,
	}, true
}

// processNameFromCmdline prefers argv[0]'s base name when the kernel's 15-byte
// comm was truncated (so "chrome_crashpad" shows its full name) or when a
// runtime renamed the main thread to "MainThread".
func processNameFromCmdline(comm string, cmdline []byte) string {
	if len(cmdline) == 0 {
		return comm
	}
	argv0, _, _ := bytes.Cut(cmdline, []byte{0})
	raw := strings.TrimSpace(string(argv0))
	if raw == "" {
		return comm
	}
	base := filepath.Base(raw)
	if base == "" || base == "." || base == "/" {
		return comm
	}
	if comm == "MainThread" {
		return base
	}
	if len(comm) >= 15 && strings.HasPrefix(base, comm) {
		return base
	}
	return comm
}

// procMeminfo holds the /proc/meminfo values the status frame uses.
type procMeminfo struct {
	totalBytes     int64
	availableBytes int64
}

// parseProcMeminfo reads MemTotal and MemAvailable (kB). Kernels older than
// 3.14 lack MemAvailable; MemFree+Buffers+Cached is the usual estimate there.
func parseProcMeminfo(data []byte) (procMeminfo, bool) {
	values := map[string]int64{}
	for _, line := range strings.Split(string(data), "\n") {
		key, raw, ok := strings.Cut(line, ":")
		if !ok {
			continue
		}
		fields := strings.Fields(raw)
		if len(fields) == 0 {
			continue
		}
		v, err := strconv.ParseInt(fields[0], 10, 64)
		if err != nil || v < 0 {
			continue
		}
		values[strings.TrimSpace(key)] = v * 1024
	}
	total, ok := values["MemTotal"]
	if !ok || total <= 0 {
		return procMeminfo{}, false
	}
	available, ok := values["MemAvailable"]
	if !ok {
		available = values["MemFree"] + values["Buffers"] + values["Cached"]
	}
	if available > total {
		available = total
	}
	return procMeminfo{totalBytes: total, availableBytes: available}, true
}

// memoryPressureLevel maps available memory to the macOS-style levels the UI
// already understands: nominal, warn or critical.
func memoryPressureLevel(info procMeminfo) string {
	if info.totalBytes <= 0 {
		return "unknown"
	}
	ratio := float64(info.availableBytes) / float64(info.totalBytes)
	switch {
	case ratio < 0.05:
		return "critical"
	case ratio < 0.15:
		return "warn"
	default:
		return "nominal"
	}
}

// linuxVirtualFS are filesystems that never hold user files.
var linuxVirtualFS = map[string]bool{
	"proc": true, "sysfs": true, "tmpfs": true, "devtmpfs": true, "devpts": true,
	"cgroup": true, "cgroup2": true, "squashfs": true, "overlay": true, "securityfs": true,
	"pstore": true, "bpf": true, "debugfs": true, "tracefs": true, "configfs": true,
	"fusectl": true, "mqueue": true, "hugetlbfs": true, "autofs": true, "rpc_pipefs": true,
	"binfmt_misc": true, "nsfs": true, "efivarfs": true, "ramfs": true, "selinuxfs": true,
	"fuse.gvfsd-fuse": true, "fuse.portal": true, "fuse.snapfuse": true, "fuse.lxcfs": true,
}

// linuxMount is one user-visible mount from /proc/self/mountinfo.
type linuxMount struct {
	mountPoint string
	fsType     string
	source     string
	device     string // major:minor
}

func unescapeMountinfo(field string) string {
	if !strings.Contains(field, `\`) {
		return field
	}
	var out strings.Builder
	for i := 0; i < len(field); i++ {
		if field[i] == '\\' && i+3 < len(field) {
			if v, err := strconv.ParseUint(field[i+1:i+4], 8, 8); err == nil {
				out.WriteByte(byte(v))
				i += 3
				continue
			}
		}
		out.WriteByte(field[i])
	}
	return out.String()
}

func isSystemMountPoint(mount string) bool {
	if mount == "/" {
		return false
	}
	if strings.HasPrefix(mount, "/run/media/") {
		return false
	}
	for _, prefix := range []string{"/proc", "/sys", "/dev", "/run", "/boot", "/snap", "/var/lib/", "/var/snap"} {
		if mount == prefix || strings.HasPrefix(mount, prefix+"/") || (strings.HasSuffix(prefix, "/") && strings.HasPrefix(mount, prefix)) {
			return true
		}
	}
	return false
}

// parseProcMountinfoTargets lists the disks worth showing: real filesystems,
// outside system trees, with bind mounts of one device (same major:minor)
// reported once at the first mount point the kernel lists.
func parseProcMountinfoTargets(data []byte) []linuxMount {
	mounts := make([]linuxMount, 0)
	seen := map[string]bool{}
	for _, line := range strings.Split(string(data), "\n") {
		left, right, ok := strings.Cut(line, " - ")
		if !ok {
			continue
		}
		lf, rf := strings.Fields(left), strings.Fields(right)
		if len(lf) < 5 || len(rf) < 2 {
			continue
		}
		device, mountPoint, fsType := lf[2], unescapeMountinfo(lf[4]), rf[0]
		if linuxVirtualFS[fsType] || isSystemMountPoint(mountPoint) {
			continue
		}
		key := device
		// Network shares all report major 0; keep them apart by source.
		if strings.HasPrefix(device, "0:") && !strings.HasPrefix(fsType, "btrfs") {
			key = device + " " + rf[1]
		}
		if seen[key] {
			continue
		}
		seen[key] = true
		mounts = append(mounts, linuxMount{mountPoint: mountPoint, fsType: fsType, source: unescapeMountinfo(rf[1]), device: device})
	}
	return mounts
}

// parseProcNetRoute returns the interface of the lowest-metric default route.
func parseProcNetRoute(data []byte) string {
	best, bestMetric := "", int64(math.MaxInt64)
	for i, line := range strings.Split(string(data), "\n") {
		fields := strings.Fields(line)
		if i == 0 || len(fields) < 8 {
			continue
		}
		flags, err := strconv.ParseUint(fields[3], 16, 32)
		if err != nil || flags&0x1 == 0 { // RTF_UP
			continue
		}
		if fields[1] != "00000000" || fields[7] != "00000000" {
			continue
		}
		metric, err := strconv.ParseInt(fields[6], 10, 64)
		if err != nil {
			metric = math.MaxInt64 - 1
		}
		if metric < bestMetric {
			best, bestMetric = fields[0], metric
		}
	}
	return best
}

// parseProcNetDev reads per-interface received and transmitted byte counters.
func parseProcNetDev(data []byte) map[string]networkCounter {
	result := make(map[string]networkCounter)
	for _, line := range strings.Split(string(data), "\n") {
		name, raw, ok := strings.Cut(line, ":")
		if !ok {
			continue
		}
		fields := strings.Fields(raw)
		if len(fields) < 9 {
			continue
		}
		rx, err1 := strconv.ParseInt(fields[0], 10, 64)
		tx, err2 := strconv.ParseInt(fields[8], 10, 64)
		if err1 != nil || err2 != nil || rx < 0 || tx < 0 {
			continue
		}
		result[strings.TrimSpace(name)] = networkCounter{rx: rx, tx: tx}
	}
	return result
}

// parseProcNetRouteAndDev combines the default route and its counters.
func parseProcNetRouteAndDev(route, dev []byte) (string, map[string]networkCounter) {
	iface := parseProcNetRoute(route)
	if iface == "" {
		iface = "unknown"
	}
	return iface, parseProcNetDev(dev)
}

// parseSysfsBattery builds battery status from /sys/class/power_supply/BAT*.
// fullNow/fullDesign may be energy_* (µWh) or charge_* (µAh); only the ratio
// matters. Health stays unknown when either value is missing.
func parseSysfsBattery(capacity, status, fullNow, fullDesign string) *BatteryInfo {
	pct, err := strconv.Atoi(strings.TrimSpace(capacity))
	if err != nil || pct < 0 || pct > 100 {
		return nil
	}
	health := "unknown"
	full, err1 := strconv.ParseFloat(strings.TrimSpace(fullNow), 64)
	design, err2 := strconv.ParseFloat(strings.TrimSpace(fullDesign), 64)
	if err1 == nil && err2 == nil && full > 0 && design > 0 {
		switch ratio := full / design; {
		case ratio >= 0.8:
			health = "normal"
		case ratio >= 0.6:
			health = "service_recommended"
		case ratio >= 0.4:
			health = "replace_soon"
		default:
			health = "replace_now"
		}
	}
	return &BatteryInfo{Pct: pct, Charging: strings.TrimSpace(status) == "Charging", Health: health}
}

// drmVendorNames maps PCI vendor ids from /sys/class/drm/card*/device/vendor.
var drmVendorNames = map[string]string{
	"0x1002": "AMD GPU",
	"0x10de": "NVIDIA GPU",
	"0x8086": "Intel GPU",
	"0x1af4": "Virtio GPU",
	"0x15ad": "VMware SVGA",
}

// parseDRMGPU reads a DRM card's vendor and, where the driver exposes it
// (amdgpu, some i915), gpu_busy_percent. A missing busy file means usage is
// unavailable, never idle.
func parseDRMGPU(productName, vendor, busy string) *GPUInfo {
	model := strings.TrimSpace(productName)
	if model == "" {
		model = drmVendorNames[strings.ToLower(strings.TrimSpace(vendor))]
	}
	info := &GPUInfo{Model: model}
	if value, err := strconv.ParseFloat(strings.TrimSpace(busy), 64); err == nil && value >= 0 && value <= 100 {
		info.Usage, info.UsageAvailable = value, true
	}
	if info.Model == "" && !info.UsageAvailable {
		return nil
	}
	return info
}
