package recent

import (
	"context"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestMinimumSizeKeepsBoundaryAndEntireFolderSize(t *testing.T) {
	q, b, a, _ := fixture(t)
	boundary := filepath.Join(a, "boundary")
	small := filepath.Join(a, "small")
	deep := filepath.Join(a, "deep")
	if err := os.Mkdir(deep, 0755); err != nil {
		t.Fatal(err)
	}
	oldFile := filepath.Join(deep, "old")
	for path, size := range map[string]int{boundary: 1024, small: 3, oldFile: 7} {
		if err := os.WriteFile(path, make([]byte, size), 0644); err != nil {
			t.Fatal(err)
		}
	}
	old := q.Since.Add(-time.Hour)
	for _, path := range []string{a, deep, oldFile} {
		if err := os.Chtimes(path, old, old); err != nil {
			t.Fatal(err)
		}
	}
	if err := os.Chtimes(boundary, q.Since, q.Since); err != nil {
		t.Fatal(err)
	}
	if err := os.Chtimes(small, q.Until, q.Until); err != nil {
		t.Fatal(err)
	}
	q.MinFileBytes = 1024
	items, summary := collect(t, q)
	if len(items) != 2 || items[boundary].DiskBytes != 1024 || items[a].DiskBytes != 1040 || !items[a].MatchedTime.Equal(q.Since) {
		t.Fatalf("wrong boundary, timestamp or complete folder size: %#v", items)
	}
	if _, ok := items[b]; ok {
		t.Fatal("match propagated to ancestor")
	}
	if summary.Files != 1 || summary.Folders != 1 {
		t.Fatalf("wrong counts: %#v", summary)
	}
	q.Files = false
	items, _ = collect(t, q)
	if len(items) != 1 || items[a].DiskBytes != 1040 {
		t.Fatalf("folder-only filtering differs: %#v", items)
	}
	q.Files, q.Folders = true, false
	items, _ = collect(t, q)
	if len(items) != 1 || items[boundary].Path == "" {
		t.Fatalf("file-only filter differs: %#v", items)
	}
}

func TestMinimumSizeIgnoresSmallFileParentButKeepsOwnDirectoryMatch(t *testing.T) {
	q, _, a, _ := fixture(t)
	q.MinFileBytes = 7
	items, _ := collect(t, q)
	if len(items) != 0 {
		t.Fatalf("small file triggered a match: %#v", items)
	}
	if err := os.Chtimes(a, q.Since, q.Since); err != nil {
		t.Fatal(err)
	}
	items, _ = collect(t, q)
	if len(items) != 1 || items[a].DiskBytes != 6 {
		t.Fatalf("own directory timestamp was size-filtered: %#v", items)
	}
	q.MinFileBytes = -1
	summary, err := Scan(context.Background(), q, func(Event) error { return nil })
	if err == nil || summary.ErrorCode != "invalid_query" {
		t.Fatal("negative threshold accepted")
	}
}

func TestMinimumSizeSpotlightValidatesAndRemovesShrunkCandidates(t *testing.T) {
	q, _, a, f := fixture(t)
	q.MinFileBytes = 6
	items := map[string]Entry{}
	var initial []Entry
	phase := ""
	summary, err := scan(context.Background(), q, func(e Event) error {
		if e.Type == "recent_progress" {
			phase = e.Phase
		}
		for _, entry := range e.Items {
			items[entry.Path] = entry
			if phase == "spotlight" {
				initial = append(initial, entry)
			}
		}
		for _, path := range e.Paths {
			delete(items, path)
		}
		return nil
	}, func(ctx context.Context, query Query, yield func(string) bool) error {
		yield(f)
		if err := os.Truncate(f, 5); err != nil {
			t.Fatal(err)
		}
		if err := os.Chtimes(f, q.Since, q.Since); err != nil {
			t.Fatal(err)
		}
		yield(f) // A stale index size cannot bring a now-small file back.
		return nil
	})
	if err != nil || len(initial) != 2 || len(items) != 0 || summary.Files != 0 || summary.Folders != 0 {
		t.Fatalf("shrunk candidates survived: %#v %#v %#v %v (%s)", initial, items, summary, err, a)
	}
}

func TestMinimumSizeSpotlightPredicateKeepsDirectoryCandidates(t *testing.T) {
	q, _, _, _ := fixture(t)
	q.MinFileBytes = 1048576
	if !strings.Contains(spotlightQuery(q), `&& (kMDItemFSSize >= 1048576 || kMDItemContentTypeTree == "public.directory")`) {
		t.Fatal("size predicate omitted directories")
	}
	q.Folders = false
	query := spotlightQuery(q)
	if !strings.Contains(query, "&& kMDItemFSSize >= 1048576") || strings.Contains(query, "public.directory") {
		t.Fatalf("file-only index query includes folders: %s", query)
	}
	q.MinFileBytes = 0
	if strings.Contains(spotlightQuery(q), "kMDItemFSSize") {
		t.Fatal("disabled filter still constrains index query")
	}
}

func TestMinimumSizeUsesLogicalSparseSizeBeyondTwoGiB(t *testing.T) {
	q, _, a, f := fixture(t)
	if err := os.Truncate(f, 3*1024*1024*1024); err != nil {
		t.Fatal(err)
	}
	if err := os.Chtimes(f, q.Since, q.Since); err != nil {
		t.Fatal(err)
	}
	q.MinFileBytes = 2 * 1024 * 1024 * 1024
	items, _ := collect(t, q)
	if len(items) != 2 || items[f].Path == "" || items[a].Path == "" {
		t.Fatalf("sparse logical size was confused with disk usage: %#v", items)
	}
}
