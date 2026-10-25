// Package safety provides fail-closed filesystem guards shared by destructive commands.
package safety

import (
	"bufio"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"unicode/utf8"
)

// Policy binds a canonical home directory and the user's persistent exclusions.
type Policy struct {
	Home      string
	protected []string
}

// PlanHome selects writable plan storage without changing the deletion policy.
// Sandboxed callers pass their container HOME; ordinary CLI callers keep HOME.
func PlanHome(dataHome string) (string, error) {
	home, overridden := os.LookupEnv("ATBSYS_PLAN_HOME")
	if !overridden {
		return dataHome, nil
	}
	if !filepath.IsAbs(home) || filepath.Clean(home) == string(filepath.Separator) {
		return "", fmt.Errorf("plan home must be an absolute user directory")
	}
	canonical, err := filepath.EvalSymlinks(home)
	if err != nil {
		return "", fmt.Errorf("resolve plan home: %w", err)
	}
	if filepath.Clean(canonical) == string(filepath.Separator) {
		return "", fmt.Errorf("plan home resolves to a filesystem root")
	}
	info, err := os.Stat(canonical)
	if err != nil || !info.IsDir() {
		return "", fmt.Errorf("plan home is not a directory")
	}
	if err := ValidateNoLinks(canonical); err != nil {
		return "", err
	}
	return filepath.Clean(canonical), nil
}

// NewPolicy accepts a physical or system-aliased absolute HOME, never a shared root.
func NewPolicy(home string) (*Policy, error) {
	if !filepath.IsAbs(home) || filepath.Clean(home) == string(filepath.Separator) {
		return nil, fmt.Errorf("home must be an absolute user directory")
	}
	canonical, err := filepath.EvalSymlinks(home)
	if err != nil {
		return nil, fmt.Errorf("resolve home: %w", err)
	}
	if filepath.Clean(canonical) == string(filepath.Separator) {
		return nil, fmt.Errorf("home resolves to a filesystem root")
	}
	info, err := os.Stat(canonical)
	if err != nil || !info.IsDir() {
		return nil, fmt.Errorf("home is not a directory")
	}
	p := &Policy{Home: filepath.Clean(canonical)}
	if err := p.loadWhitelist(); err != nil {
		return nil, err
	}
	return p, nil
}

// Contains reports a path-boundary-aware descendant relationship.
func Contains(parent, child string) bool {
	parent = filepath.Clean(parent)
	child = filepath.Clean(child)
	prefix := strings.TrimRight(parent, string(filepath.Separator)) + string(filepath.Separator)
	return child == parent || strings.HasPrefix(child, prefix)
}

// Intersects includes both protected descendants and parents containing exclusions.
func Intersects(a, b string) bool { return Contains(a, b) || Contains(b, a) }

func (p *Policy) loadWhitelist() error {
	// A missing leaf is safe only after all existing ancestors were inspected.
	for _, relative := range []string{".config", ".config/atbsys"} {
		ancestor := filepath.Join(p.Home, relative)
		info, err := os.Lstat(ancestor)
		if os.IsNotExist(err) {
			return nil
		}
		if err != nil {
			return fmt.Errorf("whitelist ancestor unavailable: %w", err)
		}
		if !info.IsDir() || info.Mode()&os.ModeSymlink != 0 || info.Mode().Perm()&0500 != 0500 {
			return fmt.Errorf("whitelist ancestor is redirected or unreadable")
		}
	}
	name := filepath.Join(p.Home, ".config", "atbsys", "whitelist")
	info, err := os.Lstat(name)
	if os.IsNotExist(err) {
		return nil
	}
	if err != nil {
		return fmt.Errorf("whitelist unavailable: %w", err)
	}
	if !info.Mode().IsRegular() || info.Mode().Perm()&0444 == 0 {
		return fmt.Errorf("whitelist is not a readable regular file")
	}
	if err := ValidateNoLinks(name); err != nil {
		return fmt.Errorf("unsafe whitelist: %w", err)
	}
	f, err := os.Open(name)
	if err != nil {
		return fmt.Errorf("whitelist unavailable: %w", err)
	}
	defer f.Close()
	sc := bufio.NewScanner(f)
	for sc.Scan() {
		line := strings.TrimSpace(sc.Text())
		if line == "" || strings.HasPrefix(line, "#") {
			continue
		}
		if !utf8.ValidString(line) || strings.ContainsRune(line, 0) {
			return fmt.Errorf("invalid whitelist entry")
		}
		if line == "~" {
			line = p.Home
		} else if strings.HasPrefix(line, "~/") {
			line = filepath.Join(p.Home, line[2:])
		}
		if !filepath.IsAbs(line) {
			return fmt.Errorf("whitelist entry must be absolute")
		}
		// Globs cannot safely authorize a parent deletion; fail closed instead.
		if strings.ContainsAny(line, "*?[") {
			return fmt.Errorf("unsupported wildcard in whitelist")
		}
		line = filepath.Clean(line)
		p.protected = append(p.protected, line)
		// Existing aliases must protect the same real object as physical paths.
		if real, err := resolveExistingPrefix(line); err == nil {
			p.protected = append(p.protected, real)
		} else {
			return fmt.Errorf("whitelist path cannot be resolved: %w", err)
		}
	}
	if err := sc.Err(); err != nil {
		return fmt.Errorf("read whitelist: %w", err)
	}
	return nil
}

