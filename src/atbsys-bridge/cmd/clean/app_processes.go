package clean

import (
	"context"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"

	"github.com/aitobox/atbcmder/mole-bridge/internal/appmeta"
	"github.com/aitobox/atbcmder/mole-bridge/internal/safety"
)

type processMetadata struct {
	identity string
	app      application
}

// processApplications resolves outer bundle metadata from live command paths,
// including renamed/relocated apps and their nested helper applications. It is
// protection evidence only: command strings never authorize deletion paths.
func (env *cleanupEnvironment) processApplications(ctx context.Context, data []byte) (map[string]application, bool) {
	applications := map[string]application{}
	complete, valid := true, false
	for _, line := range strings.Split(string(data), "\n") {
		fields := strings.Fields(line)
		if len(fields) < 2 {
			continue
		}
		if pid, err := strconv.Atoi(fields[0]); err == nil && pid > 0 {
			valid = true
		}
		// ps preserves newlines inside arguments. Inspect continuation paths for
		// protection too; only PID records establish that a listing was obtained.
		outer := ""
		for i := 0; i < len(line); i++ {
			if ctx.Err() != nil {
				return applications, false
			}
			if line[i] != '/' || (i > 0 && line[i-1] != ' ' && line[i-1] != '\t') {
				continue
			}
			relativeEnd := strings.Index(line[i:], ".app/")
			if relativeEnd < 0 {
				continue
			}
			root := line[i : i+relativeEnd+4]
			if outer != "" && safety.Contains(outer, root) {
				continue
			}
			info, err := os.Stat(root)
			if os.IsNotExist(err) {
				continue
			}
			if err != nil {
				complete = false
				continue
			}
			if !info.IsDir() {
				continue
			}
			outer = root
			plist := appmeta.BundlePlistPath(root)
			info, err = os.Lstat(plist)
			if err != nil || !info.Mode().IsRegular() {
				complete = false
				continue
			}
			identity := safety.Identity(info) + ":" + info.ModTime().String() + ":" + info.Mode().String() + ":" + strconv.FormatInt(info.Size(), 10)
			cached, ok := env.processMetadata[root]
			if !ok || cached.identity != identity {
				values, err := appmeta.ReadPlist(ctx, plist)
				if err != nil || values["CFBundleIdentifier"] == "" {
					complete = false
					continue
				}
				name := values["CFBundleDisplayName"]
				if name == "" {
					name = values["CFBundleName"]
				}
				if name == "" {
					name = strings.TrimSuffix(filepath.Base(root), ".app")
				}
				cached = processMetadata{identity, application{values["CFBundleIdentifier"], name, []string{strings.TrimSuffix(filepath.Base(root), ".app")}}}
				env.processMetadata[root] = cached
			}
			app := cached.app
			if previous, ok := applications[app.ID]; ok {
				app.Bundles = append(app.Bundles, previous.Bundles...)
			}
			applications[app.ID] = app
		}
	}
	return applications, complete && valid
}
func (env *cleanupEnvironment) captureProcesses(ctx context.Context) ([]byte, error) {
	if !env.lastAt.IsZero() && time.Since(env.lastAt) < 100*time.Millisecond {
		return env.lastProcesses, env.lastError
	}
	ctx, cancel := context.WithTimeout(ctx, 2*time.Second)
	defer cancel()
	data, err := env.processes(ctx)
	env.lastAt, env.lastProcesses, env.lastError = time.Now(), data, err
	if err == nil {
		apps, _ := env.processApplications(ctx, data)
		for id, app := range apps {
			if previous, ok := env.index[id]; ok {
				app.Bundles = append(app.Bundles, previous.Bundles...)
			}
			env.index[id] = app
		}
	}
	return data, err
}
