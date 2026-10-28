package recent

import (
	"context"
	"errors"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
	"time"
)

func TestSpotlightCandidatesAppearBeforeFullSizesAndMissingItemsAreFound(t *testing.T) {
	q, b, a, f := fixture(t)
	missed := filepath.Join(a, "not indexed\n文件")
	if err := os.WriteFile(missed, []byte("missing"), 0644); err != nil {
		t.Fatal(err)
	}
	if err := os.Chtimes(missed, q.Until, q.Until); err != nil {
		t.Fatal(err)
	}
	old := q.Since.Add(-1e9)
	if err := os.Chtimes(a, old, old); err != nil {
		t.Fatal(err)
	}
	items := map[string]Entry{}
	var early []Entry
	phase := ""
	summary, err := scan(context.Background(), q, func(e Event) error {
		if e.Type == "recent_progress" {
			phase = e.Phase
		}
		for _, entry := range e.Items {
			items[entry.Path] = entry
			if phase == "spotlight" {
				early = append(early, entry)
			}
		}
		return nil
	}, func(ctx context.Context, query Query, yield func(string) bool) error {
		yield(f)
		yield(f) // Repeated index hits must not inflate the summary.
		return nil
	})
	if err != nil {
		t.Fatal(err)
	}
	if len(early) != 2 || !items[a].MatchedTime.Equal(q.Until) {
		t.Fatalf("missing early results or latest direct match: %#v", early)
	}
	for _, entry := range early {
		if entry.IsDir && !entry.SizePending {
			t.Fatal("unmeasured folder presented as a known size")
		}
	}
	if len(items) != 3 || items[missed].Path == "" || items[a].DiskBytes != 13 || items[a].SizePending {
		t.Fatalf("incomplete full scan: %#v", items)
	}
	if _, ok := items[b]; ok {
		t.Fatal("seed propagated to grandparent")
	}
	if summary.Files != 2 || summary.Folders != 1 || summary.ScanStatus != "complete" {
		t.Fatalf("bad unique counts: %#v", summary)
	}
}

func TestSpotlightCancelKeepsPendingFolderAndStopsBeforeWalk(t *testing.T) {
	q, b, a, f := fixture(t)
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	items := map[string]Entry{}
	summary, err := scan(ctx, q, func(e Event) error {
		for _, entry := range e.Items {
			items[entry.Path] = entry
		}
		return nil
	}, func(ctx context.Context, query Query, yield func(string) bool) error {
		yield(f)
		cancel()
		return ctx.Err()
	})
	if !errors.Is(err, context.Canceled) || !summary.Cancelled || summary.Scanned != 0 {
		t.Fatalf("bad cancellation: %#v %v", summary, err)
	}
	if len(items) != 2 || !items[a].SizePending || items[f].DiskBytes != 6 {
		t.Fatalf("lost results: %#v", items)
	}
	if _, ok := items[b]; ok {
		t.Fatal("ancestor seeded")
	}
}

func TestSpotlightUnavailableStillCompletesFullScan(t *testing.T) {
	q, _, a, f := fixture(t)
	items := map[string]Entry{}
	summary, err := scan(context.Background(), q, func(e Event) error {
		for _, entry := range e.Items {
			items[entry.Path] = entry
		}
		return nil
	}, func(context.Context, Query, func(string) bool) error { return errors.New("index unavailable") })
	if err != nil || summary.ScanStatus != "complete" || len(items) != 2 || items[a].SizePending || items[f].Path == "" {
		t.Fatalf("index failure blocked fallback: %#v %#v %v", items, summary, err)
	}
}

func TestSpotlightStaleResultsAreRemovedAfterWalk(t *testing.T) {
	q, _, a, f := fixture(t)
	items := map[string]Entry{}
	removed := map[string]bool{}
	summary, err := scan(context.Background(), q, func(e Event) error {
		for _, entry := range e.Items {
			items[entry.Path] = entry
		}
		for _, path := range e.Paths {
			delete(items, path)
			removed[path] = true
		}
		return nil
	}, func(ctx context.Context, query Query, yield func(string) bool) error {
		yield(f)
		if err := os.Remove(f); err != nil {
			t.Fatal(err)
		}
		old := q.Since.Add(-1e9)
		if err := os.Chtimes(a, old, old); err != nil {
			t.Fatal(err)
		}
		return nil
	})
	if err != nil || len(items) != 0 || !removed[f] || !removed[a] || summary.Files != 0 || summary.Folders != 0 {
		t.Fatalf("stale candidates survived: %#v %#v %#v %v", items, removed, summary, err)
	}
}

