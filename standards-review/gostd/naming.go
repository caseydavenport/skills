package main

import (
	"fmt"
	"go/ast"
	"go/token"
	"strings"
	"unicode"
)

// maxShortNameSpan is how many lines a 1-2 letter local may live before it needs a real name.
const maxShortNameSpan = 15

var initialisms = map[string]bool{
	"ACL":   true,
	"API":   true,
	"ASCII": true,
	"BGP":   true,
	"BPF":   true,
	"CIDR":  true,
	"CNI":   true,
	"CPU":   true,
	"CRD":   true,
	"CSS":   true,
	"DNS":   true,
	"EOF":   true,
	"GUID":  true,
	"HTML":  true,
	"HTTP":  true,
	"HTTPS": true,
	"ID":    true,
	"IP":    true,
	"IPAM":  true,
	"JSON":  true,
	"MTU":   true,
	"NAT":   true,
	"QPS":   true,
	"RAM":   true,
	"RBAC":  true,
	"RPC":   true,
	"SQL":   true,
	"SSH":   true,
	"TCP":   true,
	"TLS":   true,
	"TTL":   true,
	"UDP":   true,
	"UI":    true,
	"UID":   true,
	"URI":   true,
	"URL":   true,
	"UUID":  true,
	"VM":    true,
	"VXLAN": true,
	"XML":   true,
	"YAML":  true,
}

// Short names conventional enough to carry any span.
var shortNameExempt = map[string]bool{
	"_":  true,
	"ok": true,
	"id": true,
	"wg": true,
	"mu": true,
}

// checkName flags underscores and miscased initialisms in a name this file declares.
func (c *fileContext) checkName(ident *ast.Ident) {
	name := ident.Name
	if name == "_" || (c.isTest && isTestEntryPoint(name)) {
		return
	}
	if strings.Contains(strings.Trim(name, "_"), "_") {
		c.report(ident.Pos(), "go.naming", fmt.Sprintf("%q: use MixedCaps, not underscores", name))
		return
	}
	if want := fixInitialisms(name); want != name {
		c.report(ident.Pos(), "go.naming", fmt.Sprintf("%q should be %q", name, want))
	}
}

// fixInitialisms returns name with every initialism word in consistent case.
func fixInitialisms(name string) string {
	words := splitWords(name)
	for i, word := range words {
		upper := strings.ToUpper(word)
		stem, plural := upper, ""
		if !initialisms[upper] && strings.HasSuffix(upper, "S") && initialisms[upper[:len(upper)-1]] {
			stem, plural = upper[:len(upper)-1], "s"
		}
		if !initialisms[stem] {
			continue
		}

		// A leading initialism in an unexported name stays all lowercase.
		if i == 0 && unicode.IsLower(rune(word[0])) {
			words[i] = strings.ToLower(word)
			continue
		}
		words[i] = stem + plural
	}
	return strings.Join(words, "")
}

// splitWords breaks a MixedCaps name into words, keeping an upper-case run (HTTPServer) and trailing digits together.
func splitWords(name string) []string {
	runes := []rune(name)
	var words []string
	start := 0
	for i := 1; i < len(runes); i++ {
		prev, cur := runes[i-1], runes[i]
		next := rune(0)
		if i+1 < len(runes) {
			next = runes[i+1]
		}
		lowerToUpper := unicode.IsLower(prev) && unicode.IsUpper(cur)
		endOfRun := unicode.IsUpper(prev) && unicode.IsUpper(cur) && unicode.IsLower(next) && !isPluralS(runes, i+1)
		if lowerToUpper || endOfRun || (unicode.IsDigit(prev) && unicode.IsLetter(cur)) {
			words = append(words, string(runes[start:i]))
			start = i
		}
	}
	return append(words, string(runes[start:]))
}

// isPluralS reports whether runes[i] is the s closing a plural initialism, as in IDs or URLs.
func isPluralS(runes []rune, i int) bool {
	if runes[i] != 's' || (i+1 < len(runes) && unicode.IsLower(runes[i+1])) {
		return false
	}
	start := i - 1
	for start > 0 && unicode.IsUpper(runes[start-1]) {
		start--
	}
	return initialisms[string(runes[start:i])]
}

func (c *fileContext) checkDeclaredNames(n ast.Node) {
	switch node := n.(type) {
	case *ast.FuncDecl:
		c.checkName(node.Name)
		c.checkFieldNames(node.Type.Params)
		c.checkFieldNames(node.Type.Results)
	case *ast.TypeSpec:
		c.checkName(node.Name)
		c.checkPlaceholderTypeName(node.Name)
	case *ast.ValueSpec:
		for i, name := range node.Names {
			c.checkName(name)
			if node.Type != nil {
				c.checkCountName(name, node.Type)
			} else if i < len(node.Values) {
				c.checkCountName(name, mapTypeOf(node.Values[i]))
			}
		}
	case *ast.StructType:
		c.checkFieldNames(node.Fields)
	case *ast.AssignStmt:
		if node.Tok == token.DEFINE {
			for i, lhs := range node.Lhs {
				ident, ok := lhs.(*ast.Ident)
				if !ok {
					continue
				}
				c.checkName(ident)
				if len(node.Lhs) == len(node.Rhs) {
					c.checkCountName(ident, mapTypeOf(node.Rhs[i]))
				}
			}
		}
	case *ast.RangeStmt:
		if node.Tok == token.DEFINE {
			for _, e := range []ast.Expr{node.Key, node.Value} {
				if ident, ok := e.(*ast.Ident); ok {
					c.checkName(ident)
				}
			}
		}
	}
}

