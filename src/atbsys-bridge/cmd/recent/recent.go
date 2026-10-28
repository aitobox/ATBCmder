// Package recent finds changed files and their immediate parents, with full
// subtree disk usage. Modification matches never propagate through directories.
package recent

import (
	"context"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"time"

	"github.com/aitobox/atbcmder/mole-bridge/internal/diskusage"
)

// Query uses inclusive absolute time bounds; output flags do not affect traversal.
type Query struct {
	Root           string
	Since, Until   time.Time
	Files, Folders bool
	MinFileBytes   int64 // Logical file size; folder totals always include every file.
}

// Entry describes one independently measured path, never scan-global attribution.
type Entry struct {
	Path        string    `json:"path"`
	IsDir       bool      `json:"is_dir"`
	DiskBytes   int64     `json:"disk_bytes"`
	MatchedTime time.Time `json:"matched_time"`
	ScanStatus  string    `json:"scan_status"`
	SizePending bool      `json:"size_pending,omitempty"`
}

// Summary counts paths, not the sum of potentially overlapping result sizes.
type Summary struct {
	Scanned    int64  `json:"scanned"`
	Files      int64  `json:"files"`
	Folders    int64  `json:"folders"`
	Skipped    int64  `json:"skipped"`
	ErrorCount int64  `json:"error_count"`
	Cancelled  bool   `json:"cancelled"`
	ScanStatus string `json:"scan_status"`
	ErrorCode  string `json:"error_code,omitempty"`
}

// Event is one bounded NDJSON record. The CLI emits the terminal summary.
type Event struct {
	Type    string   `json:"type"`
	Items   []Entry  `json:"items,omitempty"`
	Path    string   `json:"path,omitempty"`
	Scanned int64    `json:"scanned,omitempty"`
	Summary *Summary `json:"summary,omitempty"`
	Phase   string   `json:"phase,omitempty"`
	Paths   []string `json:"paths,omitempty"`
}

type scanner struct {
	ctx          context.Context
	query        Query
	emit         func(Event) error
	pending      []Entry
	lastProgress time.Time
	summary      Summary
	emitErr      error
	candidates   map[string]Entry // Query-local, discarded after the full walk.
	root         string
	realRoot     string
}

type subtree struct {
	contributions map[string]int64
	bytes         int64
	partial       bool
	matched       time.Time
}

// Scan streams matches from all depths. Child results contribute only bytes and
// coverage to their parent; their match timestamps are deliberately not merged.
func Scan(ctx context.Context, q Query, emit func(Event) error) (Summary, error) {
	return scan(ctx, q, emit, platformCandidates())
}

func scan(ctx context.Context, q Query, emit func(Event) error, source candidateSource) (Summary, error) {
	s := &scanner{ctx: ctx, query: q, emit: emit, summary: Summary{ScanStatus: "complete"}, candidates: make(map[string]Entry)}
	if q.Since.IsZero() || q.Until.IsZero() || q.Since.After(q.Until) || (!q.Files && !q.Folders) || q.Root == "" || q.MinFileBytes < 0 {
		s.summary.ScanStatus, s.summary.ErrorCode = "unavailable", "invalid_query"
		return s.summary, fmt.Errorf("invalid recent query")
	}
	if err := ctx.Err(); err != nil {
		s.summary.Cancelled, s.summary.ScanStatus = true, "partial"
		return s.summary, err
	}
	root, err := filepath.Abs(q.Root)
	var info os.FileInfo
	if err == nil {
		info, err = os.Stat(root)
		if err == nil && !info.IsDir() {
			err = fmt.Errorf("root is not a directory")
		}
	}
	if err != nil {
		s.recordError(err)
		s.summary.ScanStatus = "unavailable"
		return s.summary, err
	}
	s.root = root
	s.realRoot, err = filepath.EvalSymlinks(root)
	if err != nil {
		s.recordError(err)
		s.summary.ScanStatus = "unavailable"
		return s.summary, err
	}
	if source != nil {
		s.seedCandidates(source)
	}
	s.send(Event{Type: "recent_progress", Phase: "scan", Path: root})
	result := s.directory(root, info, true)
	// Any remaining candidates were never visited. A complete walk disproves
	// them; an interrupted/unreadable walk cannot, so keep their known state.
	s.reconcileCandidates(!result.partial)
	s.flush()
	s.summary.Cancelled = ctx.Err() != nil
	if result.partial || s.summary.Cancelled {
		s.summary.ScanStatus = "partial"
	}
	if s.summary.ErrorCount > 0 && s.summary.Scanned == 0 {
		s.summary.ScanStatus = "unavailable"
	}
	if s.emitErr != nil {
		return s.summary, s.emitErr
	}
	if ctx.Err() != nil {
		return s.summary, ctx.Err()
	}
	if s.summary.ScanStatus == "unavailable" {
		return s.summary, fmt.Errorf("cannot read root directory")
	}
	return s.summary, nil
}

func (s *scanner) inRange(t time.Time) bool {
	return !t.Before(s.query.Since) && !t.After(s.query.Until)
}

func (s *scanner) fileMatches(info os.FileInfo) bool {
	return info.Size() >= s.query.MinFileBytes && s.inRange(info.ModTime())
}

func (s *scanner) stopped() bool { return s.ctx.Err() != nil || s.emitErr != nil }

