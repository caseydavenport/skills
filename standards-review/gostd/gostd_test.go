package main

import (
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
)

type lintCase struct {
	name string
	path string
	src  string

	// Rules that must fire. Empty means the source must lint clean.
	want []string
}

var lintCases = []lintCase{
	{
		name: "half-split call",
		src:  "func f() {\n\tg(" + strings.Repeat("a", 90) + ", b,\n\t\t" + strings.Repeat("c", 90) + ")\n}\n",
		want: []string{"go.half-split"},
	},
	{
		name: "half-split call that fits reports only the join",
		src:  "func f() {\n\tg(a, b,\n\t\tc)\n}\n",
		want: []string{"go.fits-one-line"},
	},
	{
		name: "expanded call that fits",
		src:  "func f() {\n\tg(\n\t\ta,\n\t\tb,\n\t)\n}\n",
		want: []string{"go.fits-one-line"},
	},
	{
		name: "expanded call too long to join",
		src:  "func f() {\n\tg(\n\t\t" + strings.Repeat("a", 90) + ",\n\t\t" + strings.Repeat("b", 90) + ",\n\t)\n}\n",
	},
	{
		name: "call hugging a func literal",
		src:  "func f(t *testing.T) {\n\tt.Run(\"x\", func(t *testing.T) {\n\t\tg(t)\n\t})\n}\n",
	},
	{
		name: "gomega Eventually hug",
		src:  "func f() {\n\tEventually(func() error {\n\t\treturn nil\n\t}, \"5s\").Should(Succeed())\n}\n",
	},
	{
		name: "first argument on the opening line",
		src:  "func f() {\n\tx = append(x,\n\t\t" + strings.Repeat("a", 90) + ",\n\t\t" + strings.Repeat("b", 90) + ",\n\t)\n}\n",
	},
	{
		name: "half-split signature",
		src:  "func f(" + strings.Repeat("a", 90) + " int,\n\t" + strings.Repeat("b", 90) + " int,\n) {\n\tg()\n}\n",
		want: []string{"go.half-split"},
	},
	{
		name: "expanded signature that fits",
		src:  "func f(\n\ta int,\n\tb int,\n) {\n\tg()\n}\n",
		want: []string{"go.fits-one-line"},
	},
	{
		name: "one-line map with two entries",
		src:  "var m = map[string]int{\"a\": 1, \"b\": 2}\n",
		want: []string{"go.map-split"},
	},
	{
		name: "closing and opening brace on one line",
		src:  "var x = []T{\n\t{\n\t\tA: 1,\n\t}, {\n\t\tA: 2,\n\t},\n}\n",
		want: []string{"go.elem-same-line"},
	},
	{
		name: "third-party before stdlib",
		src:  "import (\n\t\"github.com/x/y\"\n\n\t\"fmt\"\n)\n",
		want: []string{"go.imports"},
	},
	{
		name: "stdlib mixed into third-party group",
		src:  "import (\n\t\"fmt\"\n\t\"github.com/x/y\"\n)\n",
		want: []string{"go.imports"},
	},
	{
		name: "three clean import groups",
		src:  "import (\n\t\"fmt\"\n\n\t\"github.com/x/y\"\n\n\t\"example.com/mod/pkg\"\n)\n",
	},
	{
		name: "logrus aliased as log",
		src:  "import log \"github.com/sirupsen/logrus\"\n\nfunc f() {\n\tlog.Info(\"x\")\n}\n",
		want: []string{"go.logrus-alias"},
	},
	{
		name: "error inlined in a log format string",
		src:  "func f(err error) {\n\tlogrus.Errorf(\"failed: %v\", err)\n}\n",
		want: []string{"go.logrus-witherror"},
	},
	{
		name: "error passed as a log field",
		src:  "func f(err error) {\n\tlogrus.WithField(\"error\", err).Warn(\"failed\")\n}\n",
		want: []string{"go.logrus-witherror"},
	},
	{
		name: "WithError is clean",
		src:  "func f(err error) {\n\tlogrus.WithError(err).Warn(\"failed\")\n}\n",
	},
	{
		name: "log chain split when it fits",
		src:  "func f(err error) {\n\tlogrus.WithError(err).\n\t\tWarn(\"failed\")\n}\n",
		want: []string{"go.fits-one-line"},
	},
	{
		name: "Errorf with %v on an error",
		src:  "func f(err error) error {\n\treturn fmt.Errorf(\"get thing: %v\", err)\n}\n",
		want: []string{"go.errorf-wrap"},
	},
	{
		name: "Errorf with %w is clean",
		src:  "func f(err error) error {\n\treturn fmt.Errorf(\"get thing: %w\", err)\n}\n",
	},
	{
		name: "capitalized error string",
		src:  "var e = errors.New(\"Failed to get thing\")\n",
		want: []string{"go.error-string"},
	},
	{
		name: "acronym error string is clean",
		src:  "var e = errors.New(\"IP pool is full\")\n",
	},
	{
		name: "bare type assertion",
		src:  "func f(x any) int {\n\treturn x.(int)\n}\n",
		want: []string{"go.type-assert"},
	},
	{
		name: "two-value type assertion and type switch",
		src:  "func f(x any) int {\n\tif v, ok := x.(int); ok {\n\t\treturn v\n\t}\n\tswitch x.(type) {\n\tcase int:\n\t}\n\treturn 0\n}\n",
	},
	{
		name: "inline anonymous struct",
		src:  "func f() {\n\tvar doc struct {\n\t\tA int\n\t}\n\tg(doc)\n}\n",
		want: []string{"go.anon-struct"},
	},
	{
		name: "anonymous struct test table",
		src:  "func f() {\n\tfor _, tt := range []struct {\n\t\tname string\n\t}{} {\n\t\tg(tt)\n\t}\n}\n",
		want: []string{"go.anon-struct"},
	},
	{
		name: "inline interface parameter",
		src:  "func f(h interface {\n\tServe()\n}) {\n\th.Serve()\n}\n",
		want: []string{"go.anon-interface"},
	},
	{
		name: "inline interface type assertion",
		src:  "func f(x any) bool {\n\t_, ok := x.(interface{ Flush() })\n\treturn ok\n}\n",
		want: []string{"go.anon-interface"},
	},
	{
		name: "inline interface constraint",
		src:  "func f[T interface{ ~int }](v T) T {\n\treturn v\n}\n",
		want: []string{"go.anon-interface"},
	},
	{
		name: "named interface is clean",
		src:  "type server interface {\n\tServe()\n}\n",
	},
	{
		name: "empty struct is clean",
		src:  "var seen = map[string]struct{}{}\n",
	},
	{
		name: "several fields on one line",
		src:  "type P struct {\n\tX, Y int\n}\n",
		want: []string{"go.multi-field"},
	},
	{
		name: "embedded field after a named one",
		src:  "type P struct {\n\tx int\n\n\tsync.Mutex\n}\n",
		want: []string{"go.embedded-first"},
	},
	{
		name: "loop variable copy",
		src:  "func f(xs []int) {\n\tfor _, x := range xs {\n\t\tx := x\n\t\tg(&x)\n\t}\n}\n",
		want: []string{"go.loopvar-copy"},
	},
	{
		name: "pointer helper function",
		src:  "func boolPtr(b bool) *bool {\n\treturn &b\n}\n",
		want: []string{"go.ptr-helper"},
	},
	{
		name: "pointer helper literal",
		src:  "func f() {\n\tg(func() *bool {\n\t\tb := true\n\t\treturn &b\n\t}())\n}\n",
		want: []string{"go.ptr-helper"},
	},
	{
		name: "var with initializer in a function",
		src:  "func f() {\n\tvar x = 1\n\tg(x)\n}\n",
		want: []string{"go.var-define"},
	},
	{
		name: "named return",
		src:  "func f() (n int) {\n\treturn 1\n}\n",
		want: []string{"go.named-return"},
	},
	{
		name: "one-line function body",
		src:  "func (s stub) Ready() bool { return true }\n",
		want: []string{"go.one-line-func"},
	},
	{
		name: "test function docs are free-form",
		path: "x_test.go",
		src:  "// Checks the thing.\nfunc TestFoo(t *testing.T) {\n\tg(t)\n}\n",
	},
	{
		name: "exported function and type without a doc comment",
		src:  "func Foo() {\n\tg()\n}\n\ntype Bar struct{}\n",
		want: []string{"go.doc-missing", "go.doc-missing"},
	},
	{
		name: "unexported function and test entry point need no doc comment for the linter",
		src:  "func foo() {\n\tg()\n}\n",
	},
	{
		name: "doc comment without the name",
		src:  "// Does the thing.\nfunc Foo() {\n\tg()\n}\n",
		want: []string{"go.doc-name"},
	},
	{
		name: "doc comments that start with the name",
		src:  "// Foo does the thing.\nfunc Foo() {\n\tg()\n}\n\n// A Bar holds things.\ntype Bar struct{}\n",
	},
	{
		name: "long receiver name",
		src:  "func (srv *Server) Start() {\n\tg()\n}\n",
		want: []string{"go.receiver"},
	},
	{
		name: "inconsistent receiver name",
		src:  "func (s *Server) A() {\n\tg()\n}\n\nfunc (s *Server) B() {\n\tg()\n}\n\nfunc (v *Server) C() {\n\tg()\n}\n",
		want: []string{"go.receiver"},
	},
	{
		name: "sentinel compared with ==",
		src:  "func f(err error) bool {\n\treturn err == io.EOF\n}\n",
		want: []string{"go.error-compare"},
	},
	{
		name: "gomega imported without a dot",
		path: "x_test.go",
		src:  "import \"github.com/onsi/gomega\"\n\nvar _ = gomega.Equal\n",
		want: []string{"go.gomega-dot"},
	},
	{
		name: "separator comment",
		src:  "// -----------\nvar x = 1\n",
		want: []string{"comment.separator"},
	},
	{
		name: "comment describing the change",
		src:  "// The cache is now keyed by name.\nvar x = 1\n",
		want: []string{"comment.change-words"},
	},
	{
		name: "purpose phrasing and time.Now are clean",
		src:  "// The key is used to build the index, and time.Now() stamps it.\nvar x = 1\n",
	},
	{
		name: "TODO without a ticket",
		src:  "// TODO: handle v6.\nvar x = 1\n",
		want: []string{"comment.todo"},
	},
	{
		name: "TODO with a ticket",
		src:  "// TODO(PROJ-123): handle v6.\nvar x = 1\n",
	},
	{
		name: "TODO with a personal follow-up marker",
		src:  "// TODO: ALEX: handle v6.\nvar x = 1\n",
	},
	{
		name: "emdash in a comment",
		src:  "// Resync the sets — all of them.\nvar x = 1\n",
		want: []string{"comment.dash"},
	},
	{
		name: "home path in code",
		src:  "var p = \"" + homePath + "/tmp\"\n",
		want: []string{"code.home-path"},
	},
	{
		name: "line past 180",
		src:  "func f() {\n\tg(" + strings.Repeat("a, ", 62) + "b)\n}\n",
		want: []string{"go.line-length"},
	},
	{
		name: "miscased initialisms",
		src:  "func parseUrl(userId string) {\n\tg(userId)\n}\n\ntype HttpServer struct{}\n",
		want: []string{"go.naming"},
	},
	{
		name: "correct initialisms",
		src:  "func parseURL(userID string, userIDs []string) {\n\tipPool, urlPath := userID, userIDs\n\tg(ipPool, urlPath)\n}\n\n// HTTPServer serves.\ntype HTTPServer struct{}\n\nvar IPv4Pool = 1\n",
	},
	{
		name: "underscore in a name",
		src:  "var max_size = 1\n",
		want: []string{"go.naming"},
	},
	{
		name: "underscored test entry point is clean",
		path: "x_test.go",
		src:  "func TestFoo_Bar(t *testing.T) {\n\tg(t)\n}\n",
	},
	{
		name: "short name in a wide scope",
		src:  "func f() {\n\tx := g()\n" + strings.Repeat("\tg()\n", 16) + "\tg(x)\n}\n",
		want: []string{"go.short-name"},
	},
	{
		name: "short name in a tight scope",
		src:  "func f(alloc T) {\n\tif aa, ok := toAccountingAllocation(&alloc); ok {\n\t\tg(aa)\n\t}\n}\n",
	},
	{
		name: "count map named for the things counted",
		src:  "func f() {\n\tallocationsByNode := map[string]int{}\n\tg(allocationsByNode)\n}\n",
		want: []string{"go.count-name"},
	},
	{
		name: "type ending in a placeholder word",
		src:  "type nodeEntry struct {\n\tname string\n}\n",
		want: []string{"go.placeholder-type-name"},
	},
	{
		name: "type named for what it is",
		src:  "type ipPoolPlacement struct {\n\tname string\n}\n",
	},
	{
		name: "count map with a num prefix",
		src:  "func f() {\n\tnumAllocationsByNode := make(map[string]int)\n\tg(numAllocationsByNode)\n}\n",
	},
	{
		name: "early return on success",
		src:  "func f() error {\n\terr := g()\n\tif err == nil {\n\t\treturn nil\n\t}\n\treturn retry(err)\n}\n",
		want: []string{"go.success-return-first"},
	},
	{
		name: "err == nil as the failure case is clean",
		src:  "func f() error {\n\terr := get()\n\tif err == nil {\n\t\treturn fmt.Errorf(\"still exists\")\n\t}\n\treturn check(err)\n}\n",
	},
	{
		name: "error path in the if is clean",
		src:  "func f() error {\n\tif err := g(); err != nil {\n\t\treturn retry(err)\n\t}\n\treturn nil\n}\n",
	},
	{
		name: "range variable copied into a new name",
		src:  "func f(hs []int) {\n\tfor _, h := range hs {\n\t\thandle := h\n\t\tg(&handle)\n\t}\n}\n",
		want: []string{"go.loopvar-copy"},
	},
	{
		name: "range variable still used after a derived local",
		src:  "func f(hs []int) {\n\tfor _, h := range hs {\n\t\thandle := h\n\t\tg(&handle, h)\n\t}\n}\n",
	},
	{
		name: "BeforeSuite nested in Describe",
		path: "x_test.go",
		src:  "var _ = Describe(\"x\", func() {\n\tBeforeSuite(func() {\n\t\tg()\n\t})\n})\n",
		want: []string{"go.ginkgo-suite-hook"},
	},
	{
		name: "top-level BeforeSuite is clean",
		path: "x_test.go",
		src:  "var _ = BeforeSuite(func() {\n\tg()\n})\n",
	},
	{
		name: "CEL rule comparing to an empty string",
		src:  "type T struct {\n\t// +kubebuilder:validation:XValidation:rule=\"self.name != ''\",message=\"name required\"\n\tName string\n}\n",
		want: []string{"comment.cel-empty-string"},
	},
	{
		name: "stale copyright year",
		src:  "",
		want: []string{"copyright"},
	},
	{
		name: "generated file is skipped",
		src:  "",
	},
}