func TestSpotlightValidatesPathsAndSupportsFolderOnlyThroughRootAlias(t *testing.T) {
	q, b, a, f := fixture(t)
	alias := filepath.Join(t.TempDir(), "root alias")
	if err := os.Symlink(q.Root, alias); err != nil {
		t.Skip(err)
	}
	link := filepath.Join(b, "link")
	if err := os.Symlink(a, link); err != nil {
		t.Fatal(err)
	}
	old := q.Since.Add(-1e9)
	if err := os.Chtimes(b, old, old); err != nil {
		t.Fatal(err)
	}
	realRoot, err := filepath.EvalSymlinks(q.Root)
	if err != nil {
		t.Fatal(err)
	}
	relFile, _ := filepath.Rel(q.Root, f)
	relFolder, _ := filepath.Rel(q.Root, a)
	q.Root, q.Files = alias, false
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	items := map[string]Entry{}
	_, _ = scan(ctx, q, func(e Event) error {
		for _, entry := range e.Items {
			items[entry.Path] = entry
		}
		return nil
	}, func(ctx context.Context, query Query, yield func(string) bool) error {
		yield(filepath.Join(realRoot, relFile))
		yield(filepath.Join(alias, "B", "link", "recent.txt"))
		yield(alias + "-outside/file")
		yield(alias)
		yield(filepath.Join(alias, "B")) // Old own timestamp cannot inherit a subfolder's match.
		cancel()
		return ctx.Err()
	})
	expected := filepath.Join(alias, relFolder)
	if len(items) != 1 || !items[expected].SizePending || !items[expected].MatchedTime.Equal(q.Since) {
		t.Fatalf("invalid candidate paths or folder-only matching: %#v", items)
	}
}

func TestSpotlightCommandUsesNulPathsAndAbsoluteBounds(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("POSIX process fixture")
	}
	q, _, _, f := fixture(t)
	q.Since = time.Date(2026, 10, 20, 20, 0, 0, 123456789, time.FixedZone("local", 8*3600))
	q.Until = q.Since.Add(time.Hour)
	t.Setenv("ATB_TEST_SCOPE", q.Root)
	t.Setenv("ATB_TEST_FIRST", f)
	t.Setenv("ATB_TEST_SECOND", filepath.Join(q.Root, "spaces\nand 中文"))
	program := filepath.Join(t.TempDir(), "mdfind fixture")
	script := `#!/bin/sh
[ "$1" = "-0" ] || exit 11
[ "$2" = "-onlyin" ] || exit 12
[ "$3" = "$ATB_TEST_SCOPE" ] || exit 13
[ "$4" = 'kMDItemFSContentChangeDate >= $time.iso(2026-10-20T11:59:59Z) && kMDItemFSContentChangeDate <= $time.iso(2026-10-20T13:00:01Z)' ] || exit 14
printf '%s\000' "$ATB_TEST_FIRST" "$ATB_TEST_SECOND"
`
	if err := os.WriteFile(program, []byte(script), 0755); err != nil {
		t.Fatal(err)
	}
	var paths []string
	err := commandCandidates(context.Background(), program, q, func(path string) bool { paths = append(paths, path); return true })
	if err != nil || len(paths) != 2 || paths[0] != f || paths[1] != filepath.Join(q.Root, "spaces\nand 中文") {
		t.Fatalf("bad process framing/arguments: %#v %v", paths, err)
	}
}

func TestSpotlightCommandTimeoutStopsProcess(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("POSIX process fixture")
	}
	q, _, _, _ := fixture(t)
	program := filepath.Join(t.TempDir(), "slow index")
	if err := os.WriteFile(program, []byte("#!/bin/sh\nexec /bin/sleep 30\n"), 0755); err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithTimeout(context.Background(), 50*time.Millisecond)
	defer cancel()
	start := time.Now()
	err := commandCandidates(ctx, program, q, func(string) bool { t.Fatal("unexpected candidate"); return false })
	if err == nil || time.Since(start) > time.Second {
		t.Fatalf("index query did not stop promptly: %v", err)
	}
}

