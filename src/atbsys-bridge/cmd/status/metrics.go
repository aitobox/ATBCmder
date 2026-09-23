package status

import (
	"math"
	"os/exec"
	"path/filepath"
	"regexp"
	"runtime"
	"strconv"
	"strings"
	"sync"
	"time"
)

var (
	rePct    = regexp.MustCompile(`(\d+)%`)
	netTrack = struct {
		sync.Mutex
		lastTime  time.Time
		lastIface string
		lastRx    int64
		lastTx    int64
	}{}
)

// getCPUInfo collects CPU cores, model, and system-wide usage percentage.
func getCPUInfo() (CPUInfo, []ProcessInfo) {
	cores := runtime.NumCPU()
	model := "Apple Silicon"

	if out, err := exec.Command("sysctl", "-n", "machdep.cpu.brand_string").Output(); err == nil {
		m := strings.TrimSpace(string(out))
		if m != "" {
			model = m
		}
	}

	procs, totalCPUSum := getProcessesAndCPUSum()

	var usage float64
	if machUsage, ok := getSystemCPUUsage(); ok {
		usage = machUsage
	} else if cores > 0 {
		// Fallback to summing processes if Mach statistics are unavailable
		usage = totalCPUSum / float64(cores)
	}

	if usage > 100.0 {
		usage = 100.0
	}
	if usage < 0.0 {
		usage = 0.0
	}
	usage = math.Round(usage*10) / 10

	return CPUInfo{
		Usage: usage,
		Cores: cores,
		Model: model,
	}, procs
}

// getProcessesAndCPUSum parses ps output for top processes and cumulative CPU usage.
func getProcessesAndCPUSum() ([]ProcessInfo, float64) {
	procs := make([]ProcessInfo, 0)
	totalCPU := 0.0

	out, err := exec.Command("ps", "-arcwwwxo", "pid,%cpu,rss,comm").Output()
	if err != nil {
		return procs, totalCPU
	}

	lines := strings.Split(string(out), "\n")
	if len(lines) < 2 {
		return procs, totalCPU
	}

	// Skip header line
	for _, line := range lines[1:] {
		fields := strings.Fields(line)
		if len(fields) < 4 {
			continue
		}

		pid, err1 := strconv.Atoi(fields[0])
		cpu, err2 := strconv.ParseFloat(fields[1], 64)
		rss, err3 := strconv.ParseInt(fields[2], 10, 64)
		if err1 != nil || err2 != nil || err3 != nil {
			continue
		}

		totalCPU += cpu

		if len(procs) < 10 {
			comm := strings.Join(fields[3:], " ")
			name := filepath.Base(comm)
			procs = append(procs, ProcessInfo{
				PID:    pid,
				Name:   name,
				CPUPct: math.Round(cpu*10) / 10,
				MemMB:  math.Round((float64(rss)/1024.0)*10) / 10,
			})
		}
	}

	return procs, totalCPU
}

