// Package safety provides fail-closed filesystem guards shared by destructive commands.
package safety

import (
    "bufio"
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
type Policy struct { Home string; protected []string }

// NewPolicy accepts a physical or system-aliased absolute HOME, never a shared root.
func NewPolicy(home string) (*Policy, error) {
    if !filepath.IsAbs(home) || filepath.Clean(home) == string(filepath.Separator) { return nil, fmt.Errorf("home must be an absolute user directory") }
    canonical, err := filepath.EvalSymlinks(home)
    if err != nil { return nil, fmt.Errorf("resolve home: %w", err) }
    info, err := os.Stat(canonical)
    if err != nil || !info.IsDir() { return nil, fmt.Errorf("home is not a directory") }
    p := &Policy{Home: filepath.Clean(canonical)}
    if err := p.loadWhitelist(); err != nil { return nil, err }
    return p, nil
}

// Contains reports a path-boundary-aware descendant relationship.
func Contains(parent, child string) bool { return child == parent || strings.HasPrefix(child, parent + string(filepath.Separator)) }
// Intersects includes both protected descendants and parents containing exclusions.
func Intersects(a, b string) bool { return Contains(a,b) || Contains(b,a) }

func (p *Policy) loadWhitelist() error {
    name := filepath.Join(p.Home, ".config", "atbsys", "whitelist")
    info, err := os.Lstat(name)
    if os.IsNotExist(err) { return nil }
    if err != nil { return fmt.Errorf("whitelist unavailable: %w", err) }
    if !info.Mode().IsRegular() || info.Mode().Perm() & 0444 == 0 { return fmt.Errorf("whitelist is not a readable regular file") }
    if err := ValidateNoLinks(name); err != nil { return fmt.Errorf("unsafe whitelist: %w", err) }
    f, err := os.Open(name)
    if err != nil { return fmt.Errorf("whitelist unavailable: %w", err) }
    defer f.Close()
    sc := bufio.NewScanner(f)
    for sc.Scan() {
        line := strings.TrimSpace(sc.Text())
        if line == "" || strings.HasPrefix(line,"#") { continue }
        if !utf8.ValidString(line) || strings.ContainsRune(line,0) { return fmt.Errorf("invalid whitelist entry") }
        if line == "~" { line = p.Home } else if strings.HasPrefix(line,"~/") { line = filepath.Join(p.Home,line[2:]) }
        if !filepath.IsAbs(line) { return fmt.Errorf("whitelist entry must be absolute") }
        // Globs cannot safely authorize a parent deletion; fail closed instead.
        if strings.ContainsAny(line,"*?[") { return fmt.Errorf("unsupported wildcard in whitelist") }
        line = filepath.Clean(line)
        p.protected = append(p.protected,line)
        // Existing aliases must protect the same real object as physical paths.
        if real, err := resolveExistingPrefix(line); err == nil { p.protected = append(p.protected, real) } else { return fmt.Errorf("whitelist path cannot be resolved: %w",err) }
    }
    if err := sc.Err(); err != nil { return fmt.Errorf("read whitelist: %w",err) }
    return nil
}

func resolveExistingPrefix(path string) (string,error) {
    current := path
    var tail []string
    for {
        real, err := filepath.EvalSymlinks(current)
        if err == nil { for i:=len(tail)-1;i>=0;i-- { real=filepath.Join(real,tail[i]) }; return real,nil }
        if !os.IsNotExist(err) { return "",err }
        parent := filepath.Dir(current)
        if parent == current { return "",err }
        tail=append(tail,filepath.Base(current)); current=parent
    }
}

// ValidateNoLinks rejects a link at any component, including dangling links.
func ValidateNoLinks(path string) error {
    if !filepath.IsAbs(path) || strings.ContainsRune(path,0) { return fmt.Errorf("path must be absolute") }
    path=filepath.Clean(path)
    for probe:=path;;probe=filepath.Dir(probe) {
        info,err:=os.Lstat(probe)
        if err != nil { return fmt.Errorf("cannot inspect %s: %w",probe,err) }
        if info.Mode() & os.ModeSymlink != 0 { return fmt.Errorf("symbolic link refused: %s",probe) }
        if probe==filepath.Dir(probe) { break }
    }
    return nil
}

// Validate checks a home-owned target and every ancestor against exclusions.
func (p *Policy) Validate(path string) error {
    if !filepath.IsAbs(path) { return fmt.Errorf("path must be absolute") }
    path=filepath.Clean(path)
    if path==p.Home || !Contains(p.Home,path) { return fmt.Errorf("target is outside a permitted home descendant") }
    if err:=ValidateNoLinks(path);err!=nil { return err }
    for _, keep:=range p.protected { if Intersects(path,keep) { return fmt.Errorf("target intersects a whitelist exclusion") } }
    return nil
}

// Node records the identity and content metadata of one reviewed filesystem entry.
type Node struct { Path string `json:"path"`; Identity string `json:"identity"`; Size int64 `json:"size"`; Modified int64 `json:"modified"`; Mode uint32 `json:"mode"` }
// Snapshot binds a recursive candidate to the identity of its ancestors and members.
type Snapshot struct { Path string `json:"path"`; Parents []Node `json:"parents"`; Nodes []Node `json:"nodes"`; Digest string `json:"digest"` }

// Identity remains stable for an inode; size/time are separately compared for members.
func Identity(info os.FileInfo) string {
    value:=reflect.ValueOf(info.Sys())
    if value.Kind()==reflect.Pointer { value=value.Elem() }
    if value.IsValid() && value.Kind()==reflect.Struct {
        dev,ino:=value.FieldByName("Dev"),value.FieldByName("Ino")
        if dev.IsValid() && ino.IsValid() { return fmt.Sprintf("%v:%v",dev.Interface(),ino.Interface()) }
    }
    return fmt.Sprintf("%s:%d:%d",info.Name(),info.Size(),info.ModTime().UnixNano())
}
func node(path string,info os.FileInfo) Node { return Node{path,Identity(info),info.Size(),info.ModTime().UnixNano(),uint32(info.Mode())} }

// SnapshotPath refuses incomplete traversals and records identities before preview.
func SnapshotPath(path string) (*Snapshot,error) {
    if err:=ValidateNoLinks(path);err!=nil{return nil,err}
    path=filepath.Clean(path)
    s:=&Snapshot{Path:path,Parents:[]Node{},Nodes:[]Node{}}
    for parent:=filepath.Dir(path);;parent=filepath.Dir(parent) {
        info,err:=os.Lstat(parent);if err!=nil{return nil,err}
        s.Parents=append(s.Parents,node(parent,info))
        if parent==filepath.Dir(parent){break}
    }
    err:=filepath.WalkDir(path,func(name string,d fs.DirEntry,walkErr error)error{
        if walkErr!=nil{return walkErr}
        info,err:=d.Info();if err!=nil{return err}
        // Nested links are kept with the enclosing candidate, avoiding aliases
        // to persistent files and making the preview's ownership unambiguous.
        if info.Mode() & os.ModeSymlink != 0 {return fmt.Errorf("symbolic link in candidate: %s",name)}
        if info.IsDir() && info.Mode().Perm() & 0500 != 0500 {return fmt.Errorf("directory traversal unavailable: %s",name)}
        s.Nodes=append(s.Nodes,node(name,info));return nil
    })
    if err!=nil{return nil,err}
    data,_:=json.Marshal(s.Nodes);digest:=sha256.Sum256(data);s.Digest=hex.EncodeToString(digest[:])
    return s,nil
}

// Validate detects replacements, changed content, new descendants, and parent swaps.
func (s *Snapshot) Validate() error {
    current,err:=SnapshotPath(s.Path);if err!=nil{return err}
    if current.Digest!=s.Digest || len(current.Parents)!=len(s.Parents) {return fmt.Errorf("reviewed target changed; rescan required")}
    for i,parent:=range s.Parents {if current.Parents[i].Identity!=parent.Identity{return fmt.Errorf("reviewed ancestor changed; rescan required")}}
    return nil
}

// RemoveReviewed removes only reviewed entries via an anchored directory handle.
// A newly added child is never recursively swept; its directory removal fails.
func RemoveReviewed(root *os.Root, home string, s *Snapshot, guard func() error) error {
    if err:=s.Validate();err!=nil{return err}
    if guard!=nil {if err:=guard();err!=nil{return err}}
    for i:=len(s.Nodes)-1;i>=0;i-- {
        want:=s.Nodes[i]
        relative,err:=filepath.Rel(home,want.Path)
        if err!=nil || relative=="." || strings.HasPrefix(relative,".."+string(filepath.Separator)) {return fmt.Errorf("target escaped anchor")}
        got,err:=root.Lstat(relative);if err!=nil{return err}
        if node(want.Path,got)!=want {return fmt.Errorf("target changed at deletion boundary: %s",want.Path)}
        if err:=root.Remove(relative);err!=nil{return err}
    }
    return nil
}
