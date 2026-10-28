package recent

import (
	"context"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
	"time"

	"github.com/aitobox/atbcmder/mole-bridge/internal/diskusage"
)

func fixture(t *testing.T) (Query, string, string, string) {
	t.Helper()
	root := t.TempDir()
	b := filepath.Join(root, "B")
	a := filepath.Join(b, "A")
	if err := os.MkdirAll(a, 0755); err != nil {
		t.Fatal(err)
	}
	f := filepath.Join(a, "recent.txt")
	if err := os.WriteFile(f, []byte("recent"), 0644); err != nil {
		t.Fatal(err)
	}
	since := time.Date(2026, 10, 20, 12, 0, 0, 0, time.UTC)
	old := since.Add(-24 * time.Hour)
	for _, path := range []string{root, b, a} {
		if err := os.Chtimes(path, old, old); err != nil {
			t.Fatal(err)
		}
	}
	if err := os.Chtimes(f, since, since); err != nil {
		t.Fatal(err)
	}
	return Query{Root: root, Since: since, Until: since.Add(time.Hour), Files: true, Folders: true}, b, a, f
}

func collect(t *testing.T, q Query) (map[string]Entry, Summary) {
	t.Helper()
	items := map[string]Entry{}
	summary, err := Scan(context.Background(), q, func(e Event) error {
		for _, item := range e.Items {
			items[item.Path] = item
		}
		return nil
	})
	if err != nil {
		t.Fatal(err)
	}
	return items, summary
}

func TestOnlyImmediateParentMatches(t *testing.T) {
	q, b, a, f := fixture(t)
	items, summary := collect(t, q)
	if len(items) != 2 || items[a].Path == "" || items[f].Path == "" {
		t.Fatalf("want file and A only: %#v", items)
	}
	if _, ok := items[b]; ok {
		t.Fatal("file match propagated to grandparent B")
	}
	if _, ok := items[q.Root]; ok {
		t.Fatal("root must not be listed")
	}
	if summary.Files != 1 || summary.Folders != 1 || summary.ScanStatus != "complete" {
		t.Fatalf("bad summary: %#v", summary)
	}
}

func TestFolderOnlyStillChecksFilesAndCountsEntireSubtree(t *testing.T) {
	q, _, a, _ := fixture(t)
	q.Files = false
	deep := filepath.Join(a, "old", "deeper", "again", "leaf")
	if err := os.MkdirAll(deep, 0755); err != nil {
		t.Fatal(err)
	}
	oldFile := filepath.Join(deep, "old.bin")
	if err := os.WriteFile(oldFile, make([]byte, 8192), 0644); err != nil {
		t.Fatal(err)
	}
	old := q.Since.Add(-time.Hour)
	if err := os.Chtimes(oldFile, old, old); err != nil {
		t.Fatal(err)
	}
	items, _ := collect(t, q)
	if items[a].DiskBytes != 8198 {
		t.Fatalf("want full A size 8198, got %#v", items[a])
	}
	if !items[a].MatchedTime.Equal(q.Since) {
		t.Fatalf("wrong direct-file match time: %#v", items[a])
	}
	for _, item := range items {
		if !item.IsDir {
			t.Fatal("file shown with files disabled")
		}
	}
}

func TestOwnDirectoryTimeAndHistoricalBounds(t *testing.T) {
	q, b, a, f := fixture(t)
	if err := os.Chtimes(b, q.Until, q.Until); err != nil {
		t.Fatal(err)
	}
	future := filepath.Join(a, "newer.txt")
	if err := os.WriteFile(future, []byte("future"), 0644); err != nil {
		t.Fatal(err)
	}
	if err := os.Chtimes(future, q.Until.Add(time.Hour), q.Until.Add(time.Hour)); err != nil {
		t.Fatal(err)
	}
	items, _ := collect(t, q)
	if items[b].Path == "" || items[f].Path == "" || items[a].Path == "" {
		t.Fatalf("inclusive bounds or historical matching failed: %#v", items)
	}
	if _, ok := items[future]; ok {
		t.Fatal("future file matched historical interval")
	}
	if !items[a].MatchedTime.Equal(q.Since) {
		t.Fatal("out-of-range newer file hid the historical match")
	}
}

