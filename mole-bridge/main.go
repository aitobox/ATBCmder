package main

import (
	"fmt"
	"os"

	"github.com/aitobox/atbcmder/mole-bridge/cmd"
)

const Version = cmd.Version

func main() {
	if len(os.Args) < 2 {
		fmt.Fprintf(os.Stderr, "Usage: mole-bridge <command> [options]\n")
		os.Exit(1)
	}

	command := os.Args[1]
	switch command {
	case "version", "--version", "-v":
		asJSON := false
		for _, arg := range os.Args[2:] {
			if arg == "--json" {
				asJSON = true
			}
		}
		// If --json is given or default version invocation, output json per protocol
		if err := cmd.PrintVersion(true); err != nil {
			fmt.Fprintf(os.Stderr, "error printing version: %v\n", err)
			os.Exit(1)
		}
		_ = asJSON
	default:
		fmt.Fprintf(os.Stderr, "unknown command: %s\n", command)
		os.Exit(1)
	}
}
