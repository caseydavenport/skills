// Command gostd checks Go files against the mechanical rules in the standards-review skill.
package main

import (
	"bufio"
	"encoding/json"
	"flag"
	"fmt"
	"go/ast"
	"go/parser"
	"go/token"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"time"
)

type options struct {
	newFiles map[string]bool
	year     int
	internal []string
}

func main() {
	jsonOut := flag.Bool("json", false, "emit findings as JSON")
	newFiles := flag.String("new", "", "comma-separated files added in this change")
	year := flag.Int("year", time.Now().Year(), "year the copyright header must end in")
	internal := flag.String("internal", "", "comma-separated import prefixes grouped as internal, on top of the module path")
	flag.Parse()

	opts := options{
		newFiles: map[string]bool{},
		year:     *year,
		internal: splitList(*internal),
	}
	for _, f := range splitList(*newFiles) {
		opts.newFiles[filepath.Clean(f)] = true
	}

	findings, err := lintFiles(flag.Args(), opts)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(2)
	}
	if *jsonOut {
		if findings == nil {
			findings = []Finding{}
		}
		if err := json.NewEncoder(os.Stdout).Encode(findings); err != nil {
			fmt.Fprintln(os.Stderr, err)
			os.Exit(2)
		}
	} else {
		for _, f := range findings {
			fmt.Printf("%s:%d: [%s] %s\n", f.File, f.Line, f.Rule, f.Message)
		}
	}
	if len(findings) > 0 {
		os.Exit(1)
	}
}

func splitList(s string) []string {
	var out []string
	for part := range strings.SplitSeq(s, ",") {
		if part = strings.TrimSpace(part); part != "" {
			out = append(out, part)
		}
	}
	return out
}

func lintFiles(paths []string, opts options) ([]Finding, error) {
	receiversByDir := map[string]map[string]string{}
	phrasesByDir := map[string]phraseSites{}
	modules := map[string]string{}
	var findings []Finding
	for _, path := range paths {
		path = filepath.Clean(path)
		src, err := os.ReadFile(path)
		if err != nil {
			return nil, err
		}
		dir := filepath.Dir(path)
		receivers, ok := receiversByDir[dir]
		if !ok {
			receivers = packageReceivers(dir)
			receiversByDir[dir] = receivers
		}
		phrases, ok := phrasesByDir[dir]
		if !ok {
			phrases = packagePhrases(dir)
			phrasesByDir[dir] = phrases
		}
		module, ok := modules[dir]
		if !ok {
			module = findModulePath(dir)
			modules[dir] = module
		}
		fileFindings, err := lintSource(path, src, opts, module, receivers, phrases)
		if err != nil {
			findings = append(findings, Finding{
				File:    path,
				Line:    1,
				Rule:    "go.parse",
				Message: err.Error(),
			})
			continue
		}
		findings = append(findings, fileFindings...)
	}
	sort.SliceStable(findings, func(i, j int) bool {
		if findings[i].File != findings[j].File {
			return findings[i].File < findings[j].File
		}
		return findings[i].Line < findings[j].Line
	})
	return findings, nil
}

func lintSource(path string, src []byte, opts options, module string, receivers map[string]string, phrases phraseSites) ([]Finding, error) {
	fset := token.NewFileSet()
	file, err := parser.ParseFile(fset, path, src, parser.ParseComments|parser.SkipObjectResolution)
	if err != nil {
		return nil, err
	}
	if ast.IsGenerated(file) {
		return nil, nil
	}
	if receivers == nil {
		receivers = dominantReceivers([]*ast.File{file})
	}
	fileCtx := &fileContext{
		fset:        fset,
		file:        file,
		path:        path,
		src:         src,
		lines:       strings.Split(string(src), "\n"),
		isTest:      strings.HasSuffix(path, "_test.go"),
		isNew:       opts.newFiles[path],
		year:        opts.year,
		modulePath:  module,
		internal:    opts.internal,
		logrusName:  "logrus",
		receivers:   receivers,
		phraseSites: phrases,
	}
	fileCtx.run()
	return fileCtx.findings, nil
}

// packageReceivers parses every Go file in dir, so receiver consistency is judged across the whole package.
func packageReceivers(dir string) map[string]string {
	matches, err := filepath.Glob(filepath.Join(dir, "*.go"))
	if err != nil {
		return nil
	}
	fset := token.NewFileSet()
	var files []*ast.File
	for _, m := range matches {
		f, err := parser.ParseFile(fset, m, nil, parser.SkipObjectResolution)
		if err != nil {
			continue
		}
		files = append(files, f)
	}
	return dominantReceivers(files)
}

func dominantReceivers(files []*ast.File) map[string]string {
	counts := map[string]map[string]int{}
	for _, f := range files {
		for _, decl := range f.Decls {
			fn, ok := decl.(*ast.FuncDecl)
			if !ok || fn.Recv == nil || len(fn.Recv.List) == 0 || len(fn.Recv.List[0].Names) == 0 {
				continue
			}
			typeName := identName(fn.Recv.List[0].Type)
			if counts[typeName] == nil {
				counts[typeName] = map[string]int{}
			}
			counts[typeName][fn.Recv.List[0].Names[0].Name]++
		}
	}
	dominant := map[string]string{}
	for typeName, names := range counts {
		best, bestCount, tied := "", 0, false
		for name, n := range names {
			switch {
			case n > bestCount:
				best, bestCount, tied = name, n, false
			case n == bestCount:
				tied = true
			}
		}
		if !tied && best != "_" {
			dominant[typeName] = best
		}
	}
	return dominant
}

func findModulePath(dir string) string {
	abs, err := filepath.Abs(dir)
	if err != nil {
		return ""
	}
	for {
		if module := readModulePath(filepath.Join(abs, "go.mod")); module != "" {
			return module
		}
		parent := filepath.Dir(abs)
		if parent == abs {
			return ""
		}
		abs = parent
	}
}

func readModulePath(goMod string) string {
	f, err := os.Open(goMod)
	if err != nil {
		return ""
	}
	defer func() {
		if err := f.Close(); err != nil {
			fmt.Fprintln(os.Stderr, err)
		}
	}()
	scanner := bufio.NewScanner(f)
	for scanner.Scan() {
		if module, ok := strings.CutPrefix(strings.TrimSpace(scanner.Text()), "module "); ok {
			return strings.Trim(strings.TrimSpace(module), "\"")
		}
	}
	return ""
}
