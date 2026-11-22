// Application rules are ported from Mole a1ba2fb4 lib/clean/app_caches.sh and user.sh.
// Only explicitly regenerable leaves are authorized; account/profile roots never are.
package clean

import (
	"context"
	"crypto/sha256"
	"fmt"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"

	"github.com/aitobox/atbcmder/mole-bridge/internal/appmeta"
	"github.com/aitobox/atbcmder/mole-bridge/internal/safety"
)

type application struct {
	ID, Name string
	Bundles  []string
}
type applicationRule struct {
	ID                            string
	App                           application
	Pattern, Category, Kind, Risk string
	Selected                      bool
}

func applicationRules() []applicationRule {
	var rules []applicationRule
	add := func(app application, base string, leaves ...string) {
		for _, leaf := range leaves {
			category, kind, risk, selected := "user_caches", "cache", "safe", true
			low := strings.ToLower(leaf)
			if strings.Contains(low, "log") {
				category, kind = "system_logs", "logs"
			}
			if strings.Contains(low, "vsix") || strings.Contains(low, "wmpf") {
				risk, selected = "warning", false
			}
			if strings.Contains(low, "wmpf") {
				kind = "mini_program"
			}
			if strings.Contains(low, "code cache") || strings.Contains(low, "gpucache") {
				kind = "web_cache"
			}
			pattern := filepath.Join(base, leaf)
			sum := sha256.Sum256([]byte(app.ID + ":" + pattern))
			rules = append(rules, applicationRule{fmt.Sprintf("app.%x", sum[:8]), app, pattern, category, kind, risk, selected})
		}
	}
	electron := func(id, name, folder string) {
		add(application{id, name, []string{name}}, "Library/Application Support/"+folder, "Cache", "Code Cache", "GPUCache", "logs")
	}
	code := application{"com.microsoft.VSCode", "Visual Studio Code", []string{"Visual Studio Code", "Code"}}
	add(code, "Library/Application Support/Code", "Cache", "Code Cache", "GPUCache", "logs", "CachedData", "CachedExtensionVSIXs")
	cursor := application{"com.todesktop.230313mzl4w4u92", "Cursor", []string{"Cursor"}}
	add(cursor, "Library/Application Support/Cursor", "Cache", "Code Cache", "GPUCache", "logs", "CachedData", "CachedExtensionVSIXs")
	electron("com.tinyspeck.slackmacgap", "Slack", "Slack")
	electron("com.hnc.Discord", "Discord", "discord")
	electron("com.microsoft.teams2", "Microsoft Teams", "Microsoft/Teams")
	electron("com.anthropic.claudefordesktop", "Claude", "Claude")
	electron("com.openai.chat", "ChatGPT", "com.openai.chat")
	electron("notion.id", "Notion", "Notion")
	add(application{"dev.zed.Zed", "Zed", []string{"Zed"}}, "Library/Application Support/Zed", "node/cache", "node/node-v*/cache")
	wechat := application{"com.tencent.xinWeChat", "WeChat", []string{"WeChat", "WeChatAppEx"}}
	add(wechat, "Library/Containers/com.tencent.xinWeChat/Data", "Library/Caches", "Documents/app_data/log", ".wxapplet/WMPF", "Documents/app_data/radium/web/profiles/*/Cache")
	wecom := application{"com.tencent.WeWorkMac", "WeCom", []string{"企业微信", "WeCom", "WXWork", "WeComAgent"}}
	base := "Library/Containers/com.tencent.WeWorkMac/Data"
	add(wecom, base, "Library/Caches", "Library/Application Support/WXWork/Log", "Documents/cefcache/Default/Cache", "Documents/cefcache/Default/Code Cache", "Documents/cefcache/wew_*/Cache", "Documents/cefcache/wew_*/Code Cache")
	feishu := application{"com.bytedance.macos.feishu", "Feishu", []string{"飞书", "Feishu", "Lark"}}
	add(feishu, "Library", "Caches/LarkShell", "Containers/com.bytedance.macos.feishu/Data/Library/Caches")
	add(feishu, "Library/Application Support/LarkShell", "aha/users/*/profile_explorer/Cache", "iron/users/*/profile_main/Cache", "iron/users/*/profile_explorer/Cache")
	// Shared extension caches are independent rows, never silently owned by one editor.
	shared := application{"shared.codebuddy", "CodeBuddy / WorkBuddy", []string{"CodeBuddy", "CodeBuddy CN", "WorkBuddy"}}
	add(shared, "Library/Application Support/CodeBuddyExtension", "Cache", "logs")
	for _, browser := range []struct{ id, name, folder string }{
		{"com.google.Chrome", "Google Chrome", "Google/Chrome"}, {"com.microsoft.edgemac", "Microsoft Edge", "Microsoft Edge"}, {"com.brave.Browser", "Brave Browser", "BraveSoftware/Brave-Browser"},
	} {
		app := application{browser.id, browser.name, []string{browser.name}}
		before := len(rules)
		add(app, "Library/Application Support/"+browser.folder, "*/Cache", "*/Code Cache", "*/GPUCache", "*/DawnCache", "*/GrShaderCache")
		for i := before; i < len(rules); i++ {
			rules[i].Category = "browser_caches"
		}
	}
	firefox := application{"org.mozilla.firefox", "Firefox", []string{"Firefox"}}
	add(firefox, "Library/Application Support/Firefox/Profiles", "*/cache2")
	// Generic CacheStorage, ScriptCache, Cookies, IndexedDB, offline media and chat
	// stores are deliberately absent; they require separate ownership/offline rules.
	return rules
}

