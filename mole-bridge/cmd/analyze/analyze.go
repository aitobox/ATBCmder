package analyze

import (
	"fmt"
	"os"
	"path/filepath"
	"sort"
)

// AnalyzeNode represents a file or directory node in the analysis hierarchy.
type AnalyzeNode struct {
	Path     string        `json:"path"`
	Bytes    int64         `json:"bytes"`
	IsFile   bool          `json:"is_file"`
	Children []AnalyzeNode `json:"children"`
}

// AnalyzeTree represents the complete disk analysis result.
type AnalyzeTree struct {
	Type       string        `json:"type"`
	Root       string        `json:"root"`
	TotalBytes int64         `json:"total_bytes"`
	Nodes      []AnalyzeNode `json:"nodes"`
	Insights   []string      `json:"insights"`
}

type scanStats struct {
	totalItems int
	count1GB   int
	count100MB int
}

// AnalyzePath traverses the specified path and computes directory and file sizes.
func AnalyzePath(targetPath string) (*AnalyzeTree, error) {
	absPath := targetPath
	if !filepath.IsAbs(targetPath) {
		var err error
		absPath, err = filepath.Abs(targetPath)
		if err != nil {
			return nil, err
		}
	} else {
		absPath = filepath.Clean(targetPath)
	}

	fi, err := os.Lstat(absPath)
	if err != nil {
		return nil, err
	}

	stats := &scanStats{}

	if !fi.IsDir() {
		size := fi.Size()
		node := AnalyzeNode{
			Path:     filepath.Base(absPath),
			Bytes:    size,
			IsFile:   true,
			Children: []AnalyzeNode{},
		}
		return &AnalyzeTree{
			Type:       "analyze",
			Root:       absPath,
			TotalBytes: size,
			Nodes:      []AnalyzeNode{node},
			Insights:   []string{fmt.Sprintf("Single file: %s (%s)", filepath.Base(absPath), formatBytes(size))},
		}, nil
	}

	const maxDepth = 4
	totalBytes, nodes := scanDir(absPath, 0, maxDepth, stats)

	var insights []string
	if len(nodes) > 0 && totalBytes > 0 {
		top := nodes[0]
		pct := float64(top.Bytes) / float64(totalBytes) * 100.0
		insights = append(insights, fmt.Sprintf("%s accounts for %.1f%% of scanned space", top.Path, pct))
	}
	if stats.count1GB > 0 {
		insights = append(insights, fmt.Sprintf("Found %d file(s) larger than 1GB", stats.count1GB))
	} else if stats.count100MB > 0 {
		insights = append(insights, fmt.Sprintf("Found %d file(s) larger than 100MB", stats.count100MB))
	}
	insights = append(insights, fmt.Sprintf("Total scanned: %d items (%s)", stats.totalItems, formatBytes(totalBytes)))

	if nodes == nil {
		nodes = []AnalyzeNode{}
	}

	return &AnalyzeTree{
		Type:       "analyze",
		Root:       absPath,
		TotalBytes: totalBytes,
		Nodes:      nodes,
		Insights:   insights,
	}, nil
}

func scanDir(dirPath string, depth int, maxDepth int, stats *scanStats) (int64, []AnalyzeNode) {
	entries, err := os.ReadDir(dirPath)
	if err != nil {
		return 0, []AnalyzeNode{}
	}

	nodes := make([]AnalyzeNode, 0, len(entries))
	var totalSize int64

	for _, entry := range entries {
		stats.totalItems++
		entryPath := filepath.Join(dirPath, entry.Name())
		info, err := entry.Info()
		if err != nil {
			continue
		}

		if entry.IsDir() {
			var childNodes []AnalyzeNode
			var dirSize int64
			if depth+1 < maxDepth {
				dirSize, childNodes = scanDir(entryPath, depth+1, maxDepth, stats)
			} else {
				dirSize = getDirSizeOnly(entryPath, stats)
				childNodes = []AnalyzeNode{}
			}

			totalSize += dirSize
			nodes = append(nodes, AnalyzeNode{
				Path:     entry.Name(),
				Bytes:    dirSize,
				IsFile:   false,
				Children: childNodes,
			})
		} else {
			size := info.Size()
			totalSize += size
			if size >= 1024*1024*1024 {
				stats.count1GB++
			} else if size >= 100*1024*1024 {
				stats.count100MB++
			}

			nodes = append(nodes, AnalyzeNode{
				Path:     entry.Name(),
				Bytes:    size,
				IsFile:   true,
				Children: []AnalyzeNode{},
			})
		}
	}

	sort.Slice(nodes, func(i, j int) bool {
		return nodes[i].Bytes > nodes[j].Bytes
	})

	if len(nodes) > 100 {
		nodes = nodes[:100]
	}

	return totalSize, nodes
}

func getDirSizeOnly(dirPath string, stats *scanStats) int64 {
	var size int64
	entries, err := os.ReadDir(dirPath)
	if err != nil {
		return 0
	}
	for _, entry := range entries {
		stats.totalItems++
		info, err := entry.Info()
		if err != nil {
			continue
		}
		if entry.IsDir() {
			size += getDirSizeOnly(filepath.Join(dirPath, entry.Name()), stats)
		} else {
			s := info.Size()
			size += s
			if s >= 1024*1024*1024 {
				stats.count1GB++
			} else if s >= 100*1024*1024 {
				stats.count100MB++
			}
		}
	}
	return size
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
