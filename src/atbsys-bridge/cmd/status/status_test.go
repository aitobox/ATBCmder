package status

import (
	"encoding/json"
	"testing"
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
