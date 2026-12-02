package main

import (
	"go/ast"
	"slices"
	"strconv"
	"strings"
)

const (
	importStd = iota
	importThirdParty
	importInternal
)

var importGroupNames = []string{
	"stdlib",
	"third-party",
	"internal",
}

func (c *fileContext) importCategory(path string) int {
	first, _, _ := strings.Cut(path, "/")
	if !strings.Contains(first, ".") {
		return importStd
	}
	prefixes := slices.Clone(c.internal)
	if c.modulePath != "" {
		prefixes = append(prefixes, c.modulePath)
	}
	for _, prefix := range prefixes {
		if path == prefix || strings.HasPrefix(path, prefix+"/") {
			return importInternal
		}
	}
	return importThirdParty
}

func (c *fileContext) checkImports(gd *ast.GenDecl) {
	var groups [][]*ast.ImportSpec
	prevEnd := -1
	for _, spec := range gd.Specs {
		importSpec, ok := spec.(*ast.ImportSpec)
		if !ok {
			continue
		}
		path, err := strconv.Unquote(importSpec.Path.Value)
		if err != nil || path == "C" {
			continue
		}
		c.checkImportName(importSpec, path)
		start := c.lineOf(importSpec.Pos())
		if importSpec.Doc != nil {
			start = c.lineOf(importSpec.Doc.Pos())
		}
		if prevEnd < 0 || start > prevEnd+1 {
			groups = append(groups, nil)
		}
		groups[len(groups)-1] = append(groups[len(groups)-1], importSpec)
		prevEnd = c.lineOf(importSpec.End())
	}

	lastCategory := -1
	for _, group := range groups {
		groupCategory := c.importCategory(unquote(group[0].Path.Value))
		for _, is := range group[1:] {
			if category := c.importCategory(unquote(is.Path.Value)); category != groupCategory {
				c.report(is.Pos(), "go.imports", "put "+importGroupNames[category]+" imports in their own group: stdlib, third-party, internal")
				return
			}
		}
		if groupCategory <= lastCategory {
			c.report(group[0].Pos(), "go.imports", "import groups go stdlib, third-party, internal, one group each")
			return
		}
		lastCategory = groupCategory
	}
}

func (c *fileContext) checkImportName(is *ast.ImportSpec, path string) {
	switch path {
	case "github.com/sirupsen/logrus":
		if is.Name != nil && is.Name.Name != "_" {
			c.logrusName = is.Name.Name
			c.report(is.Pos(), "go.logrus-alias", "import logrus unaliased and call logrus. directly")
		}
	case "github.com/onsi/gomega":
		if c.isTest && (is.Name == nil || is.Name.Name != ".") {
			c.report(is.Pos(), "go.gomega-dot", "dot-import gomega in tests")
		}
	}
}

func unquote(s string) string {
	u, err := strconv.Unquote(s)
	if err != nil {
		return s
	}
	return u
}
