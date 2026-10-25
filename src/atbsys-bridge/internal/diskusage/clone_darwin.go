//go:build darwin

package diskusage

import (
	"encoding/binary"
	"syscall"
	"unsafe"
)

// APFS extended common attributes belong in forkAttr when requesting
// FSOPT_ATTR_CMN_EXTENDED. See Mole cmd/analyze/clone_darwin.go.
const (
	attrCmnextCloneID    uint32 = 0x00000100
	attrCmnextExtFlags   uint32 = 0x00000200
	efSharesAllBlocks    uint64 = 0x00000040
	fsoptNoFollow               = 0x00000001
	fsoptAttrCmnExtended        = 0x00000020
)

type attrList struct {
	bitmapCount uint16
	reserved    uint16
	commonAttr  uint32
	volAttr     uint32
	dirAttr     uint32
	fileAttr    uint32
	forkAttr    uint32
}

// A missing/unsupported clone identity falls back to per-file accounting.
// An edited clone counts in full because macOS cannot report its shared bytes.
func cloneIdentity(path string) (cloneID uint64, sharesAll bool, ok bool) {
	p, err := syscall.BytePtrFromString(path)
	if err != nil {
		return 0, false, false
	}
	list := attrList{bitmapCount: 5, forkAttr: attrCmnextCloneID | attrCmnextExtFlags}
	var buf [20]byte
	_, _, errno := syscall.Syscall6(syscall.SYS_GETATTRLIST,
		uintptr(unsafe.Pointer(p)), uintptr(unsafe.Pointer(&list)),
		uintptr(unsafe.Pointer(&buf[0])), uintptr(len(buf)),
		fsoptNoFollow|fsoptAttrCmnExtended, 0)
	if errno != 0 || binary.LittleEndian.Uint32(buf[0:4]) < uint32(len(buf)) {
		return 0, false, false
	}
	return binary.LittleEndian.Uint64(buf[4:12]), binary.LittleEndian.Uint64(buf[12:20])&efSharesAllBlocks != 0, true
}
