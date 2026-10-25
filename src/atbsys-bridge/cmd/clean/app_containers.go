package clean

import (
	"context"
	"crypto/sha256"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"time"

	"github.com/aitobox/atbcmder/mole-bridge/internal/appmeta"
	"github.com/aitobox/atbcmder/mole-bridge/internal/safety"
)

var uuidContainerName = regexp.MustCompile(`(?i)^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$`)

// UUID containers inherit only an existing reviewed application's narrow rules.
// Their directory name is not ownership evidence; metadata is read again at use.
func containerRules(home, name string) []applicationRule {
	if !uuidContainerName.MatchString(name) {
		return nil
	}
	root := filepath.Join(home, "Library/Containers", name)
	metadata := filepath.Join(root, ".com.apple.containermanagerd.metadata.plist")
	if safety.ValidateNoLinks(metadata) != nil {
		return nil
	}
	info, err := os.Stat(metadata)
	if err != nil || !info.Mode().IsRegular() || info.Mode().Perm()&0444 == 0 {
		return nil
	}
	ctx, cancel := context.WithTimeout(context.Background(), time.Second)
	defer cancel()
	fields, err := appmeta.ReadPlist(ctx, metadata)
	if err != nil {
		return nil
	}
	owner := fields["MCMMetadataIdentifier"]
	var result []applicationRule
	for _, rule := range applicationRules() {
		prefix := "Library/Containers/" + rule.App.ID + "/"
		if rule.App.ID != owner || !strings.HasPrefix(rule.Pattern, prefix) {
			continue
		}
		rule.Pattern = "Library/Containers/" + name + "/" + strings.TrimPrefix(rule.Pattern, prefix)
		rule.ID += ".container." + strings.ToLower(name)
		result = append(result, rule)
	}
	return result
}

// cacheLeafRule splits known temporary children from protected siblings inside
// an already-permitted generic cache directory. It never applies to app data.
func cacheLeafRule(home, path string) *applicationRule {
	relative, err := filepath.Rel(home, path)
	if err != nil {
		return nil
	}
	parts := strings.Split(relative, string(filepath.Separator))
	parent := ""
	if len(parts) == 4 && parts[0] == "Library" && parts[1] == "Caches" {
		parent = parts[2]
	}
	if len(parts) == 3 && parts[0] == ".cache" {
		parent = parts[1]
	}
	if parent == "" || !genericCacheName(parent) {
		return nil
	}
	leaf := parts[len(parts)-1]
	kind, category := "cache", "user_caches"
	switch leaf {
	case "Cache", "Code Cache", "GPUCache":
	case "logs":
		kind, category = "logs", "system_logs"
	default:
		return nil
	}
	key := sha256.Sum256([]byte(relative))
	return &applicationRule{ID: fmt.Sprintf("cache-leaf.%x", key[:8]), Pattern: relative, Category: category, Kind: kind, Risk: "safe", Selected: true}
}
func scopedApplicationRules(home string) []applicationRule {
	rules := applicationRules()
	for _, root := range []string{filepath.Join(home, "Library/Caches"), filepath.Join(home, ".cache")} {
		for _, parent := range children(root) {
			for _, path := range children(parent) {
				if rule := cacheLeafRule(home, path); rule != nil {
					rules = append(rules, *rule)
				}
			}
		}
	}
	for _, path := range children(filepath.Join(home, "Library/Containers")) {
		rules = append(rules, containerRules(home, filepath.Base(path))...)
	}
	return rules
}
