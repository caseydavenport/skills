package main

import (
	"fmt"
	"go/ast"
	"go/token"
	"strconv"
	"strings"
	"unicode"
	"unicode/utf8"
)

var logMethods = map[string]bool{
	"Trace":    true,
	"Debug":    true,
	"Info":     true,
	"Print":    true,
	"Warn":     true,
	"Warning":  true,
	"Error":    true,
	"Fatal":    true,
	"Panic":    true,
	"Tracef":   true,
	"Debugf":   true,
	"Infof":    true,
	"Printf":   true,
	"Warnf":    true,
	"Warningf": true,
	"Errorf":   true,
	"Fatalf":   true,
	"Panicf":   true,
}

func (c *fileContext) checkCall(call *ast.CallExpr, parents []ast.Node) {
	logChain := c.isLogChain(call)
	c.checkList(call.Lparen, call.Rparen, exprNodes(call.Args), "call", !logChain)
	if logChain {
		c.checkLogChain(call, parents)
		c.checkLogArgs(call)
	}
	c.checkPtrLiteral(call)

	sel, ok := call.Fun.(*ast.SelectorExpr)
	if !ok {
		return
	}
	pkg, ok := sel.X.(*ast.Ident)
	if !ok {
		return
	}
	switch {
	case pkg.Name == "fmt" && sel.Sel.Name == "Errorf":
		c.checkErrorf(call)
		c.checkErrorString(call)
	case pkg.Name == "errors" && sel.Sel.Name == "New":
		c.checkErrorString(call)
	}
}

func (c *fileContext) isLogChain(call *ast.CallExpr) bool {
	root := chainRoot(call)
	if root == nil {
		return false
	}
	if root.Name == c.logrusName {
		return true
	}
	lower := strings.ToLower(root.Name)
	if lower == "log" && c.logrusName != "log" {
		return false
	}
	return strings.HasPrefix(lower, "log") || strings.HasSuffix(lower, "logger")
}

func (c *fileContext) checkLogArgs(call *ast.CallExpr) {
	sel, ok := call.Fun.(*ast.SelectorExpr)
	if !ok {
		return
	}
	if sel.Sel.Name == "WithField" && len(call.Args) == 2 {
		if key, ok := stringLit(call.Args[0]); ok && (key == "err" || key == "error") {
			c.report(call.Pos(), "go.logrus-witherror", "use WithError(err), not WithField(\"error\", err)")
		}
		return
	}
	if !logMethods[sel.Sel.Name] {
		return
	}
	for _, arg := range call.Args {
		if isErrLike(arg) {
			c.report(arg.Pos(), "go.logrus-witherror", "pass the error through WithError(err), not the message")
			return
		}
	}
}

func (c *fileContext) checkErrorf(call *ast.CallExpr) {
	if len(call.Args) < 2 {
		return
	}
	format, ok := stringLit(call.Args[0])
	if !ok {
		return
	}
	for i, verb := range formatVerbs(format) {
		idx := i + 1
		if idx >= len(call.Args) {
			return
		}
		if (verb == 'v' || verb == 's') && isErrLike(call.Args[idx]) {
			c.report(call.Args[idx].Pos(), "go.errorf-wrap", "wrap errors with %w so errors.Is and errors.As see through them")
		}
	}
}

// formatVerbs returns the verb for each argument a format string consumes, with '*' for a width or precision argument.
func formatVerbs(format string) []byte {
	var verbs []byte
	for i := 0; i < len(format); i++ {
		if format[i] != '%' {
			continue
		}
		i++
		for i < len(format) && strings.IndexByte("+-# 0123456789.*[]", format[i]) >= 0 {
			if format[i] == '*' {
				verbs = append(verbs, '*')
			}
			i++
		}
		if i >= len(format) {
			break
		}
		if format[i] != '%' {
			verbs = append(verbs, format[i])
		}
	}
	return verbs
}

