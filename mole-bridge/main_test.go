package main

import (
	"bytes"
	"encoding/json"
	"os/exec"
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