func resolveExistingPrefix(path string) (string, error) {
	current := path
	var tail []string
	for {
		real, err := filepath.EvalSymlinks(current)
		if err == nil {
			for i := len(tail) - 1; i >= 0; i-- {
				real = filepath.Join(real, tail[i])
			}
			return real, nil
		}
		if !os.IsNotExist(err) {
			return "", err
		}
		parent := filepath.Dir(current)
		if parent == current {
			return "", err
		}
		tail = append(tail, filepath.Base(current))
		current = parent
	}
}

// ValidateNoLinks rejects a link at any component, including dangling links.
func ValidateNoLinks(path string) error {
	if !filepath.IsAbs(path) || strings.ContainsRune(path, 0) {
		return fmt.Errorf("path must be absolute")
	}
	path = filepath.Clean(path)
	for probe := path; ; probe = filepath.Dir(probe) {
		info, err := os.Lstat(probe)
		if err != nil {
			return fmt.Errorf("cannot inspect %s: %w", probe, err)
		}
		if info.Mode()&os.ModeSymlink != 0 {
			return fmt.Errorf("symbolic link refused: %s", probe)
		}
		if probe == filepath.Dir(probe) {
			break
		}
	}
	return nil
}

// Validate checks a home-owned target and every ancestor against exclusions.
func (p *Policy) Validate(path string) error {
	if !filepath.IsAbs(path) {
		return fmt.Errorf("path must be absolute")
	}
	path = filepath.Clean(path)
	if path == p.Home || !Contains(p.Home, path) {
		return fmt.Errorf("target is outside a permitted home descendant")
	}
	if err := ValidateNoLinks(path); err != nil {
		return err
	}
	for _, keep := range p.protected {
		if Intersects(path, keep) {
			return fmt.Errorf("target intersects a whitelist exclusion")
		}
	}
	return nil
}

// Node records the identity and content metadata of one reviewed filesystem entry.
type Node struct {
	Path     string `json:"path"`
	Identity string `json:"identity"`
	Size     int64  `json:"size"`
	Modified int64  `json:"modified"`
	Mode     uint32 `json:"mode"`
}

// Snapshot binds a recursive candidate to the identity of its ancestors and members.
type Snapshot struct {
	Path       string `json:"path"`
	Parents    []Node `json:"parents"`
	Nodes      []Node `json:"nodes"`
	Digest     string `json:"digest"`
	AllowLinks bool   `json:"allow_links,omitempty"`
}

// Identity remains stable for an inode; size/time are separately compared for members.
func Identity(info os.FileInfo) string {
	value := reflect.ValueOf(info.Sys())
	if value.Kind() == reflect.Pointer {
		value = value.Elem()
	}
	if value.IsValid() && value.Kind() == reflect.Struct {
		dev, ino := value.FieldByName("Dev"), value.FieldByName("Ino")
		if dev.IsValid() && ino.IsValid() {
			return fmt.Sprintf("%v:%v", dev.Interface(), ino.Interface())
		}
	}
	return fmt.Sprintf("%s:%d:%d", info.Name(), info.Size(), info.ModTime().UnixNano())
}
func node(path string, info os.FileInfo) Node {
	return Node{path, Identity(info), info.Size(), info.ModTime().UnixNano(), uint32(info.Mode())}
}

// SnapshotPath refuses incomplete traversals and records identities before preview.
func SnapshotPath(path string, allowNestedLinks ...bool) (*Snapshot, error) {
	return snapshotPath(context.Background(), path, 0, allowNestedLinks...)
}