func TestSpotlightEachQueryIsFreshAndRejectsOldMetadata(t *testing.T) {
	q, _, a, f := fixture(t)
	oldFile := filepath.Join(a, "indexed-but-old")
	if err := os.WriteFile(oldFile, []byte("old"), 0644); err != nil {
		t.Fatal(err)
	}
	old := q.Since.Add(-time.Hour)
	for _, path := range []string{oldFile, a} {
		if err := os.Chtimes(path, old, old); err != nil {
			t.Fatal(err)
		}
	}
	calls := 0
	source := func(ctx context.Context, query Query, yield func(string) bool) error {
		calls++
		yield(oldFile)
		yield(f)
		return nil
	}
	for run := 0; run < 2; run++ {
		var paths []string
		_, err := scan(context.Background(), q, func(e Event) error {
			for _, entry := range e.Items {
				paths = append(paths, entry.Path)
			}
			return nil
		}, source)
		if err != nil {
			t.Fatal(err)
		}
		for _, path := range paths {
			if strings.HasSuffix(path, "indexed-but-old") {
				t.Fatal("stale index time was trusted")
			}
		}
		if run == 0 {
			if err := os.Chtimes(f, old, old); err != nil {
				t.Fatal(err)
			}
		} else if len(paths) != 0 {
			t.Fatalf("previous query state leaked: %#v", paths)
		}
	}
	if calls != 2 {
		t.Fatal("candidate query was reused")
	}
}

func TestSpotlightInaccessibleFolderKeepsUnknownSize(t *testing.T) {
	if runtime.GOOS == "windows" || os.Geteuid() == 0 {
		t.Skip("POSIX permissions required")
	}
	q, _, a, _ := fixture(t)
	if err := os.Chtimes(a, q.Since, q.Since); err != nil {
		t.Fatal(err)
	}
	items := map[string]Entry{}
	defer os.Chmod(a, 0755)
	summary, err := scan(context.Background(), q, func(e Event) error {
		for _, entry := range e.Items {
			items[entry.Path] = entry
		}
		return nil
	}, func(ctx context.Context, query Query, yield func(string) bool) error {
		yield(a)
		return os.Chmod(a, 0000)
	})
	if err != nil || summary.ScanStatus != "partial" || !items[a].SizePending {
		t.Fatalf("unreadable folder was given a zero size: %#v %#v %v", items, summary, err)
	}
}

func TestSpotlightStaleCandidateRemovedDespiteUnrelatedPermissionFailure(t *testing.T) {
	if runtime.GOOS == "windows" || os.Geteuid() == 0 {
		t.Skip("POSIX permissions required")
	}
	q, _, a, f := fixture(t)
	blocked := filepath.Join(q.Root, "unreadable")
	if err := os.Mkdir(blocked, 0000); err != nil {
		t.Fatal(err)
	}
	defer os.Chmod(blocked, 0755)
	items := map[string]Entry{}
	summary, err := scan(context.Background(), q, func(e Event) error {
		for _, entry := range e.Items {
			items[entry.Path] = entry
		}
		for _, path := range e.Paths {
			delete(items, path)
		}
		return nil
	}, func(ctx context.Context, query Query, yield func(string) bool) error {
		yield(f)
		if err := os.Remove(f); err != nil {
			t.Fatal(err)
		}
		old := q.Since.Add(-time.Hour)
		return os.Chtimes(a, old, old)
	})
	if err != nil || summary.ScanStatus != "partial" {
		t.Fatalf("bad coverage: %#v %v", summary, err)
	}
	if _, exists := items[f]; exists {
		t.Fatal("deleted candidate survived an unrelated permission error")
	}
}

func TestSpotlightCandidateTypeReplacementKeepsCounts(t *testing.T) {
	q, _, _, f := fixture(t)
	items := map[string]Entry{}
	summary, err := scan(context.Background(), q, func(e Event) error {
		for _, entry := range e.Items {
			items[entry.Path] = entry
		}
		for _, path := range e.Paths {
			delete(items, path)
		}
		return nil
	}, func(ctx context.Context, query Query, yield func(string) bool) error {
		yield(f)
		if err := os.Remove(f); err != nil {
			t.Fatal(err)
		}
		if err := os.Mkdir(f, 0755); err != nil {
			t.Fatal(err)
		}
		if err := os.Chtimes(f, q.Until, q.Until); err != nil {
			t.Fatal(err)
		}
		yield(f)
		return nil
	})
	if err != nil || len(items) != 1 || !items[f].IsDir || summary.Files != 0 || summary.Folders != 1 {
		t.Fatalf("type replacement miscounted: %#v %#v %v", items, summary, err)
	}
}