func (c *fileContext) checkErrorString(call *ast.CallExpr) {
	if len(call.Args) == 0 {
		return
	}
	msg, ok := stringLit(call.Args[0])
	if !ok || msg == "" {
		return
	}
	first, size := utf8.DecodeRuneInString(msg)
	second, _ := utf8.DecodeRuneInString(msg[size:])
	if unicode.IsUpper(first) && unicode.IsLower(second) {
		c.report(call.Args[0].Pos(), "go.error-string", "error strings start lowercase")
	}
}

func stringLit(e ast.Expr) (string, bool) {
	lit, ok := e.(*ast.BasicLit)
	if !ok || lit.Kind != token.STRING {
		return "", false
	}
	s, err := strconv.Unquote(lit.Value)
	if err != nil {
		return "", false
	}
	return s, true
}

// checkPtrLiteral flags an immediately called func() *T { v := x; return &v }().
func (c *fileContext) checkPtrLiteral(call *ast.CallExpr) {
	lit, ok := call.Fun.(*ast.FuncLit)
	if !ok || len(call.Args) != 0 || len(lit.Body.List) != 2 {
		return
	}
	assign, ok := lit.Body.List[0].(*ast.AssignStmt)
	if !ok || len(assign.Lhs) != 1 {
		return
	}
	name := identName(assign.Lhs[0])
	if returnsAddressOf(lit.Body.List[1], name) {
		c.report(call.Pos(), "go.ptr-helper", "use ptr.To from k8s.io/utils/ptr")
	}
}

func returnsAddressOf(stmt ast.Stmt, name string) bool {
	ret, ok := stmt.(*ast.ReturnStmt)
	if !ok || len(ret.Results) != 1 {
		return false
	}
	addr, ok := ret.Results[0].(*ast.UnaryExpr)
	if !ok || addr.Op != token.AND {
		return false
	}
	ident, ok := addr.X.(*ast.Ident)
	return ok && ident.Name == name
}

func (c *fileContext) checkFuncDecl(fn *ast.FuncDecl) {
	c.checkFuncType(fn.Type)
	if !c.isTest || !isTestEntryPoint(fn.Name.Name) {
		c.checkDocName(fn.Name.Name, fn.Doc, false)
	}
	if !c.isTest && fn.Doc == nil {
		c.checkDocMissing(fn)
	}
	c.checkReceiver(fn)
	if fn.Body == nil {
		return
	}
	if len(fn.Body.List) > 0 && c.lineOf(fn.Body.Lbrace) == c.lineOf(fn.Body.Rbrace) {
		c.report(fn.Pos(), "go.one-line-func", "expand the function body onto its own lines")
	}
	c.checkPtrHelper(fn)
}

// checkDocMissing reports an exported function or method with no doc comment.
func (c *fileContext) checkDocMissing(fn *ast.FuncDecl) {
	if ast.IsExported(fn.Name.Name) {
		c.report(fn.Pos(), "go.doc-missing", fmt.Sprintf("exported %s needs a doc comment", fn.Name.Name))
	}
}

func isTestEntryPoint(name string) bool {
	for _, prefix := range []string{"Test", "Benchmark", "Fuzz", "Example"} {
		if strings.HasPrefix(name, prefix) {
			return true
		}
	}
	return false
}

func (c *fileContext) checkFuncType(ft *ast.FuncType) {
	if ft.Params != nil && ft.Params.Opening.IsValid() {
		c.checkList(ft.Params.Opening, ft.Params.Closing, fieldNodes(ft.Params), "signature", true)
	}
	if ft.Results == nil {
		return
	}
	for _, field := range ft.Results.List {
		if len(field.Names) > 0 {
			c.report(field.Pos(), "go.named-return", "don't use named returns")
			return
		}
	}
}

