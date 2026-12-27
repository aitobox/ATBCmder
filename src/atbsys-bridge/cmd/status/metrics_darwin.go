//go:build darwin

package status

import (
	"context"
	"runtime"
	"strconv"
	"strings"
	"syscall"
	"time"
)

const mntNoWait = 2 // MNT_NOWAIT from <sys/mount.h>

// macOS collectors read system tools through c.probe; the parsers they feed
// live in metrics.go so their tests run on every platform.

func (c *collector) model(ctx context.Context) string {
	return c.cpuModel.get(ctx, staticTTL, func(ctx context.Context) string {
		out, err := c.probe(ctx, "/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string")
		if err != nil {
			return ""
		}
		return strings.TrimSpace(string(out))
	})
}

func (c *collector) memoryInfo(ctx context.Context) MemoryInfo {
	result := MemoryInfo{Pressure: "unknown"}
	total := c.memoryTotal.get(ctx, staticTTL, func(ctx context.Context) string {
		out, err := c.probe(ctx, "/usr/sbin/sysctl", "-n", "hw.memsize")
		if err != nil {
			return ""
		}
		value := strings.TrimSpace(string(out))
		if bytes, err := strconv.ParseInt(value, 10, 64); err != nil || bytes <= 0 {
			return ""
		}
		return value
	})
	totalBytes, totalErr := strconv.ParseInt(total, 10, 64)
	if totalErr == nil {
		result.TotalGB = roundGB(float64(totalBytes))
	}
	out, err := c.probe(ctx, "/usr/bin/vm_stat")
	vmOK := false
	if err == nil {
		pageSize := int64(16384)
		if runtime.GOARCH == "amd64" {
			pageSize = 4096
		}
		var active, wired, compressor int64
		seen := 0
		for _, line := range strings.Split(string(out), "\n") {
			line = strings.TrimSpace(line)
			if strings.HasPrefix(line, "Mach Virtual Memory Statistics:") {
				_, rest, found := strings.Cut(line, "page size of ")
				if found {
					text, _, _ := strings.Cut(rest, " bytes")
					if value, err := strconv.ParseInt(text, 10, 64); err == nil && value > 0 {
						pageSize = value
					}
				}
			} else {
				key, _, _ := strings.Cut(line, ":")
				value, ok := vmStatValue(line)
				if !ok {
					continue
				}
				switch key {
				case "Pages active":
					active = value
					seen |= 1
				case "Pages wired down":
					wired = value
					seen |= 2
				case "Pages occupied by compressor":
					compressor = value
					seen |= 4
				}
			}
		}
		vmOK = seen == 7
		if vmOK {
			result.UsedGB = roundGB(float64(active+wired+compressor) * float64(pageSize))
		}
	}
	if out, err := c.probe(ctx, "/usr/sbin/sysctl", "-n", "kern.memorystatus_vm_pressure_level"); err == nil {
		switch strings.TrimSpace(string(out)) {
		case "1":
			result.Pressure = "nominal"
		case "2":
			result.Pressure = "warn"
		case "4":
			result.Pressure = "critical"
		}
	}
	result.Available = totalErr == nil && totalBytes > 0 && vmOK
	return result
}

func cInt8ToString(buf []int8) string {
	out := make([]byte, 0, len(buf))
	for _, b := range buf {
		if b == 0 {
			break
		}
		out = append(out, byte(b))
	}
	return string(out)
}

func collectNativeDisksDarwin(ctx context.Context) ([]DiskInfo, bool) {
	if ctx.Err() != nil {
		return nil, false
	}
	n, err := syscall.Getfsstat(nil, mntNoWait)
	if err != nil || n <= 0 {
		return nil, false
	}
	buf := make([]syscall.Statfs_t, n+4)
	n, err = syscall.Getfsstat(buf, mntNoWait)
	if err != nil || n <= 0 {
		return nil, false
	}
	entries := make([]diskEntry, 0, n)
	for _, st := range buf[:n] {
		if st.Bsize == 0 || st.Blocks == 0 || st.Bavail > st.Blocks {
			continue
		}
		mount := cInt8ToString(st.Mntonname[:])
		entries = append(entries, diskEntry{
			mount:          mount,
			totalBytes:     float64(st.Blocks) * float64(st.Bsize),
			availableBytes: float64(st.Bavail) * float64(st.Bsize),
		})
	}
	disks := buildDarwinDiskInfo(entries)
	if len(disks) == 0 {
		return nil, false
	}
	return disks, true
}

func (c *collector) diskInfo(ctx context.Context) []DiskInfo {
	if !c.customRunner {
		if disks, ok := collectNativeDisksDarwin(ctx); ok {
			return disks
		}
	}
	out, err := c.probe(ctx, "/bin/df", "-k")
	if err != nil {
		return make([]DiskInfo, 0)
	}
	return parseDiskInfo(out)
}

func (c *collector) networkInfo(ctx context.Context) NetworkInfo {
	route, err := c.probe(ctx, "/sbin/route", "-n", "get", "default")
	iface := "unknown"
	if err == nil {
		for _, line := range strings.Split(string(route), "\n") {
			key, value, ok := strings.Cut(strings.TrimSpace(line), ":")
			if ok && key == "interface" {
				iface = strings.TrimSpace(value)
				break
			}
		}
	}
	out, err := c.probe(ctx, "/usr/sbin/netstat", "-ib", "-n")
	if err != nil {
		return c.sampleNetwork(iface, nil, time.Now())
	}
	return c.sampleNetwork(iface, parseNetworkCounters(out), time.Now())
}

func (c *collector) gpuInfo(ctx context.Context) *GPUInfo {
	out, err := c.probe(ctx, "/usr/sbin/ioreg", "-r", "-d", "1", "-c", "IOAccelerator")
	var info *GPUInfo
	if err == nil {
		info = parseGPUInfo(out)
	}
	model := c.gpuModel.get(ctx, staticTTL, func(ctx context.Context) string {
		if info != nil && info.Model != "" {
			return info.Model
		}
		// Apple integrated GPUs share the chip name; this is a model fallback,
		// never evidence that utilization is available.
		if model := c.model(ctx); strings.HasPrefix(model, "Apple") {
			return model
		}
		return ""
	})
	if info == nil {
		if model == "" {
			return nil
		}
		return &GPUInfo{Model: model}
	}
	if info.Model == "" {
		info.Model = model
	}
	return info
}

func (c *collector) batteryInfo(ctx context.Context) *BatteryInfo {
	out, err := c.probe(ctx, "/usr/bin/pmset", "-g", "batt")
	if err != nil || parseBatteryInfo(out, "") == nil {
		return nil
	}
	health := c.batteryHealth.get(ctx, retryTTL, func(ctx context.Context) string {
		output, err := c.probe(ctx, "/usr/sbin/system_profiler", "-json", "SPPowerDataType")
		if err != nil {
			return "unknown"
		}
		return parseBatteryHealth(output)
	})
	return parseBatteryInfo(out, health)
}
