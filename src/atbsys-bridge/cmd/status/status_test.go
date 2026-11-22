package status

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"math"
	"runtime"
	"testing"
	"time"
)

func TestCollectStatusSnapshot(t *testing.T) {
	snap := CollectSnapshot()
	if snap.Type != "status" {
		t.Errorf("expected type 'status', got %s", snap.Type)
	}
	if snap.CPU.Cores <= 0 {
		t.Errorf("expected CPU cores > 0, got %d", snap.CPU.Cores)
	}
	if snap.CPU.Model == "" {
		t.Errorf("expected non-empty CPU model")
	}
	if snap.CPU.Usage < 0.0 || snap.CPU.Usage > 100.0 {
		t.Errorf("expected CPU usage in [0, 100], got %f", snap.CPU.Usage)
	}
	if snap.Memory.TotalGB <= 0 {
		t.Errorf("expected total memory > 0, got %f", snap.Memory.TotalGB)
	}
	if snap.Memory.UsedGB < 0 {
		t.Errorf("expected used memory >= 0, got %f", snap.Memory.UsedGB)
	}
	if snap.Memory.Pressure == "" {
		t.Errorf("expected non-empty memory pressure")
	}
	if snap.Network.Interface == "" {
		t.Errorf("expected network interface")
	}
	if snap.TS <= 0 {
		t.Errorf("expected valid timestamp > 0, got %d", snap.TS)
	}
}

func TestStatusSnapshotJSON(t *testing.T) {
	snap := CollectSnapshot()
	data, err := json.Marshal(snap)
	if err != nil {
		t.Fatalf("failed to marshal snapshot: %v", err)
	}

	var parsed map[string]interface{}
	if err := json.Unmarshal(data, &parsed); err != nil {
		t.Fatalf("failed to unmarshal JSON: %v", err)
	}

	if parsed["type"] != "status" {
		t.Errorf("expected type 'status', got %v", parsed["type"])
	}
	if _, ok := parsed["cpu"]; !ok {
		t.Errorf("expected cpu key in JSON")
	}
	if _, ok := parsed["memory"]; !ok {
		t.Errorf("expected memory key in JSON")
	}
	if _, ok := parsed["disk"]; !ok {
		t.Errorf("expected disk key in JSON")
	}
	if _, ok := parsed["network"]; !ok {
		t.Errorf("expected network key in JSON")
	}
	if _, ok := parsed["top_processes"]; !ok {
		t.Errorf("expected top_processes key in JSON")
	}
}

func TestSelectTopProcessesMergesCPUAndMemory(t *testing.T) {
	rows := make([]ProcessInfo, 0, 20)
	// Insert PID 999 (0% CPU, 4096 MB RAM) before CPU-heavy rows to test sorting as well.
	rows = append(rows, ProcessInfo{PID: 999, Name: "VirtualMachine", CPUPct: 0.0, MemMB: 4096.0})
	// PIDs 1..16 have CPUPct 16.0..1.0 and MemMB 10.0; insert reversed to verify sort stability/order.
	for pid := 16; pid >= 1; pid-- {
		rows = append(rows, ProcessInfo{
			PID:    pid,
			Name:   fmt.Sprintf("worker-%d", pid),
			CPUPct: float64(17 - pid),
			MemMB:  10.0,
		})
	}
	// Remaining 3 rows to make 20 synthetic entries.
	for i, pid := range []int{17, 18, 19} {
		rows = append(rows, ProcessInfo{
			PID:    pid,
			Name:   fmt.Sprintf("idle-%d", pid),
			CPUPct: 0.5 - float64(i)*0.2,
			MemMB:  5.0,
		})
	}

	got := selectTopProcesses(rows, 15, 15)
	if len(got) != 16 {
		t.Fatalf("expected 16 unique merged entries, got %d: %+v", len(got), got)
	}

	seen := make(map[int]bool, len(got))
	found999 := false
	for i, p := range got {
		if seen[p.PID] {
			t.Fatalf("duplicate PID %d in result: %+v", p.PID, got)
		}
		seen[p.PID] = true
		if p.PID == 999 {
			found999 = true
		}
		if i > 0 {
			prev := got[i-1]
			if prev.CPUPct < p.CPUPct || (prev.CPUPct == p.CPUPct && prev.MemMB < p.MemMB) {
				t.Fatalf("unsorted order at index %d: prev=%+v curr=%+v", i, prev, p)
			}
		}
	}
	if !found999 {
		t.Fatalf("expected high-memory idle PID 999 in merged result: %+v", got)
	}
}

