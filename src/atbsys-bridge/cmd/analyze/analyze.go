// Package analyze builds bounded, browsable disk usage summaries with coverage.
package analyze

import (
	"context"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"sort"

	"github.com/aitobox/atbcmder/mole-bridge/internal/diskusage"
)

const (
	scanComplete      = "complete"
	scanPartial       = "partial"
	scanUnavailable   = "unavailable"
	maxJSONDepth      = 4
	readBatchSize     = 128
	maxReportedErrors = 100
)

// AnalyzeNode is a file or directory. Bytes is allocated-capped disk usage,
// attributed once per hardlink/shared-clone group within the current scan.
// TotalItems includes this node; directory Children may be depth-limited.
type AnalyzeNode struct {
	Path              string        `json:"path"`
	Bytes             int64         `json:"bytes"`
	LogicalBytes      int64         `json:"logical_bytes"`
	IsFile            bool          `json:"is_file"`
	Children          []AnalyzeNode `json:"children"`
	TotalItems        int64         `json:"total_items"`
	ScanStatus        string        `json:"scan_status"`
	ScanError         string        `json:"scan_error,omitempty"`
	UnscannedChildren bool          `json:"unscanned_children"`
}

// ScanError retains a machine-readable reason and its affected path.
type ScanError struct {
	Path    string `json:"path"`
	Code    string `json:"code"`
	Message string `json:"message"`
}

// Insight provides data for consumer-side translation, alongside legacy text.
type Insight struct {
	Code   string         `json:"code"`
	Params map[string]any `json:"params"`
}

// AnalyzeTree describes a scan. TotalItems excludes a directory root itself;
// TotalLogicalBytes counts each discovered file path, including hardlinks.
// Disk usage is an estimate, not a deletion/reclaimable-space guarantee.
type AnalyzeTree struct {
	Type               string        `json:"type"`
	Root               string        `json:"root"`
	TotalBytes         int64         `json:"total_bytes"`
	TotalLogicalBytes  int64         `json:"total_logical_bytes"`
	TotalItems         int64         `json:"total_items"`
	Nodes              []AnalyzeNode `json:"nodes"`
	Insights           []string      `json:"insights"`
	StructuredInsights []Insight     `json:"structured_insights"`
	ScanStatus         string        `json:"scan_status"`
	ScanError          string        `json:"scan_error,omitempty"`
	Errors             []ScanError   `json:"errors"`
	ErrorCount         int64         `json:"error_count"`
	Cancelled          bool          `json:"cancelled"`
	MeasurementBasis   string        `json:"measurement_basis"`
}

type scanner struct {
	ctx        context.Context
	counter    *diskusage.Counter
	errors     []ScanError
	errorCount int64
	count1GB   int64
	count100MB int64
}

type directoryResult struct {
	bytes        int64
	logicalBytes int64
	items        int64
	nodes        []AnalyzeNode
	state        string
	firstError   error
}

// AnalyzePath traverses targetPath without following descendant symlinks. A root
// symlink is followed, preserving the public API's original root semantics.
func AnalyzePath(targetPath string) (*AnalyzeTree, error) {
	return AnalyzePathContext(context.Background(), targetPath)
}