func (r applicationRule) matches(home, path string) bool {
	matched, err := filepath.Match(filepath.Join(home, r.Pattern), path)
	return err == nil && matched && path != home
}
func matchingAppRule(home, path string) *applicationRule {
	for _, rule := range applicationRules() {
		if rule.matches(home, path) {
			return &rule
		}
	}
	if rule := cacheLeafRule(home, path); rule != nil {
		return rule
	}
	relative, _ := filepath.Rel(home, path)
	parts := strings.Split(relative, string(filepath.Separator))
	if len(parts) > 3 && parts[0] == "Library" && parts[1] == "Containers" {
		for _, rule := range containerRules(home, parts[2]) {
			if rule.matches(home, path) {
				return &rule
			}
		}
	}
	return nil
}

type applicationIndex map[string]application

func readApplicationIndex(ctx context.Context, home string) applicationIndex {
	index := applicationIndex{}
	ctx, cancel := context.WithTimeout(ctx, 2*time.Second)
	defer cancel()
	count := 0
	var inspect func(string, int)
	inspect = func(root string, depth int) {
		if ctx.Err() != nil || count >= 512 || safety.ValidateNoLinks(root) != nil {
			return
		}
		entries, err := os.ReadDir(root)
		if err != nil {
			return
		}
		for _, entry := range entries {
			if ctx.Err() != nil || count >= 512 {
				return
			}
			path := filepath.Join(root, entry.Name())
			if entry.Type()&os.ModeSymlink != 0 || !entry.IsDir() {
				continue
			}
			if !strings.HasSuffix(entry.Name(), ".app") {
				if depth < 1 && !strings.HasPrefix(entry.Name(), ".") {
					inspect(path, depth+1)
				}
				continue
			}
			count++
			plist := appmeta.BundlePlistPath(path)
			if safety.ValidateNoLinks(plist) != nil {
				continue
			}
			fields, err := appmeta.ReadPlist(ctx, plist)
			if err != nil {
				continue
			}
			id := fields["CFBundleIdentifier"]
			if id == "" || strings.ContainsAny(id, "/\\\x00") {
				continue
			}
			name := fields["CFBundleDisplayName"]
			if name == "" {
				name = fields["CFBundleName"]
			}
			if name == "" {
				name = strings.TrimSuffix(entry.Name(), ".app")
			}
			app := index[id]
			app.ID, app.Name = id, name
			app.Bundles = append(app.Bundles, strings.TrimSuffix(entry.Name(), ".app"))
			index[id] = app
		}
	}
	inspect(filepath.Join(home, "Applications"), 0)
	inspect("/Applications", 0)
	inspect("/System/Applications", 0)
	return index
}

