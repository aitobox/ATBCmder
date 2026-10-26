//go:build !darwin && !linux && !freebsd && !netbsd && !openbsd && !dragonfly

package clean

func checkWritable(path string) error {
	return nil
}
