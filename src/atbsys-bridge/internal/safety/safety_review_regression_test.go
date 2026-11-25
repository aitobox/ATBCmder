package safety

import (
	"os"
	"path/filepath"
	"testing"
)

func TestReviewSnapshotManifestCannotDeleteOutsideCandidate(t *testing.T) {
	home, err := filepath.EvalSymlinks(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	candidate := filepath.Join(home, "cache")
	if err := os.Mkdir(candidate, 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(candidate, "disposable"), []byte("cache"), 0600); err != nil {
		t.Fatal(err)
	}
	personal := filepath.Join(home, "personal-document")
	if err := os.WriteFile(personal, []byte("keep"), 0600); err != nil {
		t.Fatal(err)
	}
	reviewed, err := SnapshotPath(candidate)
	if err != nil {
		t.Fatal(err)
	}
	unrelated, err := SnapshotPath(personal)
	if err != nil {
		t.Fatal(err)
	}
	// Corrupt the consumed manifest while retaining the real candidate digest.
	// Validation must bind the exact nodes consumed by RemoveReviewed.
	reviewed.Nodes = append(reviewed.Nodes, unrelated.Nodes...)
	root, err := os.OpenRoot(home)
	if err != nil {
		t.Fatal(err)
	}
	defer root.Close()
	removeErr := RemoveReviewed(root, home, reviewed, nil)
	if _, err := os.Stat(personal); err != nil {
		t.Fatalf("unreviewed personal document was removed through modified manifest: %v (remove error: %v)", err, removeErr)
	}
	if removeErr == nil {
		t.Fatal("modified manifest must be rejected before any removal")
	}
}
