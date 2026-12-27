package status

import (
	"context"
	"os"
	"os/exec"
	"runtime"
	"strings"
	"sync"
	"time"
)

const (
	probeTimeout = 350 * time.Millisecond
	frameTimeout = 750 * time.Millisecond
	staticTTL    = 10 * time.Minute
	retryTTL     = 30 * time.Second
)

type probeRunner func(context.Context, string, ...string) ([]byte, error)

type cachedString struct {
	sync.Mutex
	value   string
	expires time.Time
}

// get caches static successes and throttles failed metadata probes. It never
// substitutes an old dynamic utilization reading for a fresh sample.
func (v *cachedString) get(ctx context.Context, ttl time.Duration, load func(context.Context) string) string {
	v.Lock()
	defer v.Unlock()
	if time.Now().Before(v.expires) {
		return v.value
	}
	if ctx.Err() != nil {
		return v.value
	}
	value := load(ctx)
	if ctx.Err() != nil {
		return v.value
	}
	v.value = value
	if value == "" || value == "unknown" {
		ttl = retryTTL
	}
	v.expires = time.Now().Add(ttl)
	return value
}

type networkCounter struct{ rx, tx int64 }
type networkSample struct {
	counter networkCounter
	at      time.Time
}

type rawProcSample struct {
	pid        int
	startSec   uint64
	startUsec  uint64
	totalTicks uint64
}

type processTracker struct {
	sync.Mutex
	samples   map[int]rawProcSample
	cachedCPU map[int]float64
	lastAt    time.Time
}

type collector struct {
	run             probeRunner
	customRunner    bool
	nativeProcesses func(context.Context) ([]ProcessInfo, float64, bool)
	// preferNative skips the ps probe where the native reader needs no subprocess (Linux /proc).
	preferNative bool
	// fsRoot prefixes /proc and /sys reads on Linux; empty means the real root.
	fsRoot        string
	cpuModel      cachedString
	memoryTotal   cachedString
	gpuModel      cachedString
	batteryHealth cachedString
	networkMu     sync.Mutex
	previous      map[string]networkSample
	lastInterface string
	procs         processTracker
}

func newCollector(run probeRunner) *collector {
	c := &collector{
		run:          run,
		customRunner: run != nil,
		previous:     make(map[string]networkSample),
		procs: processTracker{
			samples:   make(map[int]rawProcSample),
			cachedCPU: make(map[int]float64),
		},
	}
	if c.run == nil {
		c.run = runSystemProbe
		c.nativeProcesses = c.collectNativeProcesses
		c.preferNative = runtime.GOOS == "linux"
	}
	return c
}

func (c *collector) probe(ctx context.Context, path string, args ...string) ([]byte, error) {
	ctx, cancel := context.WithTimeout(ctx, probeTimeout)
	defer cancel()
	return c.run(ctx, path, args...)
}

// runSystemProbe never uses PATH; all production callers supply system paths.
// Kill the probe process group on cancellation so shells cannot orphan children.
func runSystemProbe(ctx context.Context, path string, args ...string) ([]byte, error) {
	ctx, cancel := context.WithTimeout(ctx, probeTimeout)
	defer cancel()
	command := exec.CommandContext(ctx, path, args...)
	command.Env = cLocaleEnv()
	configureProbeProcess(command)
	command.WaitDelay = 100 * time.Millisecond
	return command.Output()
}

func cLocaleEnv() []string {
	env := make([]string, 0, len(os.Environ())+1)
	for _, value := range os.Environ() {
		key, _, _ := strings.Cut(value, "=")
		if key == "LANG" || key == "LC_ALL" || strings.HasPrefix(key, "LC_") {
			continue
		}
		env = append(env, value)
	}
	return append(env, "LC_ALL=C")
}
