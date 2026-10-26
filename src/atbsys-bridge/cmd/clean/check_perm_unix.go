//go:build darwin || linux || freebsd || netbsd || openbsd || dragonfly

package clean

import (
	"fmt"
	"syscall"
)

// checkWritable confirms the process has write permission on the path via access(W_OK).
func checkWritable(path string) error {
	// 2 is W_OK in POSIX access(2)
	if err := syscall.Access(path, 2); err != nil {
		return fmt.Errorf("permission denied for %s: %w", path, err)
	}
	return nil
}