// SnapshotPathBounded stops an incomplete review instead of authorizing a prefix.
func SnapshotPathBounded(ctx context.Context, path string, maxNodes int) (*Snapshot, error) {
	return snapshotPath(ctx, path, maxNodes)
}
func snapshotPath(ctx context.Context, path string, maxNodes int, allowNestedLinks ...bool) (*Snapshot, error) {
	if err := ValidateNoLinks(path); err != nil {
		return nil, err
	}
	path = filepath.Clean(path)
	s := &Snapshot{Path: path, Parents: []Node{}, Nodes: []Node{}}
	s.AllowLinks = len(allowNestedLinks) > 0 && allowNestedLinks[0]
	for parent := filepath.Dir(path); ; parent = filepath.Dir(parent) {
		info, err := os.Lstat(parent)
		if err != nil {
			return nil, err
		}
		s.Parents = append(s.Parents, node(parent, info))
		if parent == filepath.Dir(parent) {
			break
		}
	}
	err := filepath.WalkDir(path, func(name string, d fs.DirEntry, walkErr error) error {
		if err := ctx.Err(); err != nil {
			return err
		}
		if maxNodes > 0 && len(s.Nodes) >= maxNodes {
			return fmt.Errorf("snapshot traversal limit exceeded")
		}
		if walkErr != nil {
			return walkErr
		}
		info, err := d.Info()
		if err != nil {
			return err
		}
		// Nested links are kept with the enclosing candidate, avoiding aliases
		// to persistent files and making the preview's ownership unambiguous.
		if info.Mode()&os.ModeSymlink != 0 && !s.AllowLinks {
			return fmt.Errorf("symbolic link in candidate: %s", name)
		}
		if info.IsDir() && info.Mode().Perm()&0500 != 0500 {
			return fmt.Errorf("directory traversal unavailable: %s", name)
		}
		s.Nodes = append(s.Nodes, node(name, info))
		return nil
	})
	if err != nil {
		return nil, err
	}
	data, _ := json.Marshal(s.Nodes)
	digest := sha256.Sum256(data)
	s.Digest = hex.EncodeToString(digest[:])
	return s, nil
}

// validateManifest binds the stored digest to the exact nodes later consumed by
// deletion, and confines every node to one well-formed candidate subtree.
func (s *Snapshot) validateManifest() error {
	if s == nil || !filepath.IsAbs(s.Path) || filepath.Clean(s.Path) != s.Path || strings.ContainsRune(s.Path, 0) {
		return fmt.Errorf("invalid reviewed candidate path")
	}
	if len(s.Nodes) == 0 || s.Nodes[0].Path != s.Path {
		return fmt.Errorf("reviewed manifest is missing its root")
	}
	data, err := json.Marshal(s.Nodes)
	if err != nil {
		return err
	}
	digest := sha256.Sum256(data)
	if hex.EncodeToString(digest[:]) != s.Digest {
		return fmt.Errorf("reviewed node manifest changed; rescan required")
	}
	seen := make(map[string]Node, len(s.Nodes))
	for index, entry := range s.Nodes {
		if !filepath.IsAbs(entry.Path) || filepath.Clean(entry.Path) != entry.Path || strings.ContainsRune(entry.Path, 0) || !Contains(s.Path, entry.Path) || entry.Identity == "" {
			return fmt.Errorf("reviewed node escaped candidate subtree")
		}
		if _, duplicate := seen[entry.Path]; duplicate {
			return fmt.Errorf("duplicate node in reviewed manifest")
		}
		if index > 0 {
			parent, ok := seen[filepath.Dir(entry.Path)]
			if !ok || !os.FileMode(parent.Mode).IsDir() {
				return fmt.Errorf("reviewed node has no reviewed directory parent")
			}
		}
		if os.FileMode(entry.Mode)&os.ModeSymlink != 0 && !s.AllowLinks {
			return fmt.Errorf("unapproved link in reviewed manifest")
		}
		seen[entry.Path] = entry
	}
	expected := filepath.Dir(s.Path)
	for index, parent := range s.Parents {
		if parent.Path != expected || parent.Identity == "" || !os.FileMode(parent.Mode).IsDir() || os.FileMode(parent.Mode)&os.ModeSymlink != 0 {
			return fmt.Errorf("invalid reviewed ancestor manifest")
		}
		if expected == filepath.Dir(expected) {
			if index != len(s.Parents)-1 {
				return fmt.Errorf("extra reviewed ancestors")
			}
			return nil
		}
		expected = filepath.Dir(expected)
	}
	return fmt.Errorf("incomplete reviewed ancestor manifest")
}