func (s *scanner) send(e Event) {
	if s.emitErr == nil {
		s.emitErr = s.emit(e)
	}
}

func (s *scanner) flush() {
	if len(s.pending) > 0 {
		s.send(Event{Type: "recent_items", Items: s.pending})
		s.pending = nil
	}
}

func (s *scanner) tick(path string) {
	if time.Since(s.lastProgress) >= 100*time.Millisecond {
		s.flush()
		s.send(Event{Type: "recent_progress", Phase: "scan", Path: path, Scanned: s.summary.Scanned})
		s.lastProgress = time.Now()
	}
}

func (s *scanner) add(entry Entry) {
	s.pending = append(s.pending, entry)
	if previous, exists := s.candidates[entry.Path]; exists {
		delete(s.candidates, entry.Path)
		s.count(previous, -1)
	}
	s.count(entry, 1)
	if len(s.pending) >= 128 {
		s.flush()
	}
}

func (s *scanner) count(entry Entry, delta int64) {
	if entry.IsDir {
		s.summary.Folders += delta
	} else {
		s.summary.Files += delta
	}
}

func (s *scanner) removeCandidate(path string) {
	if entry, exists := s.candidates[path]; exists {
		delete(s.candidates, path)
		s.count(entry, -1)
		s.flush() // Keep upserts and removals in their original order.
		s.send(Event{Type: "recent_removed", Paths: []string{path}})
	}
}

func (s *scanner) recordError(err error) {
	s.summary.ErrorCount++
	s.summary.Skipped++
	s.summary.ScanStatus = "partial"
	if s.summary.ErrorCode == "" {
		switch {
		case errors.Is(err, os.ErrPermission):
			s.summary.ErrorCode = "permission_denied"
		case errors.Is(err, os.ErrNotExist):
			s.summary.ErrorCode = "not_found"
		default:
			s.summary.ErrorCode = "read_error"
		}
	}
}

// merge transfers ownership of the smaller contribution map into the larger one.
// This keeps full per-folder deduplication without retaining a set per result.
func merge(a, b subtree) subtree {
	if len(a.contributions) < len(b.contributions) {
		a.contributions, b.contributions = b.contributions, a.contributions
		a.bytes, b.bytes = b.bytes, a.bytes
	}
	for key, size := range b.contributions {
		if previous, ok := a.contributions[key]; !ok || size > previous {
			a.contributions[key] = size
			a.bytes += size - previous
		}
	}
	a.partial = a.partial || b.partial
	return a
}

func (s *scanner) directory(path string, info os.FileInfo, root bool) subtree {
	result := subtree{}
	directIncomplete := false
	enumerated := false
	if s.query.Folders {
		result.contributions = make(map[string]int64)
	}
	if info != nil && s.inRange(info.ModTime()) {
		result.matched = info.ModTime()
	}
	s.tick(path)
	dir, err := os.Open(path)
	if err != nil {
		s.recordError(err)
		result.partial = true
		directIncomplete = true
	} else {
		defer dir.Close()
		for !s.stopped() {
			entries, readErr := dir.ReadDir(128)
			enumerated = enumerated || len(entries) > 0 || errors.Is(readErr, io.EOF)
			for _, entry := range entries {
				if s.stopped() {
					break
				}
				s.summary.Scanned++
				childPath := filepath.Join(path, entry.Name())
				s.tick(childPath)
				childInfo, statErr := entry.Info()
				if statErr != nil {
					s.recordError(statErr)
					result.partial = true
					directIncomplete = true
					continue
				}
				if childInfo.Mode()&os.ModeSymlink != 0 {
					s.removeCandidate(childPath)
					s.summary.Skipped++
					continue
				}
				if childInfo.IsDir() {
					child := s.directory(childPath, childInfo, false)
					result = merge(result, child)
					continue // Never inherit a child directory's modification match.
				}
				if !childInfo.Mode().IsRegular() {
					s.removeCandidate(childPath)
					s.summary.Skipped++
					continue
				}
				if s.query.Folders {
					key, contribution := diskusage.Contribution(childPath, childInfo)
					if previous, ok := result.contributions[key]; !ok || contribution > previous {
						result.contributions[key] = contribution
						result.bytes += contribution - previous
					}
				}
				if childInfo.Size() < s.query.MinFileBytes {
					s.summary.Skipped++
					s.removeCandidate(childPath)
					continue
				}
				modified := childInfo.ModTime()
				if s.fileMatches(childInfo) {
					if modified.After(result.matched) {
						result.matched = modified
					}
					if s.query.Files {
						size := diskusage.AllocatedBytes(childInfo)
						s.add(Entry{Path: childPath, DiskBytes: size, MatchedTime: modified, ScanStatus: "complete"})
					}
				} else {
					s.removeCandidate(childPath)
				}
			}
			if readErr != nil {
				if !errors.Is(readErr, io.EOF) {
					s.recordError(readErr)
					result.partial = true
					directIncomplete = true
				}
				break
			}
		}
	}
	result.partial = result.partial || s.stopped()
	if !root && s.query.Folders && !result.matched.IsZero() {
		state := "complete"
		if result.partial {
			state = "partial"
		}
		s.add(Entry{Path: path, IsDir: true, DiskBytes: result.bytes, MatchedTime: result.matched, ScanStatus: state, SizePending: !enumerated})
	} else if !directIncomplete && !s.stopped() {
		s.removeCandidate(path)
	}
	return result
}
