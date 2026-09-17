package main

import (
	"bytes"
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"testing"
)

func TestVersionCommandJSON(t *testing.T) {
	cmd := exec.Command("go", "run", ".", "version", "--json")
	var stdout bytes.Buffer
	cmd.Stdout = &stdout
	if err := cmd.Run(); err != nil {
		t.Fatalf("failed to run version command: %v", err)
	}

	var res map[string]interface{}
	if err := json.Unmarshal(stdout.Bytes(), &res); err != nil {
		t.Fatalf("invalid json output: %v", err)
	}
	if res["name"] != "mole-bridge" {
		t.Errorf("expected name mole-bridge, got %v", res["name"])
	}
	if res["version"] != "1.0.0" {
		t.Errorf("expected version 1.0.0, got %v", res["version"])
	}
}

func TestVersionCommandDefault(t *testing.T) {
	cmd := exec.Command("go", "run", ".", "version")
	var stdout bytes.Buffer
	cmd.Stdout = &stdout
	if err := cmd.Run(); err != nil {
		t.Fatalf("failed to run version command: %v", err)
	}

	var res map[string]interface{}
	if err := json.Unmarshal(stdout.Bytes(), &res); err != nil {
		t.Fatalf("invalid json output: %v", err)
	}
	if res["name"] != "mole-bridge" {
		t.Errorf("expected name mole-bridge, got %v", res["name"])
	}
}

func TestStatusCommandJSON(t *testing.T) {
	cmd := exec.Command("go", "run", ".", "status", "--json", "--once")
	var stdout bytes.Buffer
	cmd.Stdout = &stdout
	if err := cmd.Run(); err != nil {
		t.Fatalf("failed to run status command: %v", err)
	}

	var res map[string]interface{}
	if err := json.Unmarshal(stdout.Bytes(), &res); err != nil {
		t.Fatalf("invalid status json output: %v\nOutput: %s", err, stdout.String())
	}
	if res["type"] != "status" {
		t.Errorf("expected type status, got %v", res["type"])
	}
	if _, ok := res["cpu"]; !ok {
		t.Errorf("expected cpu field in status output")
	}
	if _, ok := res["memory"]; !ok {
		t.Errorf("expected memory field in status output")
	}
}

func TestAnalyzeCommandJSON(t *testing.T) {
	tempDir := t.TempDir()
	testFile := filepath.Join(tempDir, "sample.txt")
	if err := os.WriteFile(testFile, []byte("hello mole bridge analyze"), 0644); err != nil {
		t.Fatalf("failed to create sample file: %v", err)
	}

	cmd := exec.Command("go", "run", ".", "analyze", tempDir, "--json")
	var stdout bytes.Buffer
	cmd.Stdout = &stdout
	if err := cmd.Run(); err != nil {
		t.Fatalf("failed to run analyze command: %v", err)
	}

	var res map[string]interface{}
	if err := json.Unmarshal(stdout.Bytes(), &res); err != nil {
		t.Fatalf("invalid analyze json output: %v\nOutput: %s", err, stdout.String())
	}
	if res["type"] != "analyze" {
		t.Errorf("expected type analyze, got %v", res["type"])
	}
	if res["root"] != tempDir {
		t.Errorf("expected root %s, got %v", tempDir, res["root"])
	}
	nodes, ok := res["nodes"].([]interface{})
	if !ok || len(nodes) == 0 {
		t.Errorf("expected non-empty nodes list")
	}
}

func TestAnalyzeCommandMissingPath(t *testing.T) {
	cmd := exec.Command("go", "run", ".", "analyze")
	if err := cmd.Run(); err == nil {
		t.Fatalf("expected error when path is omitted, got success")
	}
}

func TestUnknownCommand(t *testing.T) {
	cmd := exec.Command("go", "run", ".", "nonexistent_cmd")
	if err := cmd.Run(); err == nil {
		t.Fatalf("expected error for unknown command, got success")
	}
}

func TestNoArgs(t *testing.T) {
	cmd := exec.Command("go", "run", ".")
	if err := cmd.Run(); err == nil {
		t.Fatalf("expected error for no args, got success")
	}
}