func sourceFor(tc lintCase) string {
	switch tc.name {
	case "stale copyright year":
		return "// Copyright (c) 2021-2024 Tigera, Inc. All rights reserved.\n\npackage p\n"
	case "generated file is skipped":
		return "// Code generated by x. DO NOT EDIT.\n\npackage p\n\nvar m = map[string]int{\"a\": 1, \"b\": 2}\n"
	}
	return "package p\n\n" + tc.src
}

func TestRules(t *testing.T) {
	opts := options{
		newFiles: map[string]bool{},
		year:     2026,
	}
	for _, tc := range lintCases {
		t.Run(tc.name, func(t *testing.T) {
			path := tc.path
			if path == "" {
				path = "x.go"
			}
			findings, err := lintSource(path, []byte(sourceFor(tc)), opts, "example.com/mod", nil, nil)
			if err != nil {
				t.Fatalf("parse: %v", err)
			}
			var got []string
			for _, f := range findings {
				got = append(got, f.Rule)
			}
			if len(tc.want) == 0 && len(got) > 0 {
				t.Fatalf("want clean, got %v", findings)
			}
			for _, rule := range tc.want {
				if !slices.Contains(got, rule) {
					t.Errorf("want %s, got %v", rule, findings)
				}
			}
		})
	}
}