func TestIndependentFolderSizesDeduplicateHardlinks(t *testing.T) {
	q, b, a, f := fixture(t)
	if err := os.Link(f, filepath.Join(b, "other-link")); err != nil {
		t.Skip(err)
	}
	if err := os.Link(f, filepath.Join(a, "same-folder-link")); err != nil {
		t.Fatal(err)
	}
	items, _ := collect(t, q)
	if items[a].DiskBytes != 6 || items[b].DiskBytes != 6 {
		t.Fatalf("per-subtree dedup failed: A=%d B=%d", items[a].DiskBytes, items[b].DiskBytes)
	}
	if items[f].DiskBytes != 6 || items[filepath.Join(b, "other-link")].DiskBytes != 6 {
		t.Fatal("independent file rows must not be zeroed by another path")
	}
}

func TestHiddenDeepFilesAndSymlinkLoop(t *testing.T) {
	q, _, a, _ := fixture(t)
	deep := filepath.Join(a, ".hidden", "one", "two", "three", "four")
	if err := os.MkdirAll(deep, 0755); err != nil {
		t.Fatal(err)
	}
	f := filepath.Join(deep, ".file")
	if err := os.WriteFile(f, []byte("hidden"), 0644); err != nil {
		t.Fatal(err)
	}
	if err := os.Chtimes(f, q.Since, q.Since); err != nil {
		t.Fatal(err)
	}
	if runtime.GOOS != "windows" {
		if err := os.Symlink(q.Root, filepath.Join(a, "loop")); err != nil {
			t.Fatal(err)
		}
	}
	items, _ := collect(t, q)
	if items[f].Path == "" || items[deep].Path == "" {
		t.Fatal("hidden or deep items were omitted")
	}
	if _, ok := items[filepath.Join(a, "loop")]; ok {
		t.Fatal("symlink must be excluded")
	}
}

func TestCancellationAndInvalidQuery(t *testing.T) {
	q, _, _, _ := fixture(t)
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	summary, err := Scan(ctx, q, func(Event) error { return nil })
	if !errors.Is(err, context.Canceled) || !summary.Cancelled {
		t.Fatalf("cancellation lost: %#v %v", summary, err)
	}
	q.Since, q.Until = q.Until, q.Since
	if _, err := Scan(context.Background(), q, func(Event) error { return nil }); err == nil {
		t.Fatal("reversed interval accepted")
	}
}

func TestUnreadableDirectoryDoesNotHideReadableSibling(t *testing.T) {
	if runtime.GOOS == "windows" || os.Geteuid() == 0 {
		t.Skip("requires POSIX permissions")
	}
	q, _, a, f := fixture(t)
	blocked := filepath.Join(a, "blocked")
	if err := os.Mkdir(blocked, 0000); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = os.Chmod(blocked, 0755) })
	items, summary := collect(t, q)
	if items[f].Path == "" || items[a].ScanStatus != "partial" || summary.ErrorCount == 0 || summary.ScanStatus != "partial" {
		t.Fatalf("partial coverage not exposed: %#v %#v", items, summary)
	}
}

func TestEmptyFolderOwnTimestampAndFileOnlyOutput(t *testing.T) {
	q, _, a, _ := fixture(t)
	empty := filepath.Join(a, "empty")
	if err := os.Mkdir(empty, 0755); err != nil {
		t.Fatal(err)
	}
	if err := os.Chtimes(empty, q.Since, q.Since); err != nil {
		t.Fatal(err)
	}
	items, _ := collect(t, q)
	if items[empty].Path == "" || items[empty].DiskBytes != 0 {
		t.Fatal("empty folder's own timestamp was ignored")
	}
	q.Folders = false
	items, _ = collect(t, q)
	for _, entry := range items {
		if entry.IsDir {
			t.Fatal("folder emitted with folders disabled")
		}
	}
}

