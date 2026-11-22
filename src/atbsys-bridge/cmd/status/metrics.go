package status

import (
	"cmp"
	"context"
	"encoding/json"
	"math"
	"os"
	"path/filepath"
	"regexp"
	"runtime"
	"slices"
	"strconv"
	"strings"
	"time"
)

var (
	rePct      = regexp.MustCompile(`(\d+)%`)
	reGPUModel = regexp.MustCompile(`"model"\s*=\s*"([^"\n]+)"`)
	reGPUUsage = regexp.MustCompile(`"Device Utilization %"\s*=\s*([0-9.]+)`)
)

func roundGB(bytes float64) float64 { return math.Round(bytes/(1024*1024*1024)*10) / 10 }

func (c *collector) model(ctx context.Context) string {
	return c.cpuModel.get(ctx, staticTTL, func(ctx context.Context) string {
		out, err := c.probe(ctx, "/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string")
		if err != nil {
			return ""
		}
		return strings.TrimSpace(string(out))
	})
}

func (c *collector) cpuInfo(ctx context.Context) (CPUInfo, []ProcessInfo) {
	info := CPUInfo{Cores: runtime.NumCPU(), Model: "unknown"}
	if model := c.model(ctx); model != "" {
		info.Model = model
	}
	procs, sum, processOK := c.processes(ctx)
	if usage, ok := getSystemCPUUsage(); ok {
		info.Usage, info.Available = usage, true
	} else if processOK && info.Cores > 0 {
		info.Usage, info.Available = sum/float64(info.Cores), true
	}
	info.Usage = math.Round(math.Max(0, math.Min(info.Usage, 100))*10) / 10
	return info, procs
}

const topProcessSelectionLimit = 15

func isSandboxedProcessEnv() bool {
	return runtime.GOOS == "darwin" && (os.Getenv("APP_SANDBOX_CONTAINER_ID") != "" || strings.Contains(os.Getenv("HOME"), "/Library/Containers/"))
}

func computeProcessCPUPct(prev, curr rawProcSample, okPrev bool, elapsedNS int64, tickToNS float64, maxPct float64) float64 {
	if !okPrev || elapsedNS < 50_000_000 || tickToNS <= 0 || maxPct <= 0 {
		return 0.0
	}
	if curr.pid != prev.pid || curr.startSec != prev.startSec || curr.startUsec != prev.startUsec {
		return 0.0
	}
	if curr.totalTicks < prev.totalTicks {
		return 0.0
	}
	deltaNS := float64(curr.totalTicks-prev.totalTicks) * tickToNS
	pct := (deltaNS / float64(elapsedNS)) * 100.0
	if math.IsNaN(pct) || math.IsInf(pct, 0) || pct <= 0 {
		return 0.0
	}
	if pct > maxPct {
		pct = maxPct
	}
	return math.Round(pct*10) / 10
}

func compareByCPU(a, b ProcessInfo) int {
	if c := cmp.Compare(b.CPUPct, a.CPUPct); c != 0 {
		return c
	}
	if c := cmp.Compare(b.MemMB, a.MemMB); c != 0 {
		return c
	}
	return cmp.Compare(a.PID, b.PID)
}

func compareByMem(a, b ProcessInfo) int {
	if c := cmp.Compare(b.MemMB, a.MemMB); c != 0 {
		return c
	}
	if c := cmp.Compare(b.CPUPct, a.CPUPct); c != 0 {
		return c
	}
	return cmp.Compare(a.PID, b.PID)
}

func selectTopProcesses(all []ProcessInfo, cpuLimit, memLimit int) []ProcessInfo {
	if len(all) == 0 || (cpuLimit <= 0 && memLimit <= 0) {
		return make([]ProcessInfo, 0)
	}
	byCPU := slices.Clone(all)
	slices.SortFunc(byCPU, compareByCPU)

	byMem := slices.Clone(all)
	slices.SortFunc(byMem, compareByMem)

	limitCap := 0
	if cpuLimit > 0 {
		limitCap += cpuLimit
	}
	if memLimit > 0 {
		limitCap += memLimit
	}
	if limitCap > len(all) {
		limitCap = len(all)
	}

	seen := make(map[int]struct{}, limitCap)
	merged := make([]ProcessInfo, 0, limitCap)
	addTop := func(sorted []ProcessInfo, limit int) {
		if limit <= 0 {
			return
		}
		if limit > len(sorted) {
			limit = len(sorted)
		}
		for _, p := range sorted[:limit] {
			if _, exists := seen[p.PID]; exists {
				continue
			}
			seen[p.PID] = struct{}{}
			merged = append(merged, p)
		}
	}
	addTop(byCPU, cpuLimit)
	addTop(byMem, memLimit)
	slices.SortFunc(merged, compareByCPU)
	return merged
}

