package cmd

import (
	"testing"
)

func TestGetVersionInfo(t *testing.T) {
	info := GetVersionInfo()
	if info.Name != "mole-bridge" {
		t.Errorf("expected AppName mole-bridge, got %s", info.Name)
	}
	if info.Version != "1.0.0" {
		t.Errorf("expected Version 1.0.0, got %s", info.Version)
	}
}