func TestSparseLargeFileUsesAllocatedBytes(t *testing.T) {
	q, _, a, _ := fixture(t)
	path := filepath.Join(a, "sparse")
	f, err := os.Create(path)
	if err != nil {
		t.Fatal(err)
	}
	if err := f.Truncate(5_000_000_000); err != nil {
		f.Close()
		t.Skip(err)
	}
	if err := f.Close(); err != nil {
		t.Fatal(err)
	}
	if err := os.Chtimes(path, q.Since, q.Since); err != nil {
		t.Fatal(err)
	}
	info, err := os.Stat(path)
	if err != nil {
		t.Fatal(err)
	}
	items, _ := collect(t, q)
	if got, want := items[path].DiskBytes, diskusage.AllocatedBytes(info); got != want {
		t.Fatalf("logical length used instead of allocation: got %d want %d", got, want)
	}
	if items[a].DiskBytes != items[path].DiskBytes+6 {
		t.Fatal("sparse subtree size inconsistent")
	}
}

func TestSharedAPFSCloneIsCountedOncePerFolder(t *testing.T) {
	if runtime.GOOS != "darwin" {
		t.Skip("requires APFS clones")
	}
	q, _, a, f := fixture(t)
	clone := filepath.Join(a, "clone")
	if err := exec.Command("/bin/cp", "-c", f, clone).Run(); err != nil {
		t.Skip(err)
	}
	originalInfo, _ := os.Stat(f)
	cloneInfo, _ := os.Stat(clone)
	originalKey, _ := diskusage.Contribution(f, originalInfo)
	cloneKey, _ := diskusage.Contribution(clone, cloneInfo)
	if !strings.HasPrefix(originalKey, "clone:") || cloneKey != originalKey {
		t.Skip("filesystem does not expose fully shared clone identity")
	}
	items, _ := collect(t, q)
	if items[a].DiskBytes != 6 {
		t.Fatalf("shared clone counted twice: %d", items[a].DiskBytes)
	}
}

func TestStreamBatchesAreBoundedAndCancellationRetainsRows(t *testing.T) {
	q, _, a, _ := fixture(t)
	for i := 0; i < 1400; i++ {
		path := filepath.Join(a, fmt.Sprintf("file-%04d", i))
		if err := os.WriteFile(path, []byte("data"), 0644); err != nil {
			t.Fatal(err)
		}
		if err := os.Chtimes(path, q.Since, q.Since); err != nil {
			t.Fatal(err)
		}
	}
	items, summary := collect(t, q)
	if summary.Files != 1401 || len(items) < 1401 {
		t.Fatalf("results were truncated: %#v", summary)
	}
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	rows := 0
	summary, err := Scan(ctx, q, func(event Event) error {
		if len(event.Items) > 128 {
			t.Fatalf("unbounded batch: %d", len(event.Items))
		}
		rows += len(event.Items)
		if rows >= 128 {
			cancel()
		}
		return nil
	})
	if !errors.Is(err, context.Canceled) || !summary.Cancelled || rows < 128 {
		t.Fatalf("partial results lost: %#v %v", summary, err)
	}
}

func TestStreamFailureAndVanishingRootAreReported(t *testing.T) {
	q, _, _, _ := fixture(t)
	broken := errors.New("closed output")
	_, err := Scan(context.Background(), q, func(Event) error { return broken })
	if !errors.Is(err, broken) {
		t.Fatalf("stream failure swallowed: %v", err)
	}
	root := t.TempDir()
	q.Root = root
	summary, err := Scan(context.Background(), q, func(event Event) error {
		if event.Type == "recent_progress" {
			_ = os.Remove(root)
		}
		return nil
	})
	if err == nil || summary.ScanStatus != "unavailable" || summary.ErrorCode != "not_found" {
		t.Fatalf("vanishing root: %#v %v", summary, err)
	}
}