func (c *fileContext) checkFieldNames(fields *ast.FieldList) {
	if fields == nil {
		return
	}
	for _, field := range fields.List {
		for _, name := range field.Names {
			c.checkName(name)
		}
	}
}

// checkShortNames flags 1-2 letter locals whose declaration and last use are more than maxShortNameSpan lines apart.
func (c *fileContext) checkShortNames(n ast.Node, parents []ast.Node) {
	var idents []*ast.Ident
	switch node := n.(type) {
	case *ast.AssignStmt:
		if node.Tok != token.DEFINE {
			return
		}
		if len(parents) > 0 {
			if _, ok := parents[len(parents)-1].(*ast.TypeSwitchStmt); ok {
				return
			}
		}
		for _, lhs := range node.Lhs {
			if ident, ok := lhs.(*ast.Ident); ok {
				idents = append(idents, ident)
			}
		}
	case *ast.DeclStmt:
		gd, ok := node.Decl.(*ast.GenDecl)
		if !ok || gd.Tok != token.VAR {
			return
		}
		for _, spec := range gd.Specs {
			if vs, ok := spec.(*ast.ValueSpec); ok {
				idents = append(idents, vs.Names...)
			}
		}
	default:
		return
	}
	scope := enclosingScope(parents)
	if scope == nil {
		return
	}
	for _, ident := range idents {
		if len(ident.Name) > 2 || shortNameExempt[ident.Name] {
			continue
		}
		last := c.lastUseLine(scope, ident)
		if span := last - c.lineOf(ident.Pos()); span > maxShortNameSpan {
			c.report(ident.Pos(), "go.short-name", fmt.Sprintf("%q lives %d lines; past %d, give it a descriptive name", ident.Name, span, maxShortNameSpan))
		}
	}
}

// enclosingScope is the node a local declared under parents is visible in.
func enclosingScope(parents []ast.Node) ast.Node {
	if len(parents) == 0 {
		return nil
	}
	switch p := parents[len(parents)-1].(type) {
	case *ast.IfStmt, *ast.SwitchStmt, *ast.ForStmt:
		return p
	}
	for i := len(parents) - 1; i >= 0; i-- {
		switch p := parents[i].(type) {
		case *ast.BlockStmt, *ast.CaseClause, *ast.CommClause:
			return p
		}
	}
	return nil
}

func (c *fileContext) lastUseLine(scope ast.Node, decl *ast.Ident) int {
	last := c.lineOf(decl.Pos())
	ast.Inspect(scope, func(n ast.Node) bool {
		ident, ok := n.(*ast.Ident)
		if ok && ident.Name == decl.Name && ident.Pos() > decl.Pos() {
			last = max(last, c.lineOf(ident.Pos()))
		}
		return true
	})
	return last
}

var countPrefixes = []string{
	"num",
	"count",
	"total",
}

// placeholderSuffixes end type names that say where a value sits rather than what it is.
var placeholderSuffixes = map[string]bool{
	"Entry":   true,
	"Detail":  true,
	"Details": true,
	"Item":    true,
	"Info":    true,
	"Data":    true,
	"Wrapper": true,
}

// checkPlaceholderTypeName flags a type whose last word is a placeholder, like nodeEntry or NodeDetail. A one-word
// name is left alone, since cache.Entry already says what it is within its package.
func (c *fileContext) checkPlaceholderTypeName(ident *ast.Ident) {
	words := splitWords(ident.Name)
	last := words[len(words)-1]
	if len(words) < 2 || !placeholderSuffixes[last] {
		return
	}
	c.report(ident.Pos(), "go.placeholder-type-name", fmt.Sprintf("%q ends in %q, which says nothing about the value; name what it represents", ident.Name, last))
}

// checkCountName flags a map of counts whose name reads as a map of the things counted.
func (c *fileContext) checkCountName(ident *ast.Ident, typ ast.Expr) {
	mt, ok := typ.(*ast.MapType)
	if !ok || !isIntType(mt.Value) {
		return
	}
	lower := strings.ToLower(ident.Name)
	if strings.Contains(lower, "count") {
		return
	}
	for _, prefix := range countPrefixes {
		if strings.HasPrefix(lower, prefix) {
			return
		}
	}
	c.report(ident.Pos(), "go.count-name", fmt.Sprintf("%q holds counts: prefix it with num (num%s), or the values read as the things counted", ident.Name, exportedForm(ident.Name)))
}

// mapTypeOf returns the map type a map literal or make(map...) builds, or nil.
func mapTypeOf(e ast.Expr) ast.Expr {
	switch x := e.(type) {
	case *ast.CompositeLit:
		return x.Type
	case *ast.CallExpr:
		if fn, ok := x.Fun.(*ast.Ident); ok && fn.Name == "make" && len(x.Args) > 0 {
			return x.Args[0]
		}
	}
	return nil
}

func isIntType(e ast.Expr) bool {
	ident, ok := e.(*ast.Ident)
	if !ok {
		return false
	}
	switch ident.Name {
	case "int", "int32", "int64", "uint", "uint32", "uint64":
		return true
	}
	return false
}

func exportedForm(name string) string {
	if name == "" {
		return name
	}
	return strings.ToUpper(name[:1]) + name[1:]
}