func (c *collector) processes(ctx context.Context) ([]ProcessInfo, float64, bool) {
	if isSandboxedProcessEnv() && c.nativeProcesses != nil {
		procs, total, ok := c.nativeProcesses(ctx)
		if procs == nil {
			procs = make([]ProcessInfo, 0)
		}
		return procs, total, ok
	}

	out, err := c.probe(ctx, "/bin/ps", "-arcwwwxo", "pid,%cpu,rss,comm")
	if err == nil {
		allProcs := make([]ProcessInfo, 0, 64)
		totalCPU := 0.0
		valid := false
		for _, line := range strings.Split(string(out), "\n") {
			fields := strings.Fields(line)
			if len(fields) < 4 {
				continue
			}
			pid, err1 := strconv.Atoi(fields[0])
			cpu, err2 := strconv.ParseFloat(fields[1], 64)
			rss, err3 := strconv.ParseInt(fields[2], 10, 64)
			if err1 != nil || err2 != nil || err3 != nil || pid <= 0 || cpu < 0 || rss < 0 || math.IsNaN(cpu) || math.IsInf(cpu, 0) {
				continue
			}
			valid = true
			totalCPU += cpu
			allProcs = append(allProcs, ProcessInfo{
				PID:    pid,
				Name:   filepath.Base(strings.Join(fields[3:], " ")),
				CPUPct: math.Round(cpu*10) / 10,
				MemMB:  math.Round(float64(rss)/1024*10) / 10,
			})
		}
		if valid {
			return selectTopProcesses(allProcs, topProcessSelectionLimit, topProcessSelectionLimit), totalCPU, true
		}
	}

	if ctx.Err() == nil && c.nativeProcesses != nil {
		procs, total, ok := c.nativeProcesses(ctx)
		if procs == nil {
			procs = make([]ProcessInfo, 0)
		}
		return procs, total, ok
	}
	return make([]ProcessInfo, 0), 0, false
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

func vmStatValue(line string) (int64, bool) {
	_, raw, ok := strings.Cut(line, ":")
	if !ok {
		return 0, false
	}
	value, err := strconv.ParseInt(strings.TrimSuffix(strings.TrimSpace(raw), "."), 10, 64)
	return value, err == nil && value >= 0
}

func parseVmStatValue(line string) int64 { value, _ := vmStatValue(line); return value }

func (c *collector) diskInfo(ctx context.Context) []DiskInfo {
	out, err := c.probe(ctx, "/bin/df", "-k")
	if err != nil {
		return make([]DiskInfo, 0)
	}
	return parseDiskInfo(out)
}

// parseDiskInfo preserves the actual Available column. APFS Data Used alone
// excludes sibling volumes and must never be subtracted from container capacity.
func parseDiskInfo(out []byte) []DiskInfo {
	disks := make([]DiskInfo, 0)
	type entry struct {
		blocks, available int64
		mount             string
	}
	entries := make([]entry, 0)
	var data *entry
	for _, line := range strings.Split(string(out), "\n") {
		fields := strings.Fields(line)
		if len(fields) < 9 {
			continue
		}
		blocks, err1 := strconv.ParseInt(fields[1], 10, 64)
		available, err2 := strconv.ParseInt(fields[3], 10, 64)
		if err1 != nil || err2 != nil || blocks <= 0 || available < 0 || available > blocks {
			continue
		}
		current := entry{blocks: blocks, available: available, mount: strings.Join(fields[8:], " ")}
		if current.mount == "/System/Volumes/Data" {
			copy := current
			data = &copy
		}
		entries = append(entries, current)
	}
	for _, current := range entries {
		mount := current.mount
		if mount == "/" {
			if data != nil {
				current = *data
			}
		} else if strings.HasPrefix(mount, "/Volumes/") {
			switch strings.TrimPrefix(mount, "/Volumes/") {
			case "Recovery", "VM", "Preboot", "Update":
				continue
			}
		} else {
			continue
		}
		disks = append(disks, DiskInfo{Mount: mount,
			UsedGB:  roundGB(float64(current.blocks-current.available) * 1024),
			TotalGB: roundGB(float64(current.blocks) * 1024), FreeGB: roundGB(float64(current.available) * 1024), FreeKind: "available"})
	}
	return disks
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

// Link rows may omit Address entirely (utun, lo0). Locate counter columns from
// the right-hand header offsets instead of assuming a MAC and eleven fields.
func parseNetworkCounters(out []byte) map[string]networkCounter {
	result := make(map[string]networkCounter)
	var header []string
	rxIndex, txIndex := -1, -1
	for _, line := range strings.Split(string(out), "\n") {
		fields := strings.Fields(line)
		if len(fields) == 0 {
			continue
		}
		if fields[0] == "Name" {
			header = fields
			for index, name := range header {
				if name == "Ibytes" {
					rxIndex = index
				}
				if name == "Obytes" {
					txIndex = index
				}
			}
			continue
		}
		if len(fields) < 3 || rxIndex < 0 || txIndex < 0 || !strings.HasPrefix(fields[2], "<Link#") {
			continue
		}
		rxAt, txAt := len(fields)-(len(header)-rxIndex), len(fields)-(len(header)-txIndex)
		if rxAt < 3 || txAt < 3 || rxAt >= len(fields) || txAt >= len(fields) {
			continue
		}
		rx, err1 := strconv.ParseInt(fields[rxAt], 10, 64)
		tx, err2 := strconv.ParseInt(fields[txAt], 10, 64)
		if err1 != nil || err2 != nil || rx < 0 || tx < 0 {
			continue
		}
		result[strings.TrimSuffix(fields[0], "*")] = networkCounter{rx: rx, tx: tx}
	}
	return result
}

func (c *collector) sampleNetwork(iface string, counters map[string]networkCounter, now time.Time) NetworkInfo {
	c.networkMu.Lock()
	defer c.networkMu.Unlock()
	if iface == "" {
		iface = "unknown"
	}
	info := NetworkInfo{Interface: iface}
	current, ok := counters[iface]
	if !ok {
		return info
	} // Failed reads never overwrite a successful baseline.
	info.Available = true
	previous, hasPrevious := c.previous[iface]
	if hasPrevious && c.lastInterface == iface {
		elapsed := now.Sub(previous.at).Seconds()
		if elapsed >= 0.05 {
			if current.rx >= previous.counter.rx {
				info.RxBps = int64(float64(current.rx-previous.counter.rx) / elapsed)
			}
			if current.tx >= previous.counter.tx {
				info.TxBps = int64(float64(current.tx-previous.counter.tx) / elapsed)
			}
		}
	}
	// Keep successful per-interface baselines and avoid retaining disappeared
	// interfaces forever. Only the routed interface is reported, never summed.
	next := make(map[string]networkSample, len(counters))
	for name, counter := range counters {
		next[name] = networkSample{counter: counter, at: now}
	}
	c.previous, c.lastInterface = next, iface
	return info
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

func parseGPUInfo(out []byte) *GPUInfo {
	info := &GPUInfo{}
	if match := reGPUModel.FindSubmatch(out); len(match) == 2 {
		info.Model = string(match[1])
	}
	if match := reGPUUsage.FindSubmatch(out); len(match) == 2 {
		value, err := strconv.ParseFloat(string(match[1]), 64)
		if err == nil && value >= 0 && value <= 100 {
			info.Usage, info.UsageAvailable = value, true
		}
	}
	if info.Model == "" && !info.UsageAvailable {
		return nil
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

func parseBatteryInfo(out []byte, health string) *BatteryInfo {
	text := string(out)
	if !strings.Contains(text, "InternalBattery") {
		return nil
	}
	match := rePct.FindStringSubmatch(text)
	if len(match) != 2 {
		return nil
	}
	pct, err := strconv.Atoi(match[1])
	if err != nil || pct < 0 || pct > 100 {
		return nil
	}
	if health == "" {
		health = "unknown"
	}
	charging := strings.Contains(text, "charging") && !strings.Contains(text, "not charging") && !strings.Contains(text, "discharging")
	return &BatteryInfo{Pct: pct, Charging: charging, Health: health}
}

func parseBatteryHealth(out []byte) string {
	var data struct {
		Power []struct {
			Health struct {
				Condition string `json:"sppower_battery_health"`
			} `json:"sppower_battery_health_info"`
		} `json:"SPPowerDataType"`
	}
	if err := json.Unmarshal(out, &data); err != nil {
		return "unknown"
	}
	for _, power := range data.Power {
		switch strings.ToLower(strings.TrimSpace(power.Health.Condition)) {
		case "good", "normal":
			return "normal"
		case "service recommended", "service battery", "check battery":
			return "service_recommended"
		case "replace soon":
			return "replace_soon"
		case "replace now":
			return "replace_now"
		}
	}
	return "unknown"
}