func (c *fileContext) checkPtrHelper(fn *ast.FuncDecl) {
	if fn.Recv != nil || fn.Type.Params.NumFields() != 1 || fn.Type.Results.NumFields() != 1 || len(fn.Body.List) != 1 {
		return
	}
	param := fn.Type.Params.List[0]
	if len(param.Names) != 1 {
		return
	}
	if _, ok := fn.Type.Results.List[0].Type.(*ast.StarExpr); !ok {
		return
	}
	if returnsAddressOf(fn.Body.List[0], param.Names[0].Name) {
		c.report(fn.Pos(), "go.ptr-helper", "use ptr.To from k8s.io/utils/ptr instead of a pointer helper")
	}
}

func (c *fileContext) checkReceiver(fn *ast.FuncDecl) {
	if fn.Recv == nil || len(fn.Recv.List) == 0 || len(fn.Recv.List[0].Names) == 0 {
		return
	}
	name := fn.Recv.List[0].Names[0].Name
	if name == "_" {
		return
	}
	if name == "self" || name == "this" || (len(name) > 2 && name != "idx") {
		c.report(fn.Recv.Pos(), "go.receiver", fmt.Sprintf("receiver %q: use a single letter matching the type", name))
		return
	}
	typeName := identName(fn.Recv.List[0].Type)
	if want, ok := c.receivers[typeName]; ok && want != name {
		c.report(fn.Recv.Pos(), "go.receiver", fmt.Sprintf("receiver for %s is %q in the rest of the package", typeName, want))
	}
}

func (c *fileContext) checkGenDecl(gd *ast.GenDecl) {
	switch gd.Tok {
	case token.IMPORT:
		c.checkImports(gd)
	case token.TYPE:
		for _, spec := range gd.Specs {
			ts, ok := spec.(*ast.TypeSpec)
			if !ok {
				continue
			}
			doc := ts.Doc
			if doc == nil && len(gd.Specs) == 1 {
				doc = gd.Doc
			}
			if doc == nil && !c.isTest && ast.IsExported(ts.Name.Name) {
				c.report(ts.Pos(), "go.doc-missing", fmt.Sprintf("exported %s needs a doc comment", ts.Name.Name))
			}
			c.checkDocName(ts.Name.Name, doc, true)
		}
	}
}

func (c *fileContext) checkDocName(name string, doc *ast.CommentGroup, isType bool) {
	if doc == nil || !ast.IsExported(name) {
		return
	}
	var first []string
	for line := range strings.SplitSeq(doc.Text(), "\n") {
		line = strings.TrimSpace(line)
		if line == "" || strings.HasPrefix(line, "+") {
			continue
		}
		first = strings.Fields(line)
		break
	}
	if len(first) == 0 || first[0] == name || first[0] == "Deprecated:" {
		return
	}
	if isType && len(first) > 1 && first[1] == name && (first[0] == "A" || first[0] == "An" || first[0] == "The") {
		return
	}
	c.report(doc.Pos(), "go.doc-name", fmt.Sprintf("doc comment should start with %q", name))
}

func (c *fileContext) checkCompositeLit(lit *ast.CompositeLit) {
	if _, ok := lit.Type.(*ast.MapType); ok && len(lit.Elts) > 1 && c.lineOf(lit.Lbrace) == c.lineOf(lit.Rbrace) {
		c.report(lit.Lbrace, "go.map-split", "map literals with more than one entry go one entry per line")
	}
	for i := 0; i+1 < len(lit.Elts); i++ {
		elt := lit.Elts[i]
		if c.multiline(elt) && c.lineOf(elt.End()) == c.lineOf(lit.Elts[i+1].Pos()) {
			c.report(lit.Elts[i+1].Pos(), "go.elem-same-line", "start each element on its own line; never `}, {`")
		}
	}
}

func (c *fileContext) checkStructType(st *ast.StructType, parents []ast.Node) {
	if len(st.Fields.List) > 0 && len(parents) > 0 {
		if _, ok := parents[len(parents)-1].(*ast.TypeSpec); !ok {
			c.report(st.Pos(), "go.anon-struct", "declare a named type at package level instead of an inline struct")
		}
	}
	seenNamed := false
	for _, field := range st.Fields.List {
		if len(field.Names) > 1 {
			c.report(field.Pos(), "go.multi-field", "one field per line")
		}
		if len(field.Names) == 0 && seenNamed {
			c.report(field.Pos(), "go.embedded-first", "embedded fields go at the top of the struct")
		}
		if len(field.Names) > 0 {
			seenNamed = true
		}
	}
}