// getMemoryInfo collects memory stats using sysctl and vm_stat.
func getMemoryInfo() MemoryInfo {
	totalGB := 0.0
	usedGB := 0.0
	pressure := "nominal"

	if out, err := exec.Command("sysctl", "-n", "hw.memsize").Output(); err == nil {
		if bytes, err := strconv.ParseInt(strings.TrimSpace(string(out)), 10, 64); err == nil {
			totalGB = math.Round(float64(bytes)/(1024*1024*1024)*10) / 10
		}
	}

	if out, err := exec.Command("vm_stat").Output(); err == nil {
		pageSize := int64(16384)
		if runtime.GOARCH == "amd64" {
			pageSize = 4096
		}

		lines := strings.Split(string(out), "\n")
		var active, wired, compressor int64

		for _, line := range lines {
			line = strings.TrimSpace(line)
			if strings.HasPrefix(line, "Mach Virtual Memory Statistics:") {
				if idx := strings.Index(line, "page size of "); idx != -1 {
					rest := line[idx+len("page size of "):]
					if endIdx := strings.Index(rest, " bytes"); endIdx != -1 {
						if sz, err := strconv.ParseInt(rest[:endIdx], 10, 64); err == nil && sz > 0 {
							pageSize = sz
						}
					}
				}
			} else if strings.HasPrefix(line, "Pages active:") {
				active = parseVmStatValue(line)
			} else if strings.HasPrefix(line, "Pages wired down:") {
				wired = parseVmStatValue(line)
			} else if strings.HasPrefix(line, "Pages occupied by compressor:") {
				compressor = parseVmStatValue(line)
			}
		}

		usedBytes := (active + wired + compressor) * pageSize
		usedGB = math.Round(float64(usedBytes)/(1024*1024*1024)*10) / 10
	}

	if out, err := exec.Command("sysctl", "-n", "kern.memorystatus_vm_pressure_level").Output(); err == nil {
		val := strings.TrimSpace(string(out))
		switch val {
		case "1":
			pressure = "nominal"
		case "2":
			pressure = "warn"
		case "4":
			pressure = "critical"
		default:
			pressure = "nominal"
		}
	}

	return MemoryInfo{
		UsedGB:   usedGB,
		TotalGB:  totalGB,
		Pressure: pressure,
	}
}

func parseVmStatValue(line string) int64 {
	parts := strings.Split(line, ":")
	if len(parts) < 2 {
		return 0
	}
	valStr := strings.TrimSpace(parts[1])
	valStr = strings.TrimSuffix(valStr, ".")
	val, _ := strconv.ParseInt(valStr, 10, 64)
	return val
}

// getDiskInfo collects filesystem mounts and usage via df -k.
func getDiskInfo() []DiskInfo {
	disks := make([]DiskInfo, 0)
	out, err := exec.Command("df", "-k").Output()
	if err != nil {
		return disks
	}

	lines := strings.Split(string(out), "\n")
	if len(lines) < 2 {
		return disks
	}

	var dataBlocks, dataUsed int64
	hasDataVolume := false

	type dfEntry struct {
		blocks int64
		used   int64
		mount  string
	}
	var entries []dfEntry

	for _, line := range lines[1:] {
		fields := strings.Fields(line)
		if len(fields) < 9 {
			continue
		}

		blocks, err1 := strconv.ParseInt(fields[1], 10, 64)
		used, err2 := strconv.ParseInt(fields[2], 10, 64)
		mount := strings.Join(fields[8:], " ")
		if err1 != nil || err2 != nil {
			continue
		}

		if mount == "/System/Volumes/Data" {
			dataBlocks = blocks
			dataUsed = used
			hasDataVolume = true
		}
		entries = append(entries, dfEntry{blocks: blocks, used: used, mount: mount})
	}

	for _, e := range entries {
		if e.mount == "/" {
			b := e.blocks
			u := e.used
			if hasDataVolume {
				b = dataBlocks
				u = dataUsed
			}
			totalGB := math.Round(float64(b*1024)/(1024*1024*1024)*10) / 10
			usedGB := math.Round(float64(u*1024)/(1024*1024*1024)*10) / 10
			disks = append(disks, DiskInfo{
				Mount:   "/",
				UsedGB:  usedGB,
				TotalGB: totalGB,
			})
		} else if strings.HasPrefix(e.mount, "/Volumes/") {
			volName := strings.TrimPrefix(e.mount, "/Volumes/")
			if volName == "Recovery" || volName == "VM" || volName == "Preboot" || volName == "Update" {
				continue
			}
			totalGB := math.Round(float64(e.blocks*1024)/(1024*1024*1024)*10) / 10
			usedGB := math.Round(float64(e.used*1024)/(1024*1024*1024)*10) / 10
			disks = append(disks, DiskInfo{
				Mount:   e.mount,
				UsedGB:  usedGB,
				TotalGB: totalGB,
			})
		}
	}

	return disks
}