// AnalyzePathContext stops between directory batches and files when cancelled.
// It returns the partial/unavailable tree even on a root failure or cancellation;
// callers should serialize that tree before reporting the accompanying error.
// Subtree failures do not stop readable siblings and are recorded in the tree.
func AnalyzePathContext(ctx context.Context, targetPath string) (*AnalyzeTree, error) {
	absPath, err := filepath.Abs(targetPath)
	tree := &AnalyzeTree{
		Type: "analyze", Root: absPath,
		Nodes: []AnalyzeNode{}, Insights: []string{}, StructuredInsights: []Insight{},
		Errors: []ScanError{}, ScanStatus: scanUnavailable,
		MeasurementBasis: "allocated_capped_deduplicated",
	}
	scan := &scanner{ctx: ctx, counter: diskusage.NewCounter(), errors: []ScanError{}}
	if err != nil {
		tree.Root = targetPath
		scan.recordError(targetPath, err)
		scan.finish(tree)
		return tree, err
	}
	if err = ctx.Err(); err != nil {
		scan.recordError(absPath, err)
		scan.finish(tree)
		return tree, err
	}
	info, err := os.Stat(absPath)
	if err != nil {
		scan.recordError(absPath, err)
		scan.finish(tree)
		return tree, err
	}
	if !info.IsDir() {
		node := scan.fileNode(absPath, info)
		tree.Nodes = append(tree.Nodes, node)
		tree.TotalBytes, tree.TotalLogicalBytes, tree.TotalItems = node.Bytes, node.LogicalBytes, 1
		tree.ScanStatus = scanComplete
		tree.Insights = append(tree.Insights, fmt.Sprintf("Single file: %s (%s)", filepath.Base(absPath), formatBytes(node.Bytes)))
		tree.StructuredInsights = append(tree.StructuredInsights, Insight{
			Code: "single_file", Params: map[string]any{"name": filepath.Base(absPath), "bytes": node.Bytes},
		})
		scan.finish(tree)
		return tree, nil
	}
	result := scan.directory(absPath, 0)
	tree.TotalBytes, tree.TotalLogicalBytes, tree.TotalItems = result.bytes, result.logicalBytes, result.items
	tree.Nodes, tree.ScanStatus = result.nodes, result.state
	if len(tree.Nodes) > 0 && tree.TotalBytes > 0 {
		top := tree.Nodes[0]
		percentage := float64(top.Bytes) / float64(tree.TotalBytes) * 100
		tree.Insights = append(tree.Insights, fmt.Sprintf("%s accounts for %.1f%% of scanned space", filepath.Base(top.Path), percentage))
		tree.StructuredInsights = append(tree.StructuredInsights, Insight{Code: "largest_item", Params: map[string]any{
			"name": filepath.Base(top.Path), "bytes": top.Bytes, "percentage": percentage,
		}})
	}
	if scan.count1GB > 0 {
		tree.Insights = append(tree.Insights, fmt.Sprintf("Found %d file(s) larger than 1GB", scan.count1GB))
		tree.StructuredInsights = append(tree.StructuredInsights, Insight{Code: "large_files", Params: map[string]any{
			"count": scan.count1GB, "minimum_bytes": int64(1 << 30),
		}})
	} else if scan.count100MB > 0 {
		tree.Insights = append(tree.Insights, fmt.Sprintf("Found %d file(s) larger than 100MB", scan.count100MB))
		tree.StructuredInsights = append(tree.StructuredInsights, Insight{Code: "large_files", Params: map[string]any{
			"count": scan.count100MB, "minimum_bytes": int64(100 << 20),
		}})
	}
	tree.Insights = append(tree.Insights, fmt.Sprintf("Total scanned: %d items (%s)", tree.TotalItems, formatBytes(tree.TotalBytes)))
	tree.StructuredInsights = append(tree.StructuredInsights, Insight{Code: "total_scanned", Params: map[string]any{
		"items": tree.TotalItems, "bytes": tree.TotalBytes, "logical_bytes": tree.TotalLogicalBytes,
	}})
	scan.finish(tree)
	if ctx.Err() != nil {
		return tree, ctx.Err()
	}
	if result.state == scanUnavailable {
		return tree, result.firstError
	}
	return tree, nil
}

