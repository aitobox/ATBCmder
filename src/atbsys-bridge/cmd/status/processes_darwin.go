//go:build darwin && cgo

package status

/*
#include <errno.h>
#include <libproc.h>
#include <mach/mach_time.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/sysctl.h>
#include <unistd.h>

typedef struct {
	uint64_t resident_bytes;
	uint64_t total_ticks;
	uint64_t start_sec;
	uint64_t start_usec;
	char name[2 * MAXCOMLEN + 1];
	char comm[MAXCOMLEN + 1];
} raw_proc_info;

static int list_uid_pids(uid_t uid, pid_t **out_pids, size_t *out_count) {
	*out_pids = NULL;
	*out_count = 0;

	int mib[4] = {CTL_KERN, KERN_PROC, KERN_PROC_UID, (int)uid};
	struct kinfo_proc *buf = NULL;
	size_t buf_len = 0;

	for (int attempt = 0; attempt < 4; attempt++) {
		size_t needed = 0;
		if (sysctl(mib, 4, NULL, &needed, NULL, 0) != 0) {
			return -1;
		}
		if (needed == 0) {
			return 0;
		}
		size_t headroom = needed / 4;
		size_t min_headroom = 16 * sizeof(struct kinfo_proc);
		if (headroom < min_headroom) {
			headroom = min_headroom;
		}
		if (needed > SIZE_MAX - headroom) {
			return -1;
		}
		size_t alloc_len = needed + headroom;
		buf = (struct kinfo_proc *)malloc(alloc_len);
		if (buf == NULL) {
			return -1;
		}
		buf_len = alloc_len;
		if (sysctl(mib, 4, buf, &buf_len, NULL, 0) == 0) {
			break;
		}
		int err = errno;
		free(buf);
		buf = NULL;
		if (err != ENOMEM || attempt == 3) {
			return -1;
		}
	}

	size_t n = buf_len / sizeof(struct kinfo_proc);
	if (n == 0) {
		free(buf);
		return 0;
	}

	pid_t *pids = (pid_t *)malloc(n * sizeof(pid_t));
	if (pids == NULL) {
		free(buf);
		return -1;
	}
	size_t valid = 0;
	for (size_t i = 0; i < n; i++) {
		pid_t pid = buf[i].kp_proc.p_pid;
		if (pid > 0) {
			pids[valid++] = pid;
		}
	}
	free(buf);
	if (valid == 0) {
		free(pids);
		return 0;
	}
	*out_pids = pids;
	*out_count = valid;
	return 0;
}

static int read_proc_taskallinfo(pid_t pid, raw_proc_info *out) {
	struct proc_taskallinfo info;
	memset(&info, 0, sizeof(info));
	int ret = proc_pidinfo((int)pid, PROC_PIDTASKALLINFO, 0, &info, (int)sizeof(info));
	if (ret < (int)sizeof(info)) {
		return -1;
	}
	out->resident_bytes = info.ptinfo.pti_resident_size;
	out->total_ticks = info.ptinfo.pti_total_user + info.ptinfo.pti_total_system;
	out->start_sec = info.pbsd.pbi_start_tvsec;
	out->start_usec = info.pbsd.pbi_start_tvusec;

	size_t name_len = strnlen(info.pbsd.pbi_name, sizeof(info.pbsd.pbi_name));
	memcpy(out->name, info.pbsd.pbi_name, name_len);
	out->name[name_len] = '\0';

	size_t comm_len = strnlen(info.pbsd.pbi_comm, sizeof(info.pbsd.pbi_comm));
	memcpy(out->comm, info.pbsd.pbi_comm, comm_len);
	out->comm[comm_len] = '\0';
	return 0;
}

static int read_proc_path(pid_t pid, char *buf, uint32_t buf_size) {
	if (buf == NULL || buf_size == 0) {
		return -1;
	}
	int ret = proc_pidpath((int)pid, buf, buf_size);
	if (ret <= 0) {
		return -1;
	}
	if ((uint32_t)ret >= buf_size) {
		buf[buf_size - 1] = '\0';
		return (int)(buf_size - 1);
	}
	buf[ret] = '\0';
	return ret;
}

static int read_mach_timebase(uint32_t *numer, uint32_t *denom) {
	mach_timebase_info_data_t tb;
	if (mach_timebase_info(&tb) != KERN_SUCCESS || tb.denom == 0) {
		return -1;
	}
	*numer = tb.numer;
	*denom = tb.denom;
	return 0;
}
*/
import "C"

