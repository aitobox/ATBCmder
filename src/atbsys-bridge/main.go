package main

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"math"
	"os"
	"os/signal"
	"path/filepath"
	"strconv"
	"strings"
	"syscall"
	"time"

	"github.com/aitobox/atbcmder/mole-bridge/cmd"
	"github.com/aitobox/atbcmder/mole-bridge/cmd/analyze"
	"github.com/aitobox/atbcmder/mole-bridge/cmd/clean"
	"github.com/aitobox/atbcmder/mole-bridge/cmd/status"
	"github.com/aitobox/atbcmder/mole-bridge/cmd/uninstall"
)

const Version = cmd.Version

func main() {
	if len(os.Args) < 2 {
		fmt.Fprintf(os.Stderr, "Usage: mole-bridge <command> [options]\n")
		os.Exit(1)
	}

	command := os.Args[1]
	switch command {
	case "recent":
		if err := runRecent(os.Args[2:], os.Stdout); err != nil {
			fmt.Fprintln(os.Stderr, err)
			os.Exit(1)
		}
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
						if !math.IsNaN(sec) && !math.IsInf(sec, 0) && sec >= 0.1 && sec <= 3600 {
							interval = time.Duration(sec * float64(time.Second))
						}
					}
					i++
				}
			case strings.HasPrefix(args[i], "--interval="):
				val := strings.TrimPrefix(args[i], "--interval=")
				sec, err := strconv.ParseFloat(val, 64)
				if err == nil && sec > 0 {
					if !math.IsNaN(sec) && !math.IsInf(sec, 0) && sec >= 0.1 && sec <= 3600 {
						interval = time.Duration(sec * float64(time.Second))
					}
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

		ctx, cancel := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
		defer cancel()
		tree, scanErr := analyze.AnalyzePathContext(ctx, targetPath)
		if scanErr != nil && tree == nil {
			fmt.Fprintf(os.Stderr, "error analyzing path: %v\n", scanErr)
			os.Exit(1)
		}

		data, err := json.Marshal(tree)
		if err != nil {
			fmt.Fprintf(os.Stderr, "error marshaling analyze result: %v\n", err)
			os.Exit(1)
		}
		fmt.Println(string(data))
		if scanErr != nil {
			fmt.Fprintln(os.Stderr, scanErr)
			os.Exit(1)
		}

	case "clean":
		dryRun := false
		execute := false
		homeDir := ""
		planID := ""
		var paths []string
		args := os.Args[2:]
		for i := 0; i < len(args); i++ {
			arg := args[i]
			switch {
			case arg == "--plan-id":
				if i+1 < len(args) {
					planID = args[i+1]
					i++
				}
			case arg == "--dry-run":
				dryRun = true
			case arg == "--execute":
				execute = true
			case arg == "--json":
				// Standard protocol format
			case arg == "--home":
				if i+1 < len(args) {
					homeDir = args[i+1]
					i++
				}
			case strings.HasPrefix(arg, "--home="):
				homeDir = strings.TrimPrefix(arg, "--home=")
			default:
				if !strings.HasPrefix(arg, "-") {
					paths = append(paths, arg)
				}
			}
		}

		if dryRun {
			var result *clean.CleanScanResult
			var err error
			if homeDir != "" {
				result, err = clean.ScanCleanableWithHome(homeDir)
			} else {
				result, err = clean.ScanCleanable()
			}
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
			var err error
			if homeDir != "" {
				_, err = clean.ExecuteCleanPlanWithHome(paths, homeDir, planID, true)
			} else {
				homeDir, err = os.UserHomeDir()
				if err == nil {
					_, err = clean.ExecuteCleanPlanWithHome(paths, homeDir, planID, true)
				}
			}
			if err != nil {
				fmt.Fprintf(os.Stderr, "error executing clean: %v\n", err)
				os.Exit(1)
			}
		} else {
			fmt.Fprintf(os.Stderr, "Usage: mole-bridge clean <--dry-run|--execute [paths...]> [--home <dir>] [--json]\n")
			os.Exit(1)
		}

	case "uninstall":
		list := false
		dryRun := false
		execute := false
		remnantsOnly := false
		planStdin := false
		target := ""
		homeDir := ""

		args := os.Args[2:]
		for i := 0; i < len(args); i++ {
			switch {
			case args[i] == "--plan-stdin":
				planStdin = true
			case args[i] == "--list":
				list = true
			case args[i] == "--dry-run":
				dryRun = true
				if i+1 < len(args) && !strings.HasPrefix(args[i+1], "-") {
					target = args[i+1]
					i++
				}
			case args[i] == "--execute":
				execute = true
				if i+1 < len(args) && !strings.HasPrefix(args[i+1], "-") {
					target = args[i+1]
					i++
				}
			case args[i] == "--remnants-only":
				remnantsOnly = true
			case args[i] == "--json":
				// Standard protocol format
			case args[i] == "--home":
				if i+1 < len(args) {
					homeDir = args[i+1]
					i++
				}
			case strings.HasPrefix(args[i], "--home="):
				homeDir = strings.TrimPrefix(args[i], "--home=")
			default:
				if !strings.HasPrefix(args[i], "-") && target == "" {
					target = args[i]
				}
			}
		}

		if list {
			var result *uninstall.AppListResult
			var err error
			if homeDir != "" {
				dirs := []string{"/Applications", filepath.Join(homeDir, "Applications")}
				result, err = uninstall.ListAppsWithDirs(dirs)
			} else {
				result, err = uninstall.ListApps()
			}
			if err != nil {
				fmt.Fprintf(os.Stderr, "error listing apps: %v\n", err)
				os.Exit(1)
			}
			data, err := json.Marshal(result)
			if err != nil {
				fmt.Fprintf(os.Stderr, "error marshaling apps: %v\n", err)
				os.Exit(1)
			}
			fmt.Println(string(data))
		} else if dryRun {
			if target == "" {
				fmt.Fprintf(os.Stderr, "Usage: mole-bridge uninstall --dry-run <app> [--home <dir>] [--json]\n")
				os.Exit(1)
			}
			var preview *uninstall.UninstallPreview
			var err error
			if homeDir != "" {
				appDirs := []string{"/Applications", filepath.Join(homeDir, "Applications")}
				preview, err = uninstall.PreviewUninstallWithHome(target, homeDir, appDirs)
			} else {
				preview, err = uninstall.PreviewUninstall(target)
			}
			if err != nil {
				fmt.Fprintf(os.Stderr, "error previewing uninstall: %v\n", err)
				os.Exit(1)
			}
			data, err := json.Marshal(preview)
			if err != nil {
				fmt.Fprintf(os.Stderr, "error marshaling preview: %v\n", err)
				os.Exit(1)
			}
			fmt.Println(string(data))
		} else if execute {
			if target == "" {
				fmt.Fprintf(os.Stderr, "Usage: mole-bridge uninstall --execute <app> [--remnants-only] [--home <dir>] [--json]\n")
				os.Exit(1)
			}
			var err error
			if homeDir == "" {
				homeDir, err = os.UserHomeDir()
			}
			appDirs := []string{"/Applications", filepath.Join(homeDir, "Applications")}
			if err == nil && planStdin {
				var preview uninstall.UninstallPreview
				err = json.NewDecoder(io.LimitReader(os.Stdin, 1<<20)).Decode(&preview)
				if err == nil {
					_, err = uninstall.ExecuteUninstallPlanWithHome(preview.PlanID, homeDir, appDirs, remnantsOnly, true)
				}
			} else if err == nil {
				_, err = uninstall.ExecuteUninstallWithHome(target, homeDir, appDirs, remnantsOnly, true)
			}
			if err != nil {
				fmt.Fprintf(os.Stderr, "error executing uninstall: %v\n", err)
				os.Exit(1)
			}
		} else {
			fmt.Fprintf(os.Stderr, "Usage: mole-bridge uninstall <--list|--dry-run <app>|--execute <app> [--remnants-only]> [--home <dir>] [--json]\n")
			os.Exit(1)
		}

	default:
		fmt.Fprintf(os.Stderr, "unknown command: %s\n", command)
		os.Exit(1)
	}
}
