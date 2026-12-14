//go:build linux

package status

import (
	"context"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"syscall"
	"time"
)

// Linux collectors read /proc and /sys directly; no subprocess is started.

func (c *collector) linuxPath(parts ...string) string {
	root := c.fsRoot
	if root == "" {
		root = "/"
	}
	return filepath.Join(append([]string{root}, parts...)...)
}

func (c *collector) readLinuxFile(parts ...string) ([]byte, error) {
	return os.ReadFile(c.linuxPath(parts...))
}

func (c *collector) readLinuxText(parts ...string) string {
	data, err := c.readLinuxFile(parts...)
	if err != nil {
		return ""
	}
	return strings.TrimSpace(string(data))
}

func (c *collector) model(ctx context.Context) string {
	return c.cpuModel.get(ctx, staticTTL, func(context.Context) string {
		data, err := c.readLinuxFile("proc", "cpuinfo")
		if err != nil {
			return ""
		}
		return parseProcCPUInfoModel(data)
	})
}

func (c *collector) memoryInfo(context.Context) MemoryInfo {
	result := MemoryInfo{Pressure: "unknown"}
	data, err := c.readLinuxFile("proc", "meminfo")
	if err != nil {
		return result
	}
	info, ok := parseProcMeminfo(data)
	if !ok {
		return result
	}
	result.TotalGB = roundGB(float64(info.totalBytes))
	result.UsedGB = roundGB(float64(info.totalBytes - info.availableBytes))
	result.Pressure = memoryPressureLevel(info)
	result.Available = true
	return result
}

func (c *collector) diskInfo(ctx context.Context) []DiskInfo {
	disks := make([]DiskInfo, 0)
	data, err := c.readLinuxFile("proc", "self", "mountinfo")
	if err != nil {
		return disks
	}
	for _, mount := range parseProcMountinfoTargets(data) {
		if ctx.Err() != nil {
			break
		}
		var stat syscall.Statfs_t
		if err := syscall.Statfs(c.linuxPath(mount.mountPoint), &stat); err != nil {
			continue
		}
		blockSize := float64(stat.Bsize)
		total := float64(stat.Blocks) * blockSize
		available := float64(stat.Bavail) * blockSize
		if total <= 0 || available > total {
			continue
		}
		disks = append(disks, DiskInfo{Mount: mount.mountPoint,
			UsedGB: roundGB(total - available), TotalGB: roundGB(total),
			FreeGB: roundGB(available), FreeKind: "available"})
	}
	return disks
}

func (c *collector) networkInfo(context.Context) NetworkInfo {
	route, _ := c.readLinuxFile("proc", "net", "route")
	dev, err := c.readLinuxFile("proc", "net", "dev")
	iface, counters := parseProcNetRouteAndDev(route, dev)
	if err != nil {
		counters = nil
	}
	return c.sampleNetwork(iface, counters, time.Now())
}

func (c *collector) gpuInfo(context.Context) *GPUInfo {
	cards, _ := filepath.Glob(c.linuxPath("sys", "class", "drm", "card[0-9]*"))
	sort.Strings(cards)
	for _, card := range cards {
		if strings.Contains(filepath.Base(card), "-") { // connectors such as card0-HDMI-A-1
			continue
		}
		device := filepath.Join(card, "device")
		read := func(name string) string {
			data, err := os.ReadFile(filepath.Join(device, name))
			if err != nil {
				return ""
			}
			return string(data)
		}
		if info := parseDRMGPU(read("product_name"), read("vendor"), read("gpu_busy_percent")); info != nil {
			return info
		}
	}
	return nil
}

func (c *collector) batteryInfo(context.Context) *BatteryInfo {
	supplies, _ := filepath.Glob(c.linuxPath("sys", "class", "power_supply", "*"))
	sort.Strings(supplies)
	for _, supply := range supplies {
		read := func(name string) string {
			data, err := os.ReadFile(filepath.Join(supply, name))
			if err != nil {
				return ""
			}
			return strings.TrimSpace(string(data))
		}
		// Peripheral batteries (mice, headsets) report scope Device.
		if read("type") != "Battery" || read("scope") == "Device" || read("present") == "0" {
			continue
		}
		full, design := read("energy_full"), read("energy_full_design")
		if full == "" || design == "" {
			full, design = read("charge_full"), read("charge_full_design")
		}
		if info := parseSysfsBattery(read("capacity"), read("status"), full, design); info != nil {
			return info
		}
	}
	return nil
}
