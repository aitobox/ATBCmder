//go:build linux

package status

import (
	"context"
	"math"
	"os"
	"runtime"
	"strconv"
	"time"
)

const baselineSampleDelay = 100 * time.Millisecond

// linuxClockTicks is USER_HZ, which the kernel fixes at 100 for /proc on
// every mainstream architecture.
const linuxClockTicks = 100

func (c *collector) scanLinuxProcesses(ctx context.Context) ([]linuxProcSample, time.Time, bool) {
	if ctx.Err() != nil {
		return nil, time.Time{}, false
	}
	entries, err := os.ReadDir(c.linuxPath("proc"))
	if err != nil {
		return nil, time.Time{}, false
	}
	pageSize := int64(os.Getpagesize())
	samples := make([]linuxProcSample, 0, len(entries))
	for i, entry := range entries {
		if i&31 == 0 && ctx.Err() != nil {
			return nil, time.Time{}, false
		}
		pid, err := strconv.Atoi(entry.Name())
		if err != nil || pid <= 0 {
			continue
		}
		stat, err1 := c.readLinuxFile("proc", entry.Name(), "stat")
		statm, err2 := c.readLinuxFile("proc", entry.Name(), "statm")
		if err1 != nil || err2 != nil { // the process exited between listing and reading
			continue
		}
		if sample, ok := parseProcPIDStatAndStatm(pid, stat, statm, pageSize); ok {
			samples = append(samples, sample)
		}
	}
	return samples, time.Now(), len(samples) > 0
}

func (c *collector) collectNativeProcesses(ctx context.Context) ([]ProcessInfo, float64, bool) {
	if ctx.Err() != nil {
		return nil, 0, false
	}
	c.procs.Lock()
	defer c.procs.Unlock()
	if c.procs.samples == nil {
		c.procs.samples = make(map[int]rawProcSample)
	}
	if c.procs.cachedCPU == nil {
		c.procs.cachedCPU = make(map[int]float64)
	}

	prevSamples, prevAt := c.procs.samples, c.procs.lastAt
	if prevAt.IsZero() {
		first, at, ok := c.scanLinuxProcesses(ctx)
		if !ok {
			return nil, 0, false
		}
		timer := time.NewTimer(baselineSampleDelay)
		select {
		case <-ctx.Done():
			timer.Stop()
			return nil, 0, false
		case <-timer.C:
		}
		prevSamples = make(map[int]rawProcSample, len(first))
		for _, e := range first {
			prevSamples[e.sample.pid] = e.sample
		}
		prevAt = at
	}
	current, currAt, ok := c.scanLinuxProcesses(ctx)
	if !ok {
		return nil, 0, false
	}

	elapsedNS := currAt.Sub(prevAt).Nanoseconds()
	tickToNS := float64(time.Second) / linuxClockTicks
	maxPct := float64(runtime.NumCPU()) * 100.0
	if maxPct <= 0 {
		maxPct = 100.0
	}
	fresh := elapsedNS >= 50_000_000
	all := make([]ProcessInfo, 0, len(current))
	names := make(map[int]string, len(current))
	nextSamples := make(map[int]rawProcSample, len(current))
	nextCPU := make(map[int]float64, len(current))
	sumCPU := 0.0
	for _, e := range current {
		prev, okPrev := prevSamples[e.sample.pid]
		cpuPct := 0.0
		if fresh {
			cpuPct = computeProcessCPUPct(prev, e.sample, okPrev, elapsedNS, tickToNS, maxPct)
		} else if okPrev && prev.startSec == e.sample.startSec {
			cpuPct = c.procs.cachedCPU[e.sample.pid]
		}
		sumCPU += cpuPct
		nextSamples[e.sample.pid], nextCPU[e.sample.pid] = e.sample, cpuPct
		names[e.sample.pid] = e.name
		all = append(all, ProcessInfo{PID: e.sample.pid, Name: e.name, CPUPct: cpuPct,
			MemMB: math.Round(float64(e.rssBytes)/(1024*1024)*10) / 10})
	}
	if ctx.Err() != nil {
		return nil, 0, false
	}
	if fresh {
		c.procs.samples, c.procs.cachedCPU, c.procs.lastAt = nextSamples, nextCPU, currAt
	}
	selected := selectTopProcesses(all, topProcessSelectionLimit, topProcessSelectionLimit)
	for i := range selected {
		pid := selected[i].PID
		cmdline, _ := c.readLinuxFile("proc", strconv.Itoa(pid), "cmdline")
		selected[i].Name = processNameFromCmdline(names[pid], cmdline)
	}
	return selected, sumCPU, true
}
