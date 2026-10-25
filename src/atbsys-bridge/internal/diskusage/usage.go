// Package diskusage measures allocated-capped file sizes for a single scan.
// Its totals describe disk usage, not bytes guaranteed to be freed by deletion.
package diskusage

import (
	"io/fs"
	"sync"
)

type inodeKey struct{ device, inode uint64 }
type cloneKey struct{ device, clone uint64 }

// Counter attributes hardlinks and fully shared APFS clones to the first path
// encountered in a scan. A counter must not be reused across independent scans.
// Its zero value is ready for use and its methods are safe for concurrent use.
type Counter struct {
	mu     sync.Mutex
	inodes map[inodeKey]struct{}
	clones map[cloneKey]struct{}
}

// NewCounter creates an independent scan scope.
func NewCounter() *Counter { return &Counter{} }

// AllocatedBytes caps allocated blocks at logical length, matching Mole's
// sparse/compressed-file accounting. Platforms without block data use length.
func AllocatedBytes(info fs.FileInfo) int64 {
	logical := max(info.Size(), 0)
	if blocks, ok := allocatedBytes(info); ok {
		return min(max(blocks, 0), logical)
	}
	return logical
}

// Measure returns the usage attributed to path in this scan. It does not infer
// exclusive ownership: links outside the scan and partially shared clones may
// still own the same blocks. Non-regular files are never deduplicated.
func (c *Counter) Measure(path string, info fs.FileInfo) int64 {
	size := AllocatedBytes(info)
	if c == nil || !info.Mode().IsRegular() {
		return size
	}
	device, inode, links, ok := fileIdentity(info)
	if !ok {
		return size
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	if _, exists := c.inodes[inodeKey{device, inode}]; exists {
		return 0
	}
	if links > 1 {
		if c.inodes == nil {
			c.inodes = make(map[inodeKey]struct{})
		}
		key := inodeKey{device, inode}
		if _, exists := c.inodes[key]; exists {
			return 0
		}
		c.inodes[key] = struct{}{}
	}
	if size > 0 {
		if cloneID, sharesAll, known := cloneIdentity(path); known && sharesAll {
			if c.clones == nil {
				c.clones = make(map[cloneKey]struct{})
			}
			key := cloneKey{device, cloneID}
			if _, exists := c.clones[key]; exists {
				return 0
			}
			c.clones[key] = struct{}{}
		}
	}
	return size
}
