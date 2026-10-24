// Package status collects bounded, read-only macOS telemetry for NDJSON consumers.
package status

import (
    "context"
    "encoding/json"
    "io"
    "os"
    "os/signal"
    "runtime"
    "syscall"
    "time"
)

// CPUInfo describes processor statistics. Available refers to measured usage.
type CPUInfo struct {
    Usage float64 `json:"usage"`
    Cores int `json:"cores"`
    Model string `json:"model"`
    Available bool `json:"available"`
}

// MemoryInfo describes RAM usage and pressure; unavailable pressure is unknown.
type MemoryInfo struct {
    UsedGB float64 `json:"used_gb"`
    TotalGB float64 `json:"total_gb"`
    Pressure string `json:"pressure"`
    Available bool `json:"available"`
}

// DiskInfo reports df/statfs availability, excluding Finder purgeable estimates.
// UsedGB is TotalGB-FreeGB, including space occupied by other APFS shared volumes.
type DiskInfo struct {
    Mount string `json:"mount"`
    UsedGB float64 `json:"used_gb"`
    TotalGB float64 `json:"total_gb"`
    FreeGB float64 `json:"free_gb"`
    FreeKind string `json:"free_kind"`
}

// NetworkInfo describes one routed interface, avoiding tunnel/carrier duplication.
type NetworkInfo struct {
    RxBps int64 `json:"rx_bps"`
    TxBps int64 `json:"tx_bps"`
    Interface string `json:"interface"`
    Available bool `json:"available"`
}

// GPUInfo keeps missing utilization distinct from a measured idle GPU.
type GPUInfo struct {
    Usage float64 `json:"usage"`
    Model string `json:"model"`
    UsageAvailable bool `json:"usage_available"`
}

// BatteryInfo describes power status with a measured condition or unknown.
type BatteryInfo struct {
    Pct int `json:"pct"`
    Charging bool `json:"charging"`
    Health string `json:"health"`
}

// ProcessInfo describes an individual process.
type ProcessInfo struct {
    PID int `json:"pid"`
    Name string `json:"name"`
    CPUPct float64 `json:"cpu_pct"`
    MemMB float64 `json:"mem_mb"`
}

// StatusSnapshot includes usable partial results even when another probe fails.
type StatusSnapshot struct {
    Type string `json:"type"`
    TS int64 `json:"ts"`
    CPU CPUInfo `json:"cpu"`
    Memory MemoryInfo `json:"memory"`
    Disk []DiskInfo `json:"disk"`
    Network NetworkInfo `json:"network"`
    GPU *GPUInfo `json:"gpu"`
    Battery *BatteryInfo `json:"battery"`
    TopProcesses []ProcessInfo `json:"top_processes"`
}

var defaultCollector = newCollector(nil)

// CollectSnapshot collects a single snapshot within the frame deadline.
func CollectSnapshot() StatusSnapshot {
    return defaultCollector.snapshot(context.Background())
}

func (c *collector) snapshot(parent context.Context) StatusSnapshot {
    ctx, cancel := context.WithTimeout(parent, frameTimeout)
    defer cancel()
    snap := StatusSnapshot{
        Type: "status", TS: time.Now().Unix(),
        CPU: CPUInfo{Cores: runtime.NumCPU(), Model: "unknown"},
        Memory: MemoryInfo{Pressure: "unknown"},
        Disk: make([]DiskInfo, 0), Network: NetworkInfo{Interface: "unknown"},
        TopProcesses: make([]ProcessInfo, 0),
    }
    // Each worker owns its values; only this goroutine mutates the frame. Buffered
    // delivery lets a cancelled probe finish without leaking a blocked sender.
    results := make(chan func(*StatusSnapshot), 6)
    go func() {
        cpu, processes := c.cpuInfo(ctx)
        results <- func(s *StatusSnapshot) { s.CPU, s.TopProcesses = cpu, processes }
    }()
    go func() { value := c.memoryInfo(ctx); results <- func(s *StatusSnapshot) { s.Memory = value } }()
    go func() { value := c.diskInfo(ctx); results <- func(s *StatusSnapshot) { s.Disk = value } }()
    go func() { value := c.networkInfo(ctx); results <- func(s *StatusSnapshot) { s.Network = value } }()
    go func() { value := c.gpuInfo(ctx); results <- func(s *StatusSnapshot) { s.GPU = value } }()
    go func() { value := c.batteryInfo(ctx); results <- func(s *StatusSnapshot) { s.Battery = value } }()
    for remaining := 6; remaining > 0; remaining-- {
        select {
        case apply := <-results: apply(&snap)
        case <-ctx.Done(): return snap
        }
    }
    return snap
}

// StreamStatus streams newline-delimited JSON; termination cancels live probes.
func StreamStatus(interval time.Duration, once bool) error {
    ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
    defer stop()
    return streamStatus(ctx, defaultCollector, interval, once, os.Stdout)
}

func streamStatus(ctx context.Context, c *collector, interval time.Duration, once bool, output io.Writer) error {
    if interval <= 0 { interval = time.Second }
    encoder := json.NewEncoder(output)
    for {
        if ctx.Err() != nil { return nil }
        snap := c.snapshot(ctx)
        if ctx.Err() != nil { return nil }
        if err := encoder.Encode(snap); err != nil { return err }
        if once { return nil }
        timer := time.NewTimer(interval)
        select {
        case <-ctx.Done(): timer.Stop(); return nil
        case <-timer.C:
        }
    }
}
