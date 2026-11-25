package safety

import (
	"bufio"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"testing"
)

// A reviewed inode moved under Documents is still inside the HOME anchor. The
// unlink boundary must retain it after the reviewed cache ancestor is replaced.
func TestAuditReviewRejectsParentRedirectionDuringRemoval(t *testing.T) {
	home, err := filepath.EvalSymlinks(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	cache := filepath.Join(home, "Library", "Caches", "Example")
	saved := filepath.Join(home, "Documents", "Saved")
	if err := os.MkdirAll(cache, 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.MkdirAll(filepath.Dir(saved), 0700); err != nil {
		t.Fatal(err)
	}
	const count = 3000
	for index := range count {
		name := filepath.Join(cache, fmt.Sprintf("%04d", index))
		if err := os.WriteFile(name, []byte("retained after move"), 0600); err != nil {
			t.Fatal(err)
		}
	}
	snapshot, err := SnapshotPath(cache)
	if err != nil {
		t.Fatal(err)
	}
	root, err := os.OpenRoot(home)
	if err != nil {
		t.Fatal(err)
	}
	defer root.Close()
	if runtime.GOOS != "darwin" {
		t.Skip("atomic directory/symlink exchange uses Darwin renamex_np")
	}
	linkTarget, err := filepath.Rel(filepath.Dir(cache), saved)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink(linkTarget, saved); err != nil {
		t.Fatal(err)
	}
	script := `import ctypes, os, sys
libc = ctypes.CDLL(None, use_errno=True)
rename = libc.renamex_np
rename.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
rename.restype = ctypes.c_int
print("ready", flush=True)
while os.path.exists(sys.argv[1]):
    pass
if rename(os.fsencode(sys.argv[2]), os.fsencode(sys.argv[3]), 2):
    raise OSError(ctypes.get_errno(), "atomic swap")
`
	process := exec.Command("python3", "-c", script, filepath.Join(cache, "2999"), cache, saved)
	output, err := process.StdoutPipe()
	if err != nil {
		t.Fatal(err)
	}
	if err := process.Start(); err != nil {
		t.Fatal(err)
	}
	defer func() { _ = process.Process.Kill() }()
	if _, err := bufio.NewReader(output).ReadString('\n'); err != nil {
		t.Fatal(err)
	}
	removeErr := RemoveReviewed(root, home, snapshot, nil)
	if err := process.Wait(); err != nil {
		t.Fatal(err)
	}
	entries, err := os.ReadDir(saved)
	if err != nil {
		t.Fatal(err)
	}
	t.Logf("retained=%d error=%v", len(entries), removeErr)
	// A few entries may finish before the swap. Most must survive afterwards.
	if len(entries) < count/2 {
		t.Fatalf("redirected ancestor allowed deletion in Documents: retained=%d/%d error=%v", len(entries), count, removeErr)
	}
}