// Validate detects replacements, changed content, new descendants, parent swaps,
// and changes to the manifest itself before any of its nodes are consumed.
func (s *Snapshot) Validate() error {
	if err := s.validateManifest(); err != nil {
		return err
	}
	current, err := SnapshotPath(s.Path, s.AllowLinks)
	if err != nil {
		return err
	}
	if current.Digest != s.Digest || len(current.Parents) != len(s.Parents) {
		return fmt.Errorf("reviewed target changed; rescan required")
	}
	for i, parent := range s.Parents {
		if current.Parents[i].Identity != parent.Identity {
			return fmt.Errorf("reviewed ancestor changed; rescan required")
		}
	}
	return nil
}

// validateRemovalParents rechecks the path's complete physical ancestry for each
// unlink. HOME anchoring alone permits relative links to Documents inside HOME.
func validateRemovalParents(path string, reviewed map[string]Node) error {
	for parent := filepath.Dir(path); ; parent = filepath.Dir(parent) {
		want, ok := reviewed[parent]
		if !ok {
			return fmt.Errorf("unreviewed removal ancestor: %s", parent)
		}
		actual, err := os.Lstat(parent)
		if err != nil {
			return err
		}
		if actual.Mode()&os.ModeSymlink != 0 || !actual.IsDir() || Identity(actual) != want.Identity {
			return fmt.Errorf("reviewed ancestor changed at deletion boundary: %s", parent)
		}
		if parent == filepath.Dir(parent) {
			return nil
		}
	}
}

// RemoveReviewed removes only reviewed entries through their verified parent
// directory handles. Each unlink rechecks ancestry, so an in-HOME redirection
// during a long deletion cannot sweep the rest of a moved Documents subtree.
func RemoveReviewed(root *os.Root, home string, snapshot *Snapshot, guard func() error) error {
	if snapshot == nil {
		return fmt.Errorf("missing reviewed manifest")
	}
	// Consume a stable copy rather than caller-owned mutable slices.
	copy := *snapshot
	copy.Nodes = append([]Node(nil), snapshot.Nodes...)
	copy.Parents = append([]Node(nil), snapshot.Parents...)
	s := &copy
	if !filepath.IsAbs(home) || s.Path == home || !Contains(home, s.Path) {
		return fmt.Errorf("target escaped anchor")
	}
	if err := s.Validate(); err != nil {
		return err
	}
	if guard != nil {
		if err := guard(); err != nil {
			return err
		}
	}
	// Probes may take time; validate the entire manifest once more afterwards.
	if err := s.Validate(); err != nil {
		return err
	}
	reviewed := make(map[string]Node, len(s.Nodes)+len(s.Parents))
	for _, entry := range s.Nodes {
		reviewed[entry.Path] = entry
	}
	for _, entry := range s.Parents {
		reviewed[entry.Path] = entry
	}
	for i := len(s.Nodes) - 1; i >= 0; i-- {
		// Recheck activity during large reviewed deletions, not just before
		// the first unlink. Identity checks below still run for every entry.
		if guard != nil && (len(s.Nodes)-1-i)%128 == 0 {
			if err := guard(); err != nil {
				return err
			}
		}
		want := s.Nodes[i]
		if !Contains(s.Path, want.Path) {
			return fmt.Errorf("target escaped reviewed candidate")
		}
		if err := validateRemovalParents(want.Path, reviewed); err != nil {
			return err
		}
		relative, err := filepath.Rel(home, filepath.Dir(want.Path))
		if err != nil || relative == ".." || strings.HasPrefix(relative, ".."+string(filepath.Separator)) {
			return fmt.Errorf("target escaped anchor")
		}
		parent, err := root.OpenRoot(relative)
		if err != nil {
			return err
		}
		removeErr := func() error {
			info, err := parent.Stat(".")
			if err != nil {
				return err
			}
			if Identity(info) != reviewed[filepath.Dir(want.Path)].Identity {
				return fmt.Errorf("opened removal parent changed")
			}
			got, err := parent.Lstat(filepath.Base(want.Path))
			if err != nil {
				return err
			}
			actual := node(want.Path, got)
			if got.IsDir() {
				actual.Size = want.Size
				actual.Modified = want.Modified
			}
			if actual != want {
				return fmt.Errorf("target changed at deletion boundary: %s", want.Path)
			}
			// Opening the parent must not legitimize a path swapped to a link.
			if err := validateRemovalParents(want.Path, reviewed); err != nil {
				return err
			}
			return parent.Remove(filepath.Base(want.Path))
		}()
		parent.Close()
		if removeErr != nil {
			return removeErr
		}
	}
	return nil
}
