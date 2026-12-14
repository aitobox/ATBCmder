//go:build (!darwin && !linux) || (darwin && !cgo)

package status

import "context"

func (c *collector) collectNativeProcesses(context.Context) ([]ProcessInfo, float64, bool) {
	return nil, 0, false
}
