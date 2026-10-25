//go:build darwin || linux || freebsd || netbsd || openbsd || dragonfly

package diskusage

import (
	"io/fs"
	"syscall"
)

func allocatedBytes(info fs.FileInfo) (int64, bool) {
	stat, ok := info.Sys().(*syscall.Stat_t)
	if !ok {
		return 0, false
	}
	// Avoid overflow on a malformed or unusual filesystem response.
	if stat.Blocks > (1<<63-1)/512 {
		return info.Size(), true
	}
	return stat.Blocks * 512, true
}

func fileIdentity(info fs.FileInfo) (device, inode, links uint64, ok bool) {
	stat, ok := info.Sys().(*syscall.Stat_t)
	if !ok {
		return 0, 0, 0, false
	}
	return uint64(stat.Dev), stat.Ino, uint64(stat.Nlink), true
}
