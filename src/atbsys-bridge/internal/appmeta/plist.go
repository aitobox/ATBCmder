// Package appmeta reads bounded application metadata without scanning app contents.
package appmeta

import (
	"bytes"
	"context"
	"encoding/xml"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"time"
)

// BundlePlistPath covers macOS bundles, flat iOS apps and App Store wrappers.
// Callers establish whether this metadata is trusted for their operation.
func BundlePlistPath(appPath string) string {
	standard := filepath.Join(appPath, "Contents", "Info.plist")
	for _, path := range []string{standard, filepath.Join(appPath, "Info.plist")} {
		if _, err := os.Lstat(path); err == nil {
			return path
		}
	}
	children, err := os.ReadDir(filepath.Join(appPath, "Wrapper"))
	if err == nil {
		for _, child := range children {
			if child.IsDir() && strings.HasSuffix(child.Name(), ".app") {
				path := filepath.Join(appPath, "Wrapper", child.Name(), "Info.plist")
				if _, err := os.Lstat(path); err == nil {
					return path
				}
			}
		}
	}
	return standard
}

// ReadPlist returns root string fields; nested identifiers never establish ownership.
func ReadPlist(ctx context.Context, path string) (map[string]string, error) {
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	data, err := io.ReadAll(io.LimitReader(f, (1<<20)+1))
	if err != nil || len(data) > 1<<20 {
		return nil, fmt.Errorf("application metadata unavailable or too large")
	}
	if bytes.HasPrefix(data, []byte("bplist")) {
		ctx, cancel := context.WithTimeout(ctx, 5*time.Second)
		defer cancel()
		data, err = exec.CommandContext(ctx, "/usr/bin/plutil", "-convert", "xml1", "-o", "-", path).Output()
		if err != nil || len(data) > 1<<20 {
			return nil, fmt.Errorf("application metadata conversion failed")
		}
	}
	return RootStrings(data), nil
}

// RootStrings extracts string-valued root keys without inspecting nested dictionaries.
func RootStrings(data []byte) map[string]string {
	fields := map[string]string{}
	decoder := xml.NewDecoder(bytes.NewReader(data))
	for {
		token, err := decoder.Token()
		if err != nil {
			return fields
		}
		start, ok := token.(xml.StartElement)
		if !ok || start.Name.Local != "dict" {
			continue
		}
		key := ""
		for {
			token, err = decoder.Token()
			if err != nil {
				return map[string]string{}
			}
			if end, ok := token.(xml.EndElement); ok && end.Name.Local == "dict" {
				return fields
			}
			child, ok := token.(xml.StartElement)
			if !ok {
				continue
			}
			if child.Name.Local == "key" {
				if err := decoder.DecodeElement(&key, &child); err != nil {
					return map[string]string{}
				}
			} else {
				if child.Name.Local == "string" && key != "" {
					var value string
					if err := decoder.DecodeElement(&value, &child); err != nil {
						return map[string]string{}
					}
					fields[key] = value
				} else if err := decoder.Skip(); err != nil {
					return map[string]string{}
				}
				key = ""
			}
		}
	}
}