import (
	"context"
	"fmt"
	"math"
	"path/filepath"
	"runtime"
	"strings"
	"sync"
	"time"
	"unsafe"
)

const baselineSampleDelay = 100 * time.Millisecond

var (
	machTimebaseOnce sync.Once
	machTickToNS     = 1.0
)

func getMachTickToNS() float64 {
	machTimebaseOnce.Do(func() {
		var numer, denom C.uint32_t
		if C.read_mach_timebase(&numer, &denom) == 0 && denom > 0 {
			machTickToNS = float64(numer) / float64(denom)
		}
	})
	return machTickToNS
}

type darwinProcScan struct {
	sample       rawProcSample
	memMB        float64
	fallbackName string
}

func scanDarwinProcesses(ctx context.Context) ([]darwinProcScan, time.Time, bool) {
	if ctx.Err() != nil {
		return nil, time.Time{}, false
	}

	var cPids *C.pid_t
	var cCount C.size_t
	if C.list_uid_pids(C.getuid(), &cPids, &cCount) != 0 {
		return nil, time.Time{}, false
	}
	if cPids != nil {
		defer C.free(unsafe.Pointer(cPids))
	}
	if cCount == 0 || cPids == nil {
		return nil, time.Time{}, false
	}

	pids := unsafe.Slice(cPids, int(cCount))
	seen := make(map[int]struct{}, len(pids))
	entries := make([]darwinProcScan, 0, len(pids))
	var raw C.raw_proc_info

	for i, cPid := range pids {
		if i&31 == 0 && ctx.Err() != nil {
			return nil, time.Time{}, false
		}
		pid := int(cPid)
		if pid <= 0 {
			continue
		}
		if _, dup := seen[pid]; dup {
			continue
		}
		seen[pid] = struct{}{}

		if C.read_proc_taskallinfo(cPid, &raw) != 0 {
			continue
		}
		fallback := strings.TrimSpace(C.GoString(&raw.name[0]))
		if fallback == "" {
			fallback = strings.TrimSpace(C.GoString(&raw.comm[0]))
		}
		if fallback == "" {
			fallback = fmt.Sprintf("pid-%d", pid)
		}
		entries = append(entries, darwinProcScan{
			sample: rawProcSample{
				pid:        pid,
				startSec:   uint64(raw.start_sec),
				startUsec:  uint64(raw.start_usec),
				totalTicks: uint64(raw.total_ticks),
			},
			memMB:        math.Round(float64(raw.resident_bytes)/(1024*1024)*10) / 10,
			fallbackName: fallback,
		})
	}
	return entries, time.Now(), len(entries) > 0
}

func resolveDarwinProcessName(pid int, fallback string, pathBuf *C.char, bufSize C.uint32_t) string {
	n := C.read_proc_path(C.pid_t(pid), pathBuf, bufSize)
	if n > 0 {
		base := strings.TrimSpace(filepath.Base(C.GoStringN(pathBuf, n)))
		if base != "" && base != "." && base != "/" {
			return base
		}
	}
	return fallback
}

