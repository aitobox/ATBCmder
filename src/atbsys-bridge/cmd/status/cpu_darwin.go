//go:build darwin && cgo

package status

/*
#include <mach/mach_init.h>
#include <mach/mach_host.h>
#include <mach/host_info.h>

static int get_cpu_ticks(unsigned long *user, unsigned long *system, unsigned long *idle, unsigned long *nice) {
    host_cpu_load_info_data_t cpuinfo;
    mach_msg_type_number_t count = HOST_CPU_LOAD_INFO_COUNT;
    kern_return_t kr = host_statistics(mach_host_self(), HOST_CPU_LOAD_INFO, (host_info_t)&cpuinfo, &count);
    if (kr != KERN_SUCCESS) {
        return -1;
    }
    *user = (unsigned long)cpuinfo.cpu_ticks[CPU_STATE_USER];
    *system = (unsigned long)cpuinfo.cpu_ticks[CPU_STATE_SYSTEM];
    *idle = (unsigned long)cpuinfo.cpu_ticks[CPU_STATE_IDLE];
    *nice = (unsigned long)cpuinfo.cpu_ticks[CPU_STATE_NICE];
    return 0;
}
*/
import "C"
import (
	"sync"
	"time"
)

var cpuTracker = struct {
	sync.Mutex
	lastUser   uint32
	lastSystem uint32
	lastIdle   uint32
	lastNice   uint32
	lastSample time.Time
}{}

func getHostCPUTicks() (u, s, i, n uint32, ok bool) {
	var cu, cs, ci, cn C.ulong
	if C.get_cpu_ticks(&cu, &cs, &ci, &cn) != 0 {
		return 0, 0, 0, 0, false
	}
	return uint32(cu), uint32(cs), uint32(ci), uint32(cn), true
}

// getSystemCPUUsage calculates accurate system-wide CPU load percentage using Mach host statistics.
// This is permitted in macOS App Sandbox and has zero subprocess overhead.
func getSystemCPUUsage() (float64, bool) {
	u2, s2, i2, n2, ok := getHostCPUTicks()
	if !ok {
		return 0.0, false
	}

	cpuTracker.Lock()
	defer cpuTracker.Unlock()

	// If first call or no baseline, sample a brief 100ms delta so one-shot status snapshot has immediate realistic data
	if cpuTracker.lastSample.IsZero() {
		time.Sleep(100 * time.Millisecond)
		u3, s3, i3, n3, ok2 := getHostCPUTicks()
		if !ok2 {
			return 0.0, false
		}
		cpuTracker.lastUser = u3
		cpuTracker.lastSystem = s3
		cpuTracker.lastIdle = i3
		cpuTracker.lastNice = n3
		cpuTracker.lastSample = time.Now()

		// uint32 subtraction handles 32-bit Mach natural_t wraparound cleanly
		du := float64(u3 - u2)
		ds := float64(s3 - s2)
		di := float64(i3 - i2)
		dn := float64(n3 - n2)
		tot := du + ds + di + dn
		if tot <= 0 {
			return 0.0, true
		}
		pct := ((du + ds + dn) / tot) * 100.0
		return pct, true
	}

	// uint32 subtraction handles 32-bit Mach natural_t wraparound cleanly
	du := float64(u2 - cpuTracker.lastUser)
	ds := float64(s2 - cpuTracker.lastSystem)
	di := float64(i2 - cpuTracker.lastIdle)
	dn := float64(n2 - cpuTracker.lastNice)

	cpuTracker.lastUser = u2
	cpuTracker.lastSystem = s2
	cpuTracker.lastIdle = i2
	cpuTracker.lastNice = n2
	cpuTracker.lastSample = time.Now()

	tot := du + ds + di + dn
	if tot <= 0 {
		return 0.0, true
	}
	pct := ((du + ds + dn) / tot) * 100.0
	return pct, true
}