// getNetworkInfo resolves the active interface and calculates rx/tx bps.
func getNetworkInfo() NetworkInfo {
	iface := "en0"
	if out, err := exec.Command("route", "-n", "get", "default").Output(); err == nil {
		for _, line := range strings.Split(string(out), "\n") {
			line = strings.TrimSpace(line)
			if strings.HasPrefix(line, "interface:") {
				parts := strings.Fields(line)
				if len(parts) >= 2 {
					iface = parts[1]
				}
				break
			}
		}
	}

	var curRx, curTx int64
	if out, err := exec.Command("netstat", "-ib", "-n").Output(); err == nil {
		lines := strings.Split(string(out), "\n")
		for _, line := range lines {
			fields := strings.Fields(line)
			if len(fields) >= 11 && fields[0] == iface && strings.Contains(fields[2], "Link") {
				rx, err1 := strconv.ParseInt(fields[6], 10, 64)
				tx, err2 := strconv.ParseInt(fields[9], 10, 64)
				if err1 == nil && err2 == nil {
					curRx = rx
					curTx = tx
					break
				}
			}
		}
	}

	netTrack.Lock()
	defer netTrack.Unlock()

	var rxBps, txBps int64
	now := time.Now()

	// If interface changed, reset baseline without delta spike
	if netTrack.lastIface != iface {
		netTrack.lastIface = iface
		netTrack.lastTime = now
		netTrack.lastRx = curRx
		netTrack.lastTx = curTx
		return NetworkInfo{
			RxBps:     0,
			TxBps:     0,
			Interface: iface,
		}
	}

	if !netTrack.lastTime.IsZero() && curRx > 0 && curTx > 0 {
		elapsed := now.Sub(netTrack.lastTime).Seconds()
		if elapsed > 0.05 {
			dRx := curRx - netTrack.lastRx
			dTx := curTx - netTrack.lastTx
			if dRx >= 0 {
				rxBps = int64(float64(dRx) / elapsed)
			}
			if dTx >= 0 {
				txBps = int64(float64(dTx) / elapsed)
			}
		}
	}
	netTrack.lastTime = now
	netTrack.lastRx = curRx
	netTrack.lastTx = curTx

	return NetworkInfo{
		RxBps:     rxBps,
		TxBps:     txBps,
		Interface: iface,
	}
}

// getGPUInfo retrieves the GPU model.
func getGPUInfo() *GPUInfo {
	model := ""
	if out, err := exec.Command("ioreg", "-r", "-d", "1", "-c", "IOAccelerator").Output(); err == nil {
		for _, line := range strings.Split(string(out), "\n") {
			line = strings.TrimSpace(line)
			if strings.HasPrefix(line, "\"model\" = \"") {
				val := strings.TrimPrefix(line, "\"model\" = \"")
				val = strings.TrimSuffix(val, "\"")
				if val != "" {
					model = val
					break
				}
			}
		}
	}

	if model == "" {
		if out, err := exec.Command("sysctl", "-n", "machdep.cpu.brand_string").Output(); err == nil {
			m := strings.TrimSpace(string(out))
			if strings.HasPrefix(m, "Apple") {
				model = m
			}
		}
	}

	if model == "" {
		return nil
	}

	return &GPUInfo{
		Usage: 0.0,
		Model: model,
	}
}

// getBatteryInfo checks battery percentage and charging state via pmset.
func getBatteryInfo() *BatteryInfo {
	out, err := exec.Command("pmset", "-g", "batt").Output()
	if err != nil {
		return nil
	}
	s := string(out)
	if !strings.Contains(s, "InternalBattery") && !strings.Contains(s, "Battery Power") {
		return nil
	}

	matches := rePct.FindStringSubmatch(s)
	if len(matches) < 2 {
		return nil
	}
	pct, err := strconv.Atoi(matches[1])
	if err != nil {
		return nil
	}

	charging := strings.Contains(s, "charging") && !strings.Contains(s, "not charging") && !strings.Contains(s, "discharging")

	return &BatteryInfo{
		Pct:      pct,
		Charging: charging,
		Health:   "normal",
	}
}
