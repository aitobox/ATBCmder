package uninstall

import (
	"runtime"
	"testing"
)

// skipUnlessMacOS skips tests that uninstall a real .app bundle: they rely on
// macOS paths such as /private/tmp and on Finder's Trash.
func skipUnlessMacOS(t *testing.T) {
	t.Helper()
	if runtime.GOOS != "darwin" {
		t.Skip("macOS-only: uninstalls a .app bundle")
	}
}
