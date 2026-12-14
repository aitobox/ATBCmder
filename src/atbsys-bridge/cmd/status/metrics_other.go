//go:build !darwin && !linux

package status

import "context"

// Platforms without a native collector report every metric as unavailable.

func (c *collector) model(context.Context) string { return "" }

func (c *collector) memoryInfo(context.Context) MemoryInfo {
	return MemoryInfo{Pressure: "unknown"}
}

func (c *collector) diskInfo(context.Context) []DiskInfo { return make([]DiskInfo, 0) }

func (c *collector) networkInfo(context.Context) NetworkInfo {
	return NetworkInfo{Interface: "unknown"}
}

func (c *collector) gpuInfo(context.Context) *GPUInfo { return nil }

func (c *collector) batteryInfo(context.Context) *BatteryInfo { return nil }
