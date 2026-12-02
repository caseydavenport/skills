package main

import (
	"go/ast"
	"go/token"
	"strings"
)

// Finding is one rule violation at a file line.
type Finding struct {
	File    string `json:"file"`
	Line    int    `json:"line"`
	Rule    string `json:"rule"`
	Message string `json:"message"`

	// FileLevel findings apply whenever the file changes, not only on touched lines.
	FileLevel bool `json:"file_level,omitempty"`
}

type fileContext struct {
	fset       *token.FileSet
	file       *ast.File
	path       string
	src        []byte
	lines      []string
	isTest     bool
	isNew      bool
	year       int
	modulePath string
	internal   []string
	logrusName string

	// Dominant receiver name per type across the package.
	receivers map[string]string

	// Phrases of every comment in the package, nil when the package wasn't indexed.
	phraseSites phraseSites

	findings []Finding
}

func (c *fileContext) lineOf(pos token.Pos) int {
	return c.fset.Position(pos).Line
}

func (c *fileContext) colOf(pos token.Pos) int {
	return c.fset.Position(pos).Column
}

func (c *fileContext) offset(pos token.Pos) int {
	return c.fset.Position(pos).Offset
}

func (c *fileContext) lineText(line int) string {
	if line < 1 || line > len(c.lines) {
		return ""
	}
	return c.lines[line-1]
}

func (c *fileContext) report(pos token.Pos, rule, msg string) {
	c.reportLine(c.lineOf(pos), rule, msg)
}

func (c *fileContext) reportLine(line int, rule, msg string) {
	c.findings = append(c.findings, Finding{
		File:    c.path,
		Line:    line,
		Rule:    rule,
		Message: msg,
	})
}

func (c *fileContext) reportFile(line int, rule, msg string) {
	c.findings = append(c.findings, Finding{
		File:      c.path,
		Line:      line,
		Rule:      rule,
		Message:   msg,
		FileLevel: true,
	})
}

func (c *fileContext) multiline(n ast.Node) bool {
	return c.lineOf(n.Pos()) != c.lineOf(n.End())
}

func (c *fileContext) hasComment(from, to token.Pos) bool {
	for _, group := range c.file.Comments {
		if group.Pos() > from && group.End() < to {
			return true
		}
	}
	return false
}

func (c *fileContext) run() {
	var stack []ast.Node
	ast.Inspect(c.file, func(n ast.Node) bool {
		if n == nil {
			stack = stack[:len(stack)-1]
			return true
		}
		c.visit(n, stack)
		stack = append(stack, n)
		return true
	})
	c.checkComments()
	c.checkRepeatedComments()
	c.checkLines()
	c.checkCopyright()
}

func (c *fileContext) visit(n ast.Node, parents []ast.Node) {
	c.checkDeclaredNames(n)
	c.checkShortNames(n, parents)
	switch node := n.(type) {
	case *ast.CallExpr:
		c.checkCall(node, parents)
		c.checkSuiteHook(node, parents)
	case *ast.BlockStmt:
		c.checkSuccessReturn(node, parents)
	case *ast.RangeStmt:
		c.checkRangeAlias(node)
	case *ast.FuncDecl:
		c.checkFuncDecl(node)
	case *ast.FuncLit:
		c.checkFuncType(node.Type)
	case *ast.GenDecl:
		c.checkGenDecl(node)
	case *ast.CompositeLit:
		c.checkCompositeLit(node)
	case *ast.StructType:
		c.checkStructType(node, parents)
	case *ast.InterfaceType:
		c.checkInterfaceType(node, parents)
	case *ast.TypeAssertExpr:
		c.checkTypeAssert(node, parents)
	case *ast.AssignStmt:
		c.checkLoopVarCopy(node, parents)
	case *ast.DeclStmt:
		c.checkVarDecl(node)
	case *ast.BinaryExpr:
		c.checkErrorCompare(node)
	}
}

// width counts runes, with each tab worth tab columns.
func width(s string, tab int) int {
	n := 0
	for _, r := range s {
		if r == '\t' {
			n += tab
		} else {
			n++
		}
	}
	return n
}

func identName(e ast.Expr) string {
	switch x := e.(type) {
	case *ast.Ident:
		return x.Name
	case *ast.SelectorExpr:
		return x.Sel.Name
	case *ast.StarExpr:
		return identName(x.X)
	case *ast.IndexExpr:
		return identName(x.X)
	case *ast.IndexListExpr:
		return identName(x.X)
	}
	return ""
}

// chainRoot walks a call or selector chain down to its leftmost identifier.
func chainRoot(e ast.Expr) *ast.Ident {
	for {
		switch x := e.(type) {
		case *ast.Ident:
			return x
		case *ast.SelectorExpr:
			e = x.X
		case *ast.CallExpr:
			e = x.Fun
		case *ast.ParenExpr:
			e = x.X
		default:
			return nil
		}
	}
}

func isErrLike(e ast.Expr) bool {
	switch x := e.(type) {
	case *ast.Ident:
		return errName(x.Name)
	case *ast.SelectorExpr:
		return errName(x.Sel.Name)
	case *ast.CallExpr:
		sel, ok := x.Fun.(*ast.SelectorExpr)
		return ok && sel.Sel.Name == "Error" && len(x.Args) == 0 && isErrLike(sel.X)
	}
	return false
}

func errName(name string) bool {
	if name == "Stderr" {
		return false
	}
	return name == "err" || strings.HasSuffix(name, "Err") || (len(name) > 3 && strings.HasSuffix(name, "err"))
}