// repeatCase is a package written to a temp dir, and whether a.go's comment should read as a repeat.
type repeatCase struct {
	name  string
	files map[string]string
	want  bool
}

func TestRepeatedComments(t *testing.T) {
	const (
		holds    = "// The cache holds only Networks without Calico IPAM.\nvar a int\n\n"
		feeds    = "// Without Calico IPAM only the Networks feed carries anything.\nvar b int\n\n"
		register = "// Register for Networks alone without Calico IPAM.\nvar c int\n\n"
		blocks   = "// Without Calico IPAM there are no blocks to count.\nvar d int\n"
	)
	cases := []repeatCase{
		{
			name: "a caveat reworded in four comments across files",
			files: map[string]string{
				"a.go": "package p\n\n" + holds + feeds,
				"b.go": "package p\n\n" + register + blocks,
			},
			want: true,
		},
		{
			name: "three comments are under the threshold",
			files: map[string]string{
				"a.go": "package p\n\n" + holds + feeds,
				"b.go": "package p\n\n" + register,
			},
		},
		{
			name: "copies in a test file are not counted",
			files: map[string]string{
				"a.go":      "package p\n\n" + holds,
				"a_test.go": "package p\n\n" + feeds + register + blocks,
			},
		},
	}
	opts := options{
		newFiles: map[string]bool{},
		year:     2026,
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			dir := t.TempDir()
			for name, src := range tc.files {
				if err := os.WriteFile(filepath.Join(dir, name), []byte(src), 0o600); err != nil {
					t.Fatal(err)
				}
			}
			findings, err := lintFiles([]string{filepath.Join(dir, "a.go")}, opts)
			if err != nil {
				t.Fatal(err)
			}
			got := slices.ContainsFunc(findings, func(f Finding) bool { return f.Rule == "comment.repeated" })
			if got != tc.want {
				t.Fatalf("want comment.repeated %v, got %v", tc.want, findings)
			}
		})
	}
}

func TestSelfClean(t *testing.T) {
	files := []string{
		"comments.go",
		"context.go",
		"flow.go",
		"imports.go",
		"main.go",
		"naming.go",
		"repeats.go",
		"rules.go",
		"wrap.go",
	}
	opts := options{
		newFiles: map[string]bool{},
		year:     2026,
	}
	findings, err := lintFiles(files, opts)
	if err != nil {
		t.Fatal(err)
	}
	for _, f := range findings {
		t.Errorf("%s:%d: [%s] %s", f.File, f.Line, f.Rule, f.Message)
	}
}
