package analyze

import (
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
)

func TestAnalyzePathDir(t *testing.T) {
	tempDir := t.TempDir()

	// Create test structure:
	// tempDir/
	//   a.txt (1000 bytes)
	//   sub/
	//     b.txt (2000 bytes)
	if err := os.WriteFile(filepath.Join(tempDir, "a.txt"), make([]byte, 1000), 0644); err != nil {
		t.Fatalf("failed to write a.txt: %v", err)
	}
	subDir := filepath.Join(tempDir, "sub")
	if err := os.Mkdir(subDir, 0755); err != nil {
		t.Fatalf("failed to mkdir sub: %v", err)
	}
	if err := os.WriteFile(filepath.Join(subDir, "b.txt"), make([]byte, 2000), 0644); err != nil {
		t.Fatalf("failed to write b.txt: %v", err)
	}

	tree, err := AnalyzePath(tempDir)
	if err != nil {
		t.Fatalf("AnalyzePath failed: %v", err)
	}

	if tree.Type != "analyze" {
		t.Errorf("expected type 'analyze', got %s", tree.Type)
	}
	if tree.Root != tempDir {
		t.Errorf("expected root %s, got %s", tempDir, tree.Root)
	}
	if tree.TotalBytes < 3000 {
		t.Errorf("expected TotalBytes >= 3000, got %d", tree.TotalBytes)
	}
	if len(tree.Nodes) < 2 {
		t.Errorf("expected at least 2 top-level nodes, got %d", len(tree.Nodes))
	}
	if len(tree.Insights) == 0 {
		t.Errorf("expected insights to be non-empty")
	}

	// Verify JSON serialization
	data, err := json.Marshal(tree)
	if err != nil {
		t.Fatalf("failed to marshal tree: %v", err)
	}
	var parsed map[string]interface{}
	if err := json.Unmarshal(data, &parsed); err != nil {
		t.Fatalf("failed to unmarshal JSON: %v", err)
	}
	if parsed["type"] != "analyze" {
		t.Errorf("expected type analyze in JSON, got %v", parsed["type"])
	}
}

func TestAnalyzePathSingleFile(t *testing.T) {
	tempDir := t.TempDir()
	filePath := filepath.Join(tempDir, "single.bin")
	if err := os.WriteFile(filePath, make([]byte, 512), 0644); err != nil {
		t.Fatalf("failed to write file: %v", err)
	}

	tree, err := AnalyzePath(filePath)
	if err != nil {
		t.Fatalf("AnalyzePath single file failed: %v", err)
	}

	if tree.TotalBytes != 512 {
		t.Errorf("expected TotalBytes 512, got %d", tree.TotalBytes)
	}
	if len(tree.Nodes) != 1 {
		t.Fatalf("expected 1 node, got %d", len(tree.Nodes))
	}
	if !tree.Nodes[0].IsFile {
		t.Errorf("expected is_file == true")
	}
	if tree.Nodes[0].Path != filePath {
		t.Errorf("expected node path '%s', got %s", filePath, tree.Nodes[0].Path)
	}
}

func TestAnalyzePathNonexistent(t *testing.T) {
	_, err := AnalyzePath("/nonexistent/path/1234567890")
	if err == nil {
		t.Errorf("expected error for nonexistent path, got nil")
	}
}

func TestAnalyzePathSymlinkDir(t *testing.T) {
	tempDir := t.TempDir()
	realDir := filepath.Join(tempDir, "real_dir")
	if err := os.Mkdir(realDir, 0755); err != nil {
		t.Fatalf("failed to create real_dir: %v", err)
	}
	if err := os.WriteFile(filepath.Join(realDir, "file.txt"), make([]byte, 1024), 0644); err != nil {
		t.Fatalf("failed to write file: %v", err)
	}

	symlinkDir := filepath.Join(tempDir, "symlink_dir")
	if err := os.Symlink(realDir, symlinkDir); err != nil {
		t.Fatalf("failed to create symlink: %v", err)
	}

	tree, err := AnalyzePath(symlinkDir)
	if err != nil {
		t.Fatalf("AnalyzePath failed on symlink dir: %v", err)
	}
	if tree.TotalBytes < 1024 {
		t.Errorf("expected TotalBytes >= 1024, got %d", tree.TotalBytes)
	}
	if len(tree.Nodes) != 1 {
		t.Fatalf("expected 1 node, got %d", len(tree.Nodes))
	}
	expectedPath := filepath.Join(symlinkDir, "file.txt")
	if tree.Nodes[0].Path != expectedPath {
		t.Errorf("expected node path %s, got %s", expectedPath, tree.Nodes[0].Path)
	}
}

