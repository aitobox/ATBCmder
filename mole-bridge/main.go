package main

import (
	"encoding/json"
	"fmt"
	"os"
	"strconv"
	"strings"
	"time"

	"github.com/aitobox/atbcmder/mole-bridge/cmd"
	"github.com/aitobox/atbcmder/mole-bridge/cmd/analyze"
	"github.com/aitobox/atbcmder/mole-bridge/cmd/clean"
	"github.com/aitobox/atbcmder/mole-bridge/cmd/status"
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
		if err := cmd.PrintVersion(true); err != nil {
			fmt.Fprintf(os.Stderr, "error printing version: %v\n", err)
			os.Exit(1)
		}

	case "status":
		interval := time.Second
		once := false
		args := os.Args[2:]
		for i := 0; i < len(args); i++ {
			switch {
			case args[i] == "--once":
				once = true
			case args[i] == "--json":
				// Standard protocol format
			case args[i] == "--interval":
				if i+1 < len(args) {
					sec, err := strconv.ParseFloat(args[i+1], 64)
					if err == nil && sec > 0 {
						interval = time.Duration(sec * float64(time.Second))
					}
					i++
				}
			case strings.HasPrefix(args[i], "--interval="):
				val := strings.TrimPrefix(args[i], "--interval=")
				sec, err := strconv.ParseFloat(val, 64)
				if err == nil && sec > 0 {
					interval = time.Duration(sec * float64(time.Second))
				}
			}
		}

		if err := status.StreamStatus(interval, once); err != nil {
			fmt.Fprintf(os.Stderr, "error streaming status: %v\n", err)
			os.Exit(1)
		}

	case "analyze":
		args := os.Args[2:]
		targetPath := ""
		for _, arg := range args {
			if arg == "--json" {
				continue
			}
			if !strings.HasPrefix(arg, "-") && targetPath == "" {
				targetPath = arg
			}
		}

		if targetPath == "" {
			fmt.Fprintf(os.Stderr, "Usage: mole-bridge analyze <path> [--json]\n")
			os.Exit(1)
		}

		tree, err := analyze.AnalyzePath(targetPath)
		if err != nil {
			fmt.Fprintf(os.Stderr, "error analyzing path: %v\n", err)
			os.Exit(1)
		}

		data, err := json.Marshal(tree)
		if err != nil {
			fmt.Fprintf(os.Stderr, "error marshaling analyze result: %v\n", err)
			os.Exit(1)
		}
		fmt.Println(string(data))

	case "clean":
		dryRun := false
		execute := false
		var paths []string
		args := os.Args[2:]
		for _, arg := range args {
			switch arg {
			case "--dry-run":
				dryRun = true
			case "--execute":
				execute = true
			case "--json":
				// Standard protocol format
			default:
				if !strings.HasPrefix(arg, "-") {
					paths = append(paths, arg)
				}
			}
		}

		if dryRun {
			result, err := clean.ScanCleanable()
			if err != nil {
				fmt.Fprintf(os.Stderr, "error scanning cleanable files: %v\n", err)
				os.Exit(1)
			}
			data, err := json.Marshal(result)
			if err != nil {
				fmt.Fprintf(os.Stderr, "error marshaling clean scan result: %v\n", err)
				os.Exit(1)
			}
			fmt.Println(string(data))
		} else if execute {
			if len(paths) == 0 {
				fmt.Println(`{"type":"clean_done","freed_bytes":0,"errors":[]}`)
				return
			}
			_, err := clean.ExecuteClean(paths, true)
			if err != nil {
				fmt.Fprintf(os.Stderr, "error executing clean: %v\n", err)
				os.Exit(1)
			}
		} else {
			fmt.Fprintf(os.Stderr, "Usage: mole-bridge clean <--dry-run|--execute [paths...]> [--json]\n")
			os.Exit(1)
		}

	default:
		fmt.Fprintf(os.Stderr, "unknown command: %s\n", command)
		os.Exit(1)
	}
}