func (c *fileContext) checkInterfaceType(it *ast.InterfaceType, parents []ast.Node) {
	if len(it.Methods.List) == 0 || len(parents) == 0 {
		return
	}
	if _, ok := parents[len(parents)-1].(*ast.TypeSpec); !ok {
		c.report(it.Pos(), "go.anon-interface", "declare a named interface type instead of an inline interface")
	}
}

func (c *fileContext) checkTypeAssert(ta *ast.TypeAssertExpr, parents []ast.Node) {
	if ta.Type == nil {
		return
	}
	i := len(parents) - 1
	for i >= 0 {
		if _, ok := parents[i].(*ast.ParenExpr); !ok {
			break
		}
		i--
	}
	if i >= 0 {
		switch p := parents[i].(type) {
		case *ast.AssignStmt:
			if len(p.Lhs) == 2 && len(p.Rhs) == 1 {
				return
			}
		case *ast.ValueSpec:
			if len(p.Names) == 2 && len(p.Values) == 1 {
				return
			}
		}
	}
	c.report(ta.Pos(), "go.type-assert", "use the two-value form, v, ok := x.(T)")
}

func (c *fileContext) checkLoopVarCopy(as *ast.AssignStmt, parents []ast.Node) {
	if as.Tok != token.DEFINE || len(as.Lhs) != len(as.Rhs) {
		return
	}
	loopVars := enclosingLoopVars(parents)
	for i, lhs := range as.Lhs {
		l, ok := lhs.(*ast.Ident)
		if !ok {
			continue
		}
		r, ok := as.Rhs[i].(*ast.Ident)
		if ok && l.Name == r.Name && loopVars[l.Name] {
			c.report(as.Pos(), "go.loopvar-copy", "loop variables are per-iteration since Go 1.22; drop the copy")
			return
		}
	}
}

func enclosingLoopVars(parents []ast.Node) map[string]bool {
	vars := map[string]bool{}
	for _, p := range parents {
		switch loop := p.(type) {
		case *ast.RangeStmt:
			vars[identName(loop.Key)] = true
			if loop.Value != nil {
				vars[identName(loop.Value)] = true
			}
		case *ast.ForStmt:
			if init, ok := loop.Init.(*ast.AssignStmt); ok {
				for _, lhs := range init.Lhs {
					vars[identName(lhs)] = true
				}
			}
		}
	}
	delete(vars, "")
	delete(vars, "_")
	return vars
}

func (c *fileContext) checkVarDecl(ds *ast.DeclStmt) {
	gd, ok := ds.Decl.(*ast.GenDecl)
	if !ok || gd.Tok != token.VAR {
		return
	}
	for _, spec := range gd.Specs {
		vs, ok := spec.(*ast.ValueSpec)
		if ok && vs.Type == nil && len(vs.Values) > 0 {
			c.report(vs.Pos(), "go.var-define", "use := for a local with an initializer")
		}
	}
}

func (c *fileContext) checkErrorCompare(be *ast.BinaryExpr) {
	if be.Op != token.EQL && be.Op != token.NEQ {
		return
	}
	if (isErrLike(be.X) && isSentinel(be.Y)) || (isErrLike(be.Y) && isSentinel(be.X)) {
		c.report(be.Pos(), "go.error-compare", "compare errors with errors.Is")
	}
}

func isSentinel(e ast.Expr) bool {
	name := identName(e)
	if name == "EOF" {
		return true
	}
	if len(name) < 4 || !strings.HasPrefix(name, "Err") {
		return false
	}
	r, _ := utf8.DecodeRuneInString(name[3:])
	return unicode.IsUpper(r)
}