func TestComputeProcessCPUPctAndPIDReuseGuard(t *testing.T) {
	prev := rawProcSample{pid: 42, startSec: 1700000000, startUsec: 123456, totalTicks: 1000}
	// Normal delta: 1000 ticks * 25000 ns/tick = 25ms over 100ms elapsed = 25.0%
	curr := rawProcSample{pid: 42, startSec: 1700000000, startUsec: 123456, totalTicks: 2000}
	if got := computeProcessCPUPct(prev, curr, true, 100_000_000, 25_000.0, 800.0); got != 25.0 {
		t.Fatalf("expected 25.0%%, got %.2f", got)
	}

	// Rounding to 1 decimal place: 1234 ticks * 10000 ns/tick = 12.34ms / 100ms = 12.34% -> 12.3%
	currRound := rawProcSample{pid: 42, startSec: 1700000000, startUsec: 123456, totalTicks: 2234}
	if got := computeProcessCPUPct(prev, currRound, true, 100_000_000, 10_000.0, 800.0); got != 12.3 {
		t.Fatalf("expected 12.3%%, got %.2f", got)
	}

	// Clamp to maxPct
	currClamp := rawProcSample{pid: 42, startSec: 1700000000, startUsec: 123456, totalTicks: 101_000}
	if got := computeProcessCPUPct(prev, currClamp, true, 100_000_000, 100_000.0, 400.0); got != 400.0 {
		t.Fatalf("expected clamped 400.0%%, got %.2f", got)
	}

	// Missing previous sample
	if got := computeProcessCPUPct(prev, curr, false, 100_000_000, 25_000.0, 800.0); got != 0.0 {
		t.Fatalf("expected 0.0 without previous sample, got %.2f", got)
	}

	// PID reuse: changed startSec or startUsec
	reusedSec := rawProcSample{pid: 42, startSec: 1700000001, startUsec: 123456, totalTicks: 2000}
	if got := computeProcessCPUPct(prev, reusedSec, true, 100_000_000, 25_000.0, 800.0); got != 0.0 {
		t.Fatalf("expected 0.0 when startSec changed, got %.2f", got)
	}
	reusedUsec := rawProcSample{pid: 42, startSec: 1700000000, startUsec: 999999, totalTicks: 2000}
	if got := computeProcessCPUPct(prev, reusedUsec, true, 100_000_000, 25_000.0, 800.0); got != 0.0 {
		t.Fatalf("expected 0.0 when startUsec changed, got %.2f", got)
	}

	// Non-monotonic ticks
	regressed := rawProcSample{pid: 42, startSec: 1700000000, startUsec: 123456, totalTicks: 900}
	if got := computeProcessCPUPct(prev, regressed, true, 100_000_000, 25_000.0, 800.0); got != 0.0 {
		t.Fatalf("expected 0.0 when ticks regressed, got %.2f", got)
	}

	// Elapsed < 50ms
	if got := computeProcessCPUPct(prev, curr, true, 49_999_999, 25_000.0, 800.0); got != 0.0 {
		t.Fatalf("expected 0.0 when elapsedNS < 50ms, got %.2f", got)
	}
}

