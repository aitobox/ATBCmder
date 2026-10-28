//go:build !darwin

package recent

func platformCandidates() candidateSource { return nil }
