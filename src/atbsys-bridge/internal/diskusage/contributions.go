package diskusage

import (
	"fmt"
	"io/fs"
)

// Contribution exposes a scan-local shared-block identity for selection estimates.
// It does not promise exclusive physical reclamation or account for external links.
func Contribution(path string, info fs.FileInfo) (string, int64) {
	size := AllocatedBytes(info)
	if device, inode, _, known := fileIdentity(info); known && info.Mode().IsRegular() {
		if clone, shared, ok := cloneIdentity(path); ok && shared && size > 0 {
			return fmt.Sprintf("clone:%d:%d", device, clone), size
		}
		return fmt.Sprintf("inode:%d:%d", device, inode), size
	}
	return "path:" + path, size
}
