package recent

import "context"

func platformCandidates() candidateSource {
	return func(ctx context.Context, q Query, yield func(string) bool) error {
		return commandCandidates(ctx, "/usr/bin/mdfind", q, yield)
	}
}
