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

func TestCleanCommandDryRunJSON(t *testing.T) {
	cmd := exec.Command("go", "run", ".", "clean", "--dry-run", "--json")
	var stdout bytes.Buffer
	cmd.Stdout = &stdout
	if err := cmd.Run(); err != nil {
		t.Fatalf("failed to run clean dry-run command: %v", err)
	}

	var res map[string]interface{}
	if err := json.Unmarshal(stdout.Bytes(), &res); err != nil {
		t.Fatalf("invalid clean dry-run json output: %v\nOutput: %s", err, stdout.String())
	}
	if res["type"] != "clean_scan" {
		t.Errorf("expected type clean_scan, got %v", res["type"])
	}
	cats, ok := res["categories"].([]interface{})
	if !ok || len(cats) == 0 {
		t.Errorf("expected non-empty categories list")
	}
}

func TestCleanCommandExecuteJSON(t *testing.T) {
	tempDir := t.TempDir()
	f := filepath.Join(tempDir, "junk.tmp")
	_ = os.WriteFile(f, []byte("junk content"), 0644)

	cmd := exec.Command("go", "run", ".", "clean", "--execute", "--json", f)
	var stdout bytes.Buffer
	cmd.Stdout = &stdout
	if err := cmd.Run(); err != nil {
		t.Fatalf("failed to run clean execute command: %v", err)
	}

	lines := bytes.Split(bytes.TrimSpace(stdout.Bytes()), []byte("\n"))
	if len(lines) == 0 {
		t.Fatalf("expected output lines from clean execute")
	}

	lastLine := lines[len(lines)-1]
	var res map[string]interface{}
	if err := json.Unmarshal(lastLine, &res); err != nil {
		t.Fatalf("invalid clean_done json output: %v\nLine: %s", err, string(lastLine))
	}
	if res["type"] != "clean_done" {
		t.Errorf("expected type clean_done, got %v", res["type"])
	}
	if _, err := os.Stat(f); !os.IsNotExist(err) {
		t.Errorf("expected junk.tmp to be removed")
	}
}

func TestUninstallListCLI(t *testing.T) {
	cmd := exec.Command("go", "run", ".", "uninstall", "--list", "--json")
	var stdout bytes.Buffer
	cmd.Stdout = &stdout
	if err := cmd.Run(); err != nil {
		t.Fatalf("failed to run uninstall --list: %v", err)
	}

	var res map[string]interface{}
	if err := json.Unmarshal(stdout.Bytes(), &res); err != nil {
		t.Fatalf("invalid uninstall list json: %v\nOutput: %s", err, stdout.String())
	}
	if _, ok := res["apps"]; !ok {
		t.Errorf("expected 'apps' field in uninstall list output")
	}
}

func TestUninstallDryRunCLI(t *testing.T) {
	cmd := exec.Command("go", "run", ".", "uninstall", "--dry-run", "NonExistentTestApp", "--json")
	var stdout bytes.Buffer
	cmd.Stdout = &stdout
	if err := cmd.Run(); err != nil {
		t.Fatalf("failed to run uninstall --dry-run: %v", err)
	}

	var res map[string]interface{}
	if err := json.Unmarshal(stdout.Bytes(), &res); err != nil {
		t.Fatalf("invalid uninstall dry-run json: %v\nOutput: %s", err, stdout.String())
	}
	if _, ok := res["app"]; !ok {
		t.Errorf("expected 'app' field in uninstall preview")
	}
	if _, ok := res["remnants"]; !ok {
		t.Errorf("expected 'remnants' field in uninstall preview")
	}
}