func TestProcessesRoutingSandboxAndFallback(t *testing.T) {
	psCalls := 0
	psFailRunner := func(context.Context, string, ...string) ([]byte, error) {
		psCalls++
		return nil, errors.New("EPERM: operation not permitted")
	}
	stubRows := []ProcessInfo{{PID: 777, Name: "stub-native", CPUPct: 4.2, MemMB: 128.5}}

	t.Run("sandbox_skips_ps_and_uses_native", func(t *testing.T) {
		if runtime.GOOS != "darwin" {
			t.Skip("sandbox env check is darwin-only")
		}
		psCalls = 0
		t.Setenv("APP_SANDBOX_CONTAINER_ID", "com.test.app")
		t.Setenv("HOME", "/tmp/non-container")
		c := newCollector(psFailRunner)
		nativeCalls := 0
		c.nativeProcesses = func(context.Context) ([]ProcessInfo, float64, bool) {
			nativeCalls++
			return stubRows, 4.2, true
		}
		procs, sum, ok := c.processes(context.Background())
		if psCalls != 0 {
			t.Fatalf("expected /bin/ps never called inside sandbox, got %d calls", psCalls)
		}
		if nativeCalls != 1 || !ok || sum != 4.2 || len(procs) != 1 || procs[0].PID != 777 {
			t.Fatalf("unexpected sandboxed result: nativeCalls=%d ok=%v sum=%v procs=%+v", nativeCalls, ok, sum, procs)
		}
	})

	t.Run("sandbox_home_container_skips_ps_and_uses_native", func(t *testing.T) {
		if runtime.GOOS != "darwin" {
			t.Skip("sandbox env check is darwin-only")
		}
		psCalls = 0
		t.Setenv("APP_SANDBOX_CONTAINER_ID", "")
		t.Setenv("HOME", "/Users/tester/Library/Containers/com.test.app/Data")
		c := newCollector(psFailRunner)
		nativeCalls := 0
		c.nativeProcesses = func(context.Context) ([]ProcessInfo, float64, bool) {
			nativeCalls++
			return stubRows, 4.2, true
		}
		procs, sum, ok := c.processes(context.Background())
		if psCalls != 0 {
			t.Fatalf("expected /bin/ps never called inside container HOME, got %d calls", psCalls)
		}
		if nativeCalls != 1 || !ok || sum != 4.2 || len(procs) != 1 || procs[0].PID != 777 {
			t.Fatalf("unexpected container HOME result: nativeCalls=%d ok=%v sum=%v procs=%+v", nativeCalls, ok, sum, procs)
		}
	})

	t.Run("non_sandbox_falls_back_on_ps_failure", func(t *testing.T) {
		psCalls = 0
		t.Setenv("APP_SANDBOX_CONTAINER_ID", "")
		t.Setenv("HOME", "/tmp/non-container")
		c := newCollector(psFailRunner)
		nativeCalls := 0
		c.nativeProcesses = func(context.Context) ([]ProcessInfo, float64, bool) {
			nativeCalls++
			return stubRows, 4.2, true
		}
		procs, sum, ok := c.processes(context.Background())
		if psCalls != 1 || nativeCalls != 1 || !ok || sum != 4.2 || len(procs) != 1 || procs[0].PID != 777 {
			t.Fatalf("unexpected fallback result: psCalls=%d nativeCalls=%d ok=%v sum=%v procs=%+v", psCalls, nativeCalls, ok, sum, procs)
		}
	})

	t.Run("non_sandbox_ps_success_uses_selectTopProcesses", func(t *testing.T) {
		t.Setenv("APP_SANDBOX_CONTAINER_ID", "")
		t.Setenv("HOME", "/tmp/non-container")
		psOutput := "  PID  %CPU    RSS COMM\n"
		for pid := 1; pid <= 16; pid++ {
			psOutput += fmt.Sprintf("%5d %5.1f %6d /usr/bin/worker%d\n", pid, float64(17-pid), 10240, pid)
		}
		psOutput += "  999   0.0 4194304 /Applications/VirtualMachine\n"
		psSuccessCalls := 0
		psSuccessRunner := func(context.Context, string, ...string) ([]byte, error) {
			psSuccessCalls++
			return []byte(psOutput), nil
		}
		c := newCollector(psSuccessRunner)
		nativeCalls := 0
		c.nativeProcesses = func(context.Context) ([]ProcessInfo, float64, bool) {
			nativeCalls++
			return stubRows, 4.2, true
		}
		procs, sum, ok := c.processes(context.Background())
		if psSuccessCalls != 1 || nativeCalls != 0 || !ok {
			t.Fatalf("expected ps path only: psCalls=%d nativeCalls=%d ok=%v", psSuccessCalls, nativeCalls, ok)
		}
		// sum of 16..1 is 136.0
		if math.Abs(sum-136.0) > 1e-6 {
			t.Fatalf("expected sumCPU=136.0 across all valid ps rows, got %v", sum)
		}
		if len(procs) != 16 {
			t.Fatalf("expected 16 merged rows from ps, got %d: %+v", len(procs), procs)
		}
		has999 := false
		for _, p := range procs {
			if p.PID == 999 {
				has999 = true
				if p.Name != "VirtualMachine" || p.MemMB != 4096.0 {
					t.Fatalf("unexpected PID 999 row: %+v", p)
				}
			}
		}
		if !has999 {
			t.Fatalf("expected high-memory idle PID 999 preserved by selectTopProcesses: %+v", procs)
		}
	})

	t.Run("mock_runner_leaves_nativeProcesses_nil_for_hermetic_audit", func(t *testing.T) {
		psCalls = 0
		t.Setenv("APP_SANDBOX_CONTAINER_ID", "")
		t.Setenv("HOME", "/tmp/non-container")
		c := newCollector(psFailRunner)
		if c.nativeProcesses != nil {
			t.Fatalf("expected c.nativeProcesses == nil for custom mock probeRunner")
		}
		procs, _, ok := c.processes(context.Background())
		if ok || len(procs) != 0 {
			t.Fatalf("expected ok=false and empty procs for failing mock runner, got ok=%v procs=%+v", ok, procs)
		}
	})
}

