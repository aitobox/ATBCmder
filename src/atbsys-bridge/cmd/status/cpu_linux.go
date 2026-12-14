//go:build linux

package status

import (
	"os"
	"sync"
	"time"
)

// linuxProcStatPath is a variable so tests can point it at a fixture.
var linuxProcStatPath = "/proc/stat"

var linuxCPUTracker = struct {
	sync.Mutex
	last  procCPUTimes
	valid bool
}{}

func readLinuxCPUTimes() (procCPUTimes, bool) {
	data, err := os.ReadFile(linuxProcStatPath)
	if err != nil {
		return procCPUTimes{}, false
	}
	return parseProcStatCPU(data)
}

// getSystemCPUUsage measures busy jiffies since the previous call. The first
// call takes a short 100ms delta so a one-shot snapshot is still realistic.
func getSystemCPUUsage() (float64, bool) {
	linuxCPUTracker.Lock()
	defer linuxCPUTracker.Unlock()
	curr, ok := readLinuxCPUTimes()
	if !ok {
		return 0, false
	}
	prev := linuxCPUTracker.last
	if !linuxCPUTracker.valid || curr.total < prev.total {
		prev = curr
		time.Sleep(100 * time.Millisecond)
		if curr, ok = readLinuxCPUTimes(); !ok {
			return 0, false
		}
	}
	linuxCPUTracker.last, linuxCPUTracker.valid = curr, true
	return cpuUsageBetween(prev, curr)
}