// directory enumerates all direct children in batches. Only the first four
// levels allocate JSON nodes; deeper traversal keeps scalar summaries, sharing
// the same counter so hardlinks across the depth boundary still count once.
func (s *scanner) directory(path string, depth int) directoryResult {
	result := directoryResult{nodes: []AnalyzeNode{}, state: scanComplete}
	fail := func(err error, unavailable bool) {
		s.recordError(path, err)
		if result.firstError == nil {
			result.firstError = err
		}
		result.state = scanPartial
		if unavailable {
			result.state = scanUnavailable
		}
	}
	if err := s.ctx.Err(); err != nil {
		fail(err, true)
		return result
	}
	directory, err := os.Open(path)
	if err != nil {
		fail(err, true)
		return result
	}
	defer directory.Close()
	enumerated := false
	for {
		if err := s.ctx.Err(); err != nil {
			fail(err, !enumerated)
			break
		}
		entries, readErr := directory.ReadDir(readBatchSize)
		if readErr == nil || errors.Is(readErr, io.EOF) || len(entries) > 0 {
			enumerated = true
		}
		for _, entry := range entries {
			if err := s.ctx.Err(); err != nil {
				fail(err, false)
				break
			}
			result.items++
			entryPath := filepath.Join(path, entry.Name())
			info, err := entry.Info()
			node := AnalyzeNode{Path: entryPath, Children: []AnalyzeNode{}, TotalItems: 1, ScanStatus: scanComplete}
			if err != nil {
				s.recordError(entryPath, err)
				node.IsFile, node.ScanStatus, node.ScanError = !entry.IsDir(), scanUnavailable, err.Error()
				result.state = scanPartial
				if result.firstError == nil {
					result.firstError = err
				}
			} else if info.IsDir() {
				child := s.directory(entryPath, depth+1)
				node.Bytes, node.LogicalBytes = child.bytes, child.logicalBytes
				node.TotalItems, node.ScanStatus = child.items+1, child.state
				node.Children = child.nodes
				node.UnscannedChildren = (depth+1 >= maxJSONDepth && child.items > 0) || child.state != scanComplete
				if child.firstError != nil {
					node.ScanError = child.firstError.Error()
				}
				result.items += child.items
				if child.state != scanComplete {
					result.state = scanPartial
					if result.firstError == nil {
						result.firstError = child.firstError
					}
				}
			} else {
				node = s.fileNode(entryPath, info)
			}
			result.bytes += node.Bytes
			result.logicalBytes += node.LogicalBytes
			if depth < maxJSONDepth {
				result.nodes = append(result.nodes, node)
			}
			if err := s.ctx.Err(); err != nil {
				fail(err, false)
				break
			}
		}
		if s.ctx.Err() != nil {
			break
		}
		if readErr != nil {
			if !errors.Is(readErr, io.EOF) {
				fail(readErr, !enumerated)
			}
			break
		}
	}
	sort.Slice(result.nodes, func(i, j int) bool {
		if result.nodes[i].Bytes == result.nodes[j].Bytes {
			return result.nodes[i].Path < result.nodes[j].Path
		}
		return result.nodes[i].Bytes > result.nodes[j].Bytes
	})
	return result
}

func (s *scanner) fileNode(path string, info os.FileInfo) AnalyzeNode {
	size := s.counter.Measure(path, info)
	logical := max(info.Size(), 0)
	if info.Mode().IsRegular() {
		if logical >= 1<<30 {
			s.count1GB++
		} else if logical >= 100<<20 {
			s.count100MB++
		}
	}
	return AnalyzeNode{
		Path: path, Bytes: size, LogicalBytes: logical, IsFile: true,
		Children: []AnalyzeNode{}, TotalItems: 1, ScanStatus: scanComplete,
	}
}

func (s *scanner) recordError(path string, err error) {
	// Cancellation may unwind many parent frames; retain one precise event.
	if errors.Is(err, context.Canceled) || errors.Is(err, context.DeadlineExceeded) {
		for _, existing := range s.errors {
			if existing.Code == "cancelled" {
				return
			}
		}
	}
	s.errorCount++
	if len(s.errors) >= maxReportedErrors {
		return
	}
	code := "io_error"
	switch {
	case errors.Is(err, context.Canceled), errors.Is(err, context.DeadlineExceeded):
		code = "cancelled"
	case errors.Is(err, os.ErrPermission):
		code = "permission_denied"
	case errors.Is(err, os.ErrNotExist):
		code = "not_found"
	}
	s.errors = append(s.errors, ScanError{Path: path, Code: code, Message: err.Error()})
}

func (s *scanner) finish(tree *AnalyzeTree) {
	if err := s.ctx.Err(); err != nil && tree.ScanStatus == scanComplete {
		tree.ScanStatus = scanPartial
		s.recordError(tree.Root, err)
	}
	tree.Errors, tree.ErrorCount = s.errors, s.errorCount
	tree.Cancelled = s.ctx.Err() != nil
	if len(s.errors) > 0 {
		tree.ScanError = s.errors[0].Message
	}
	if tree.ScanStatus != scanComplete {
		tree.StructuredInsights = append(tree.StructuredInsights, Insight{Code: "scan_incomplete", Params: map[string]any{
			"status": tree.ScanStatus, "error_count": tree.ErrorCount,
		}})
	}
}

func formatBytes(b int64) string {
	const (
		kb = 1024
		mb = 1024 * kb
		gb = 1024 * mb
	)
	switch {
	case b >= gb:
		return fmt.Sprintf("%.1f GB", float64(b)/float64(gb))
	case b >= mb:
		return fmt.Sprintf("%.1f MB", float64(b)/float64(mb))
	case b >= kb:
		return fmt.Sprintf("%.1f KB", float64(b)/float64(kb))
	default:
		return fmt.Sprintf("%d B", b)
	}
}