func (c *collector) collectNativeProcesses(ctx context.Context) ([]ProcessInfo, float64, bool) {
	if ctx.Err() != nil {
		return nil, 0, false
	}

	c.procs.Lock()
	defer c.procs.Unlock()

	if ctx.Err() != nil {
		return nil, 0, false
	}
	if c.procs.samples == nil {
		c.procs.samples = make(map[int]rawProcSample)
	}
	if c.procs.cachedCPU == nil {
		c.procs.cachedCPU = make(map[int]float64)
	}

	var prevSamples map[int]rawProcSample
	var prevAt time.Time
	var currEntries []darwinProcScan
	var currAt time.Time

	if c.procs.lastAt.IsZero() {
		entries1, t1, ok1 := scanDarwinProcesses(ctx)
		if !ok1 {
			return nil, 0, false
		}
		timer := time.NewTimer(baselineSampleDelay)
		select {
		case <-ctx.Done():
			timer.Stop()
			return nil, 0, false
		case <-timer.C:
		}
		entries2, t2, ok2 := scanDarwinProcesses(ctx)
		if !ok2 {
			return nil, 0, false
		}
		prevSamples = make(map[int]rawProcSample, len(entries1))
		for _, e := range entries1 {
			prevSamples[e.sample.pid] = e.sample
		}
		prevAt = t1
		currEntries = entries2
		currAt = t2
	} else {
		entries, tNow, ok := scanDarwinProcesses(ctx)
		if !ok {
			return nil, 0, false
		}
		prevSamples = c.procs.samples
		prevAt = c.procs.lastAt
		currEntries = entries
		currAt = tNow
	}

	elapsedNS := currAt.Sub(prevAt).Nanoseconds()
	tickToNS := getMachTickToNS()
	maxPct := float64(runtime.NumCPU()) * 100.0
	if maxPct <= 0 {
		maxPct = 100.0
	}

	all := make([]ProcessInfo, 0, len(currEntries))
	fallbackByPID := make(map[int]string, len(currEntries))
	sumCPU := 0.0

	if elapsedNS >= 50_000_000 {
		nextSamples := make(map[int]rawProcSample, len(currEntries))
		nextCachedCPU := make(map[int]float64, len(currEntries))
		for _, e := range currEntries {
			prev, okPrev := prevSamples[e.sample.pid]
			cpuPct := computeProcessCPUPct(prev, e.sample, okPrev, elapsedNS, tickToNS, maxPct)
			sumCPU += cpuPct
			nextSamples[e.sample.pid] = e.sample
			nextCachedCPU[e.sample.pid] = cpuPct
			fallbackByPID[e.sample.pid] = e.fallbackName
			all = append(all, ProcessInfo{
				PID:    e.sample.pid,
				Name:   e.fallbackName,
				CPUPct: cpuPct,
				MemMB:  e.memMB,
			})
		}
		if ctx.Err() != nil {
			return nil, 0, false
		}
		c.procs.samples = nextSamples
		c.procs.cachedCPU = nextCachedCPU
		c.procs.lastAt = currAt
	} else {
		for _, e := range currEntries {
			cpuPct := 0.0
			if prev, okPrev := prevSamples[e.sample.pid]; okPrev &&
				prev.startSec == e.sample.startSec &&
				prev.startUsec == e.sample.startUsec {
				cpuPct = c.procs.cachedCPU[e.sample.pid]
			}
			sumCPU += cpuPct
			fallbackByPID[e.sample.pid] = e.fallbackName
			all = append(all, ProcessInfo{
				PID:    e.sample.pid,
				Name:   e.fallbackName,
				CPUPct: cpuPct,
				MemMB:  e.memMB,
			})
		}
	}

	if ctx.Err() != nil {
		return nil, 0, false
	}

	selected := selectTopProcesses(all, topProcessSelectionLimit, topProcessSelectionLimit)
	var pathBuf [C.PROC_PIDPATHINFO_MAXSIZE]C.char
	for i := range selected {
		if ctx.Err() != nil {
			return nil, 0, false
		}
		pid := selected[i].PID
		selected[i].Name = resolveDarwinProcessName(pid, fallbackByPID[pid], &pathBuf[0], C.uint32_t(len(pathBuf)))
	}

	return selected, sumCPU, true
}
