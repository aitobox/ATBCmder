package recent

import (
	"bufio"
	"bytes"
	"context"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"time"

	"github.com/aitobox/atbcmder/mole-bridge/internal/diskusage"
)

// A candidate source is only a hint. It must honor cancellation and never
// replaces the authoritative full walk. No state is retained between queries.
type candidateSource func(context.Context, Query, func(string) bool) error

var errExcludedCandidate = errors.New("candidate is outside scope or is a symlink/special item")

func (s *scanner) seedCandidates(source candidateSource) {
	s.send(Event{Type: "recent_progress", Phase: "spotlight", Path: s.root})
	ctx, cancel := context.WithTimeout(s.ctx, 2*time.Second)
	defer cancel()
	q := s.query
	q.Root = s.realRoot
	lastFlush := time.Now()
	_ = source(ctx, q, func(path string) bool {
		if s.stopped() || ctx.Err() != nil {
			return false
		}
		s.seed(path)
		if s.summary.Files+s.summary.Folders <= 2 || time.Since(lastFlush) >= 100*time.Millisecond {
			s.flush()
			lastFlush = time.Now()
		}
		return !s.stopped() && ctx.Err() == nil
	}) // Missing/disabled/stale Spotlight always falls back to the full walk.
	s.flush()
}

func relativeWithin(root, path string) (string, bool) {
	rel, err := filepath.Rel(root, path)
	return rel, err == nil && rel != ".." && !strings.HasPrefix(rel, ".."+string(filepath.Separator))
}

func (s *scanner) candidatePath(path string) (string, os.FileInfo, error) {
	if !filepath.IsAbs(path) {
		return "", nil, errExcludedCandidate
	}
	path = filepath.Clean(path)
	rel, inside := relativeWithin(s.root, path)
	if !inside {
		rel, inside = relativeWithin(s.realRoot, path)
	}
	if !inside || rel == "." {
		return "", nil, errExcludedCandidate
	}
	// Index results can be physical paths when the selected root is an alias.
	// Reconstruct the selected path, excluding every descendant symlink.
	current := s.root
	var info os.FileInfo
	parts := strings.Split(rel, string(filepath.Separator))
	for i, part := range parts {
		if s.stopped() {
			return "", nil, s.ctx.Err()
		}
		current = filepath.Join(current, part)
		var err error
		info, err = os.Lstat(current)
		if err != nil {
			return "", nil, err
		}
		if info.Mode()&os.ModeSymlink != 0 || (i < len(parts)-1 && !info.IsDir()) {
			return "", nil, errExcludedCandidate
		}
	}
	if !info.IsDir() && !info.Mode().IsRegular() {
		return "", nil, errExcludedCandidate
	}
	return current, info, nil
}

func (s *scanner) seed(path string) {
	path, info, _ := s.candidatePath(path)
	if info == nil || !s.inRange(info.ModTime()) {
		return
	}
	if info.IsDir() {
		if s.query.Folders {
			s.seedEntry(Entry{Path: path, IsDir: true, MatchedTime: info.ModTime(), ScanStatus: "partial", SizePending: true})
		}
		return
	}
	if !info.Mode().IsRegular() || !s.fileMatches(info) {
		return
	}
	if s.query.Files {
		s.seedEntry(Entry{Path: path, DiskBytes: diskusage.AllocatedBytes(info), MatchedTime: info.ModTime(), ScanStatus: "complete"})
	}
	// Only the immediate parent receives the file's modification match.
	parent := filepath.Dir(path)
	if s.query.Folders && parent != s.root {
		stamp := info.ModTime()
		if parentInfo, err := os.Stat(parent); err == nil && s.inRange(parentInfo.ModTime()) && parentInfo.ModTime().After(stamp) {
			stamp = parentInfo.ModTime()
		}
		s.seedEntry(Entry{Path: parent, IsDir: true, MatchedTime: stamp, ScanStatus: "partial", SizePending: true})
	}
}

func (s *scanner) seedEntry(entry Entry) {
	if previous, exists := s.candidates[entry.Path]; exists {
		if entry.IsDir == previous.IsDir && !entry.MatchedTime.After(previous.MatchedTime) {
			return
		}
		s.count(previous, -1)
	}
	s.count(entry, 1)
	s.candidates[entry.Path] = entry
	s.pending = append(s.pending, entry)
	if len(s.pending) >= 128 {
		s.flush()
	}
}

func (s *scanner) reconcileCandidates(complete bool) {
	for path, entry := range s.candidates {
		if s.stopped() {
			break
		}
		if complete {
			s.removeCandidate(path)
			continue
		}
		// An unrelated unreadable subtree must not keep an already disproven
		// candidate alive. Permission/read failures remain unknown, not absent.
		_, info, err := s.candidatePath(path)
		if errors.Is(err, os.ErrNotExist) || errors.Is(err, errExcludedCandidate) ||
			(info != nil && (info.IsDir() != entry.IsDir || (!info.IsDir() && !s.fileMatches(info)))) {
			s.removeCandidate(path)
		}
	}
}

func spotlightQuery(q Query) string {
	// Expand by a second to accommodate index timestamp precision. Actual
	// filesystem timestamps are always rechecked against the exact bounds.
	query := fmt.Sprintf(`kMDItemFSContentChangeDate >= $time.iso(%s) && kMDItemFSContentChangeDate <= $time.iso(%s)`,
		q.Since.Add(-time.Second).UTC().Format(time.RFC3339), q.Until.Add(time.Second).UTC().Format(time.RFC3339))
	if q.MinFileBytes > 0 {
		if q.Folders {
			query += fmt.Sprintf(` && (kMDItemFSSize >= %d || kMDItemContentTypeTree == "public.directory")`, q.MinFileBytes)
		} else {
			query += fmt.Sprintf(` && kMDItemFSSize >= %d`, q.MinFileBytes)
		}
	}
	return query
}

func nulPath(data []byte, atEOF bool) (int, []byte, error) {
	if index := bytes.IndexByte(data, 0); index >= 0 {
		return index + 1, data[:index], nil
	}
	if atEOF && len(data) > 0 {
		return 0, nil, io.ErrUnexpectedEOF
	}
	return 0, nil, nil
}

func commandCandidates(ctx context.Context, program string, q Query, yield func(string) bool) error {
	ctx, cancel := context.WithCancel(ctx)
	defer cancel()
	cmd := exec.CommandContext(ctx, program, "-0", "-onlyin", q.Root, spotlightQuery(q))
	cmd.Stderr = io.Discard
	cmd.WaitDelay = 100 * time.Millisecond
	stdout, err := cmd.StdoutPipe()
	if err != nil {
		return err
	}
	if err := cmd.Start(); err != nil {
		_ = stdout.Close()
		return err
	}
	reader := bufio.NewScanner(stdout)
	reader.Split(nulPath)
	reader.Buffer(make([]byte, 4096), 1024*1024)
	for reader.Scan() {
		if !yield(reader.Text()) {
			cancel()
			break
		}
	}
	if reader.Err() != nil {
		cancel()
	}
	_ = stdout.Close()
	waitErr := cmd.Wait()
	if reader.Err() != nil {
		return reader.Err()
	}
	return waitErr
}
