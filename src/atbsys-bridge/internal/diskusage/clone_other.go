//go:build !darwin

package diskusage

func cloneIdentity(string) (uint64, bool, bool) { return 0, false, false }
