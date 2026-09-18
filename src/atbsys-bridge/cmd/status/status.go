package status

import (
	"encoding/json"
	"fmt"
	"os"
	"os/signal"
	"syscall"
	"time"
)

// CPUInfo describes processor statistics.
type CPUInfo struct {
	Usage float64 `json:"usage"`
	Cores int     `json:"cores"`
	Model string  `json:"model"`
}

// MemoryInfo describes RAM usage and pressure.
type MemoryInfo struct {
	UsedGB   float64 `json:"used_gb"`
	TotalGB  float64 `json:"total_gb"`
	Pressure string  `json:"pressure"`
}

// DiskInfo describes storage partition statistics.
type DiskInfo struct {
	Mount   string  `json:"mount"`
	UsedGB  float64 `json:"used_gb"`
	TotalGB float64 `json:"total_gb"`
}

// NetworkInfo describes interface throughput.
type NetworkInfo struct {
	RxBps     int64  `json:"rx_bps"`
	TxBps     int64  `json:"tx_bps"`
	Interface string `json:"interface"`
}

// GPUInfo describes graphics accelerator info.
type GPUInfo struct {
	Usage float64 `json:"usage"`
	Model string  `json:"model"`
}

// BatteryInfo describes power status.
type BatteryInfo struct {
	Pct      int    `json:"pct"`
	Charging bool   `json:"charging"`
	Health   string `json:"health"`
}

// ProcessInfo describes an individual process.
type ProcessInfo struct {
	PID    int     `json:"pid"`
	Name   string  `json:"name"`
	CPUPct float64 `json:"cpu_pct"`
	MemMB  float64 `json:"mem_mb"`
}

// StatusSnapshot represents the complete system state at a point in time.
type StatusSnapshot struct {
	Type         string        `json:"type"`
	TS           int64         `json:"ts"`
	CPU          CPUInfo       `json:"cpu"`
	Memory       MemoryInfo    `json:"memory"`
	Disk         []DiskInfo    `json:"disk"`
	Network      NetworkInfo   `json:"network"`
	GPU          *GPUInfo      `json:"gpu"`
	Battery      *BatteryInfo  `json:"battery"`
	TopProcesses []ProcessInfo `json:"top_processes"`
}

// CollectSnapshot collects a single snapshot of system metrics.
func CollectSnapshot() StatusSnapshot {
	cpu, procs := getCPUInfo()
	mem := getMemoryInfo()
	disk := getDiskInfo()
	net := getNetworkInfo()
	gpu := getGPUInfo()
	batt := getBatteryInfo()

	return StatusSnapshot{
		Type:         "status",
		TS:           time.Now().Unix(),
		CPU:          cpu,
		Memory:       mem,
		Disk:         disk,
		Network:      net,
		GPU:          gpu,
		Battery:      batt,
		TopProcesses: procs,
	}
}

// StreamStatus streams newline-delimited JSON status snapshots.
func StreamStatus(interval time.Duration, once bool) error {
	sigChan := make(chan os.Signal, 1)
	signal.Notify(sigChan, os.Interrupt, syscall.SIGTERM)
	defer signal.Stop(sigChan)

	printSnapshot := func() error {
		snap := CollectSnapshot()
		data, err := json.Marshal(snap)
		if err != nil {
			return err
		}
		_, err = fmt.Println(string(data))
		return err
	}

	if err := printSnapshot(); err != nil {
		return err
	}

	if once {
		return nil
	}

	if interval <= 0 {
		interval = time.Second
	}

	ticker := time.NewTicker(interval)
	defer ticker.Stop()

	for {
		select {
		case <-sigChan:
			return nil
		case <-ticker.C:
			if err := printSnapshot(); err != nil {
				return err
			}
		}
	}
}
