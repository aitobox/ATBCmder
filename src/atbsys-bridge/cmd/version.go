package cmd

import (
	"encoding/json"
	"fmt"
)

const AppName = "mole-bridge"
const Version = "1.0.0"

// VersionInfo represents version details for mole-bridge.
type VersionInfo struct {
	Name    string `json:"name"`
	Version string `json:"version"`
}

// GetVersionInfo returns current VersionInfo.
func GetVersionInfo() VersionInfo {
	return VersionInfo{
		Name:    AppName,
		Version: Version,
	}
}

// PrintVersion outputs version info as JSON or human-readable string.
func PrintVersion(asJSON bool) error {
	info := GetVersionInfo()
	if asJSON {
		data, err := json.Marshal(info)
		if err != nil {
			return err
		}
		fmt.Println(string(data))
	} else {
		fmt.Printf("%s version %s\n", info.Name, info.Version)
	}
	return nil
}
