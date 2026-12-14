//go:build (!darwin && !linux) || (darwin && !cgo)

package status

// getSystemCPUUsage returns false on platforms or build configurations without Mach API.
func getSystemCPUUsage() (float64, bool) {
	return 0.0, false
}