func appForPath(home, path, category string, index applicationIndex) application {
	relative, _ := filepath.Rel(home, path)
	// Explicit aliases establish presentation and exact process families, never a
	// broader deletion scope. Other cache directories require exact bundle IDs.
	aliases := map[string]application{
		"Google/Chrome":         {"com.google.Chrome", "Google Chrome", []string{"Google Chrome"}},
		"com.apple.Safari":      {"com.apple.Safari", "Safari", []string{"Safari"}},
		"Firefox":               {"org.mozilla.firefox", "Firefox", []string{"Firefox"}},
		"BraveSoftware":         {"com.brave.Browser", "Brave Browser", []string{"Brave Browser"}},
		"com.microsoft.edgemac": {"com.microsoft.edgemac", "Microsoft Edge", []string{"Microsoft Edge"}},
	}
	for alias, app := range aliases {
		root := filepath.Join("Library/Caches", alias)
		if safety.Contains(root, relative) {
			return app
		}
	}
	for _, rule := range applicationRules() {
		for _, root := range []string{"Library/Caches/" + rule.App.ID, "Library/Logs/" + rule.App.Name, "Library/Logs/" + rule.App.ID} {
			if safety.Contains(root, relative) {
				return rule.App
			}
		}
	}
	for _, root := range []string{"Library/Caches", "Library/Logs", ".cache"} {
		prefix := root + string(filepath.Separator)
		if strings.HasPrefix(relative, prefix) {
			id := strings.Split(strings.TrimPrefix(relative, prefix), string(filepath.Separator))[0]
			if app, ok := index[id]; ok {
				return app
			}
		}
	}
	if category == "user_caches" || category == "browser_caches" || category == "system_logs" {
		return application{ID: "unidentified", Name: "Unidentified caches"}
	}
	return application{ID: "system", Name: "System and other items"}
}

type ruleCandidate struct {
	Path  string
	Rule  applicationRule
	Issue string
}

func hasWildcard(parts []string) bool {
	for _, part := range parts {
		if strings.ContainsAny(part, "*?[") {
			return true
		}
	}
	return false
}

// Expand each rule without Glob's silent permission-error suppression.
func applicationCandidates(home string) []ruleCandidate {
	var result []ruleCandidate
	for _, rule := range scopedApplicationRules(home) {
		parts := strings.Split(filepath.Clean(rule.Pattern), string(filepath.Separator))
		count := 0
		var walk func(string, int, bool)
		walk = func(base string, index int, viaWildcard bool) {
			if count >= 4096 {
				return
			}
			info, err := os.Lstat(base)
			if os.IsNotExist(err) {
				return
			}
			if err != nil {
				if index < len(parts) && (viaWildcard || hasWildcard(parts[index:])) {
					return
				}
				result = append(result, ruleCandidate{base, rule, "unavailable"})
				return
			}
			if info.Mode()&os.ModeSymlink != 0 {
				if index < len(parts) && viaWildcard {
					return
				}
				result = append(result, ruleCandidate{base, rule, "contains_symlink"})
				return
			}
			if info.IsDir() && info.Mode().Perm()&0500 != 0500 {
				if index < len(parts) && (viaWildcard || hasWildcard(parts[index:])) {
					return
				}
				result = append(result, ruleCandidate{base, rule, "unavailable"})
				return
			}
			if index == len(parts) {
				count++
				result = append(result, ruleCandidate{base, rule, ""})
				return
			}
			if !info.IsDir() {
				return
			}
			component := parts[index]
			if !strings.ContainsAny(component, "*?[") {
				walk(filepath.Join(base, component), index+1, false)
				return
			}
			entries, err := os.ReadDir(base)
			if err != nil {
				return
			}
			for _, entry := range entries {
				matched, _ := filepath.Match(component, entry.Name())
				if !matched {
					continue
				}
				if component == "wew_*" {
					if _, err := strconv.ParseUint(strings.TrimPrefix(entry.Name(), "wew_"), 10, 64); err != nil {
						continue
					}
				}
				walk(filepath.Join(base, entry.Name()), index+1, true)
				if count >= 4096 {
					result = append(result, ruleCandidate{base, rule, "scan_incomplete"})
					return
				}
			}
		}
		walk(home, 0, false)
	}
	return result
}
