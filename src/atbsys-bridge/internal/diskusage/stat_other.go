//go:build !darwin && !linux && !freebsd && !netbsd && !openbsd && !dragonfly

package diskusage

import "io/fs"

func allocatedBytes(fs.FileInfo) (int64, bool)                { return 0, false }
func fileIdentity(fs.FileInfo) (uint64, uint64, uint64, bool) { return 0, 0, 0, false }
