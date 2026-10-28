package main

import (
	"context"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"os"
	"os/signal"
	"syscall"
	"time"

	"github.com/aitobox/atbcmder/mole-bridge/cmd/recent"
)

// runRecent writes bounded NDJSON records, including partial results on SIGTERM.
func runRecent(args []string, output io.Writer) error {
	flags := flag.NewFlagSet("recent", flag.ContinueOnError)
	root := flags.String("path", "", "directory to scan")
	sinceText := flags.String("since", "", "inclusive RFC3339 start")
	untilText := flags.String("until", "", "inclusive RFC3339 end")
	files := flags.Bool("files", true, "include files")
	folders := flags.Bool("folders", true, "include folders")
	minFileBytes := flags.Int64("min-file-bytes", 0, "minimum logical file size in bytes (inclusive)")
	_ = flags.Bool("json", true, "stream NDJSON")
	if err := flags.Parse(args); err != nil {
		return err
	}
	if flags.NArg() != 0 {
		return fmt.Errorf("unexpected positional arguments")
	}
	since, err := time.Parse(time.RFC3339Nano, *sinceText)
	if err != nil {
		return fmt.Errorf("invalid --since: %w", err)
	}
	until, err := time.Parse(time.RFC3339Nano, *untilText)
	if err != nil {
		return fmt.Errorf("invalid --until: %w", err)
	}
	ctx, cancel := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer cancel()
	encoder := json.NewEncoder(output)
	summary, scanErr := recent.Scan(ctx, recent.Query{
		Root: *root, Since: since, Until: until, Files: *files, Folders: *folders, MinFileBytes: *minFileBytes,
	}, func(event recent.Event) error { return encoder.Encode(event) })
	if err := encoder.Encode(recent.Event{Type: "recent_finished", Summary: &summary}); err != nil {
		return err
	}
	return scanErr
}
