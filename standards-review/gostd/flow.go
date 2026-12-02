package main

import (
	"go/ast"
	"go/token"
	"regexp"
	"strings"
)

var suiteHooks = map[string]bool{
	"BeforeSuite":             true,
	"AfterSuite":              true,
	"SynchronizedBeforeSuite": true,
	"SynchronizedAfterSuite":  true,
}

var celEmptyString = regexp.MustCompile(`[!=]=\s*''`)

// checkSuccessReturn flags a function body that returns early on err == nil and handles the error after.
func (c *fileContext) checkSuccessReturn(block *ast.BlockStmt, parents []ast.Node) {
	if len(parents) == 0 {
		return
	}
	switch parents[len(parents)-1].(type) {
	case *ast.FuncDecl, *ast.FuncLit:
	default:
		return
	}
	for i, stmt := range block.List[:max(len(block.List)-1, 0)] {
		ifStmt, ok := stmt.(*ast.IfStmt)
		if !ok || ifStmt.Else != nil || len(ifStmt.Body.List) == 0 || !isErrNilCheck(ifStmt.Cond) {
			continue
		}
		ret, ok := ifStmt.Body.List[len(ifStmt.Body.List)-1].(*ast.ReturnStmt)
		if ok && isSuccessReturn(ret) && i+1 < len(block.List) {
			c.report(ifStmt.Pos(), "go.success-return-first", "invert to if err != nil: the if holds the error path and success falls through")
		}
	}
}

// isSuccessReturn reports a bare return or one ending in nil; err == nil can also mean failure ("still exists").
func isSuccessReturn(ret *ast.ReturnStmt) bool {
	if len(ret.Results) == 0 {
		return true
	}
	last, ok := ret.Results[len(ret.Results)-1].(*ast.Ident)
	return ok && last.Name == "nil"
}

func isErrNilCheck(cond ast.Expr) bool {
	be, ok := cond.(*ast.BinaryExpr)
	if !ok || be.Op != token.EQL {
		return false
	}
	nilIdent, ok := be.Y.(*ast.Ident)
	return ok && nilIdent.Name == "nil" && isErrLike(be.X)
}

// checkRangeAlias flags a range body that opens by copying the range variable into a new name.
func (c *fileContext) checkRangeAlias(rs *ast.RangeStmt) {
	if rs.Tok != token.DEFINE || len(rs.Body.List) == 0 {
		return
	}
	assign, ok := rs.Body.List[0].(*ast.AssignStmt)
	if !ok || assign.Tok != token.DEFINE || len(assign.Lhs) != 1 || len(assign.Rhs) != 1 {
		return
	}
	rhs, ok := assign.Rhs[0].(*ast.Ident)
	if !ok {
		return
	}
	lhs, ok := assign.Lhs[0].(*ast.Ident)
	if !ok || lhs.Name == rhs.Name || (rhs.Name != identName(rs.Key) && rhs.Name != identName(rs.Value)) {
		return
	}
	for _, stmt := range rs.Body.List[1:] {
		used := false
		ast.Inspect(stmt, func(n ast.Node) bool {
			if ident, ok := n.(*ast.Ident); ok && ident.Name == rhs.Name {
				used = true
			}
			return !used
		})
		if used {
			return
		}
	}
	c.report(assign.Pos(), "go.loopvar-copy", "loop variables are per-iteration since Go 1.22; use the range variable directly")
}

// checkSuiteHook flags a ginkgo suite hook inside a container, which ginkgo v2 rejects at runtime.
func (c *fileContext) checkSuiteHook(call *ast.CallExpr, parents []ast.Node) {
	if !c.isTest || !suiteHooks[identName(call.Fun)] {
		return
	}
	for _, p := range parents {
		if _, ok := p.(*ast.FuncLit); ok {
			c.report(call.Pos(), "go.ginkgo-suite-hook", "ginkgo v2 only allows suite hooks at the top level: var _ = BeforeSuite(...)")
			return
		}
	}
}

func (c *fileContext) checkCELComment(text string, pos token.Pos) {
	if strings.Contains(text, "+kubebuilder:validation:XValidation") && celEmptyString.MatchString(text) {
		c.report(pos, "comment.cel-empty-string", "compare with size(self.x) == 0, not ''; goimports rewrites the single quotes")
	}
}