func TestCollectNativeProcessesDarwin(t *testing.T) {
	if runtime.GOOS != "darwin" {
		t.Skip("darwin-only native collector test")
	}
	c := newCollector(nil)
	if c.nativeProcesses == nil {
		t.Fatalf("expected newCollector(nil) to wire nativeProcesses on darwin")
	}

	procs1, sum1, ok1 := c.collectNativeProcesses(context.Background())
	if !ok1 || len(procs1) == 0 || sum1 < 0 {
		t.Fatalf("first collectNativeProcesses failed: ok=%v len=%d sum=%v", ok1, len(procs1), sum1)
	}
	validateRows := func(rows []ProcessInfo) {
		t.Helper()
		seen := make(map[int]bool, len(rows))
		for _, p := range rows {
			if p.PID <= 0 || p.Name == "" || p.MemMB < 0 || p.CPUPct < 0 || math.IsNaN(p.CPUPct) || math.IsNaN(p.MemMB) {
				t.Fatalf("invalid process row: %+v", p)
			}
			if seen[p.PID] {
				t.Fatalf("duplicate PID in native output: %d", p.PID)
			}
			seen[p.PID] = true
		}
	}
	validateRows(procs1)

	// Immediate second call (<50ms) and delayed third call (>=50ms) should both succeed.
	procs2, sum2, ok2 := c.collectNativeProcesses(context.Background())
	if !ok2 || len(procs2) == 0 || sum2 < 0 {
		t.Fatalf("second collectNativeProcesses failed: ok=%v len=%d sum=%v", ok2, len(procs2), sum2)
	}
	validateRows(procs2)

	time.Sleep(60 * time.Millisecond)
	procs3, sum3, ok3 := c.collectNativeProcesses(context.Background())
	if !ok3 || len(procs3) == 0 || sum3 < 0 {
		t.Fatalf("third collectNativeProcesses failed: ok=%v len=%d sum=%v", ok3, len(procs3), sum3)
	}
	validateRows(procs3)

	// Pre-cancelled context must abort promptly without waiting 100ms.
	cCancel := newCollector(nil)
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	start := time.Now()
	_, _, okCancel := cCancel.collectNativeProcesses(ctx)
	if okCancel {
		t.Fatalf("expected ok=false for pre-cancelled context")
	}
	if elapsed := time.Since(start); elapsed >= 50*time.Millisecond {
		t.Fatalf("pre-cancelled context took too long: %v", elapsed)
	}
}
