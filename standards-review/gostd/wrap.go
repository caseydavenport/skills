package main

import (
	"fmt"
	"go/ast"
	"go/token"
	"os"
	"regexp"
	"strings"
)

const maxLine = 180

type listShape int

const (
	shapeOneLine listShape = iota

	// Breaks only inside an argument, as in t.Run("x", func() {...}).
	shapeHug

	// One item per line, closing bracket on its own line.
	shapeExpanded

	// First item on the opening line, the rest one per line.
	shapeFirstThenExpanded

	shapeHalfSplit
)

func (c *fileContext) shape(open, closing token.Pos, items []ast.Node) listShape {
	openLine := c.lineOf(open)
	closeLine := c.lineOf(closing)
	if openLine == closeLine {
		return shapeOneLine
	}
	if c.isHug(openLine, closeLine, items) {
		return shapeHug
	}
	if c.isExpanded(openLine, closeLine, items) {
		return shapeExpanded
	}
	first := items[0]
	if c.lineOf(first.Pos()) == openLine && !c.multiline(first) && len(items) > 1 && c.isExpanded(openLine, closeLine, items[1:]) {
		return shapeFirstThenExpanded
	}
	return shapeHalfSplit
}

func (c *fileContext) isHug(openLine, closeLine int, items []ast.Node) bool {
	if c.lineOf(items[0].Pos()) != openLine || c.lineOf(items[len(items)-1].End()) != closeLine {
		return false
	}
	for i := 1; i < len(items); i++ {
		if c.lineOf(items[i].Pos()) != c.lineOf(items[i-1].End()) {
			return false
		}
	}
	return true
}

func (c *fileContext) isExpanded(openLine, closeLine int, items []ast.Node) bool {
	prevEnd := openLine
	for _, item := range items {
		if c.lineOf(item.Pos()) <= prevEnd {
			return false
		}
		prevEnd = c.lineOf(item.End())
	}
	return closeLine > prevEnd
}

func (c *fileContext) checkList(open, closing token.Pos, items []ast.Node, what string, allowJoin bool) {
	if len(items) == 0 {
		return
	}
	s := c.shape(open, closing, items)

	// The append(x, exception is for calls; signatures always break after the paren.
	if s == shapeFirstThenExpanded && what == "signature" {
		s = shapeHalfSplit
	}
	if s == shapeOneLine || s == shapeHug {
		return
	}
	if allowJoin && c.joinable(open, closing, items) {
		if w := c.joinedWidth(open, closing); w <= maxLine {
			c.report(open, "go.fits-one-line", fmt.Sprintf("%s fits on one line (%d chars), so don't split it", what, w))
			return
		}
	}
	if s == shapeHalfSplit {
		c.report(open, "go.half-split", fmt.Sprintf("%s wraps with items sharing a line: keep it on one line, or one item per line with the closing paren on its own line", what))
	}
}

func (c *fileContext) joinable(open, closing token.Pos, items []ast.Node) bool {
	for _, item := range items {
		if c.multiline(item) {
			return false
		}
	}
	return !c.hasComment(open, closing)
}

// joinedWidth is the width of the source from the start of open's line to the end of closing's line, joined onto one line.
func (c *fileContext) joinedWidth(open, closing token.Pos) int {
	startLine := c.lineText(c.lineOf(open))
	endLine := c.lineText(c.lineOf(closing))
	prefix := startLine[:c.colOf(open)]
	suffix := endLine[c.colOf(closing)-1:]
	inner := strings.TrimSuffix(joinPieces(string(c.src[c.offset(open)+1:c.offset(closing)])), ",")

	// Tabs count four wide here, so the rule only suggests joins that clearly fit.
	return width(prefix, 4) + width(inner, 4) + width(suffix, 4)
}

func joinPieces(text string) string {
	var builder strings.Builder
	prev := ""
	for raw := range strings.SplitSeq(text, "\n") {
		piece := strings.TrimSpace(raw)
		if piece == "" {
			continue
		}
		if prev != "" {
			if strings.HasSuffix(prev, ",") && startsWithCloser(piece) {
				s := builder.String()
				builder.Reset()
				builder.WriteString(s[:len(s)-1])
			}
			if !endsWithOpener(prev) && !startsWithCloser(piece) && !strings.HasSuffix(prev, ".") && !strings.HasPrefix(piece, ".") {
				builder.WriteString(" ")
			}
		}
		builder.WriteString(piece)
		prev = piece
	}
	return builder.String()
}

func endsWithOpener(s string) bool {
	return strings.HasSuffix(s, "(") || strings.HasSuffix(s, "[") || strings.HasSuffix(s, "{")
}

func startsWithCloser(s string) bool {
	return strings.HasPrefix(s, ")") || strings.HasPrefix(s, "]") || strings.HasPrefix(s, "}")
}

func exprNodes(exprs []ast.Expr) []ast.Node {
	nodes := make([]ast.Node, 0, len(exprs))
	for _, e := range exprs {
		nodes = append(nodes, e)
	}
	return nodes
}

func fieldNodes(fields *ast.FieldList) []ast.Node {
	if fields == nil {
		return nil
	}
	nodes := make([]ast.Node, 0, len(fields.List))
	for _, f := range fields.List {
		nodes = append(nodes, f)
	}
	return nodes
}

// checkLogChain flags a logrus chain split across lines that fits on one.
func (c *fileContext) checkLogChain(call *ast.CallExpr, parents []ast.Node) {
	if len(parents) > 0 {
		if _, ok := parents[len(parents)-1].(*ast.SelectorExpr); ok {
			return
		}
	}
	if !c.isLogChain(call) || !c.multiline(call) || c.hasComment(call.Pos(), call.End()) {
		return
	}
	blocked := false
	ast.Inspect(call, func(n ast.Node) bool {
		switch n.(type) {
		case *ast.CompositeLit, *ast.FuncLit, *ast.BasicLit:
			if c.multiline(n) {
				blocked = true
			}
		}
		return !blocked
	})
	if blocked {
		return
	}
	prefix := c.lineText(c.lineOf(call.Pos()))[:c.colOf(call.Pos())-1]
	suffix := c.lineText(c.lineOf(call.End()))[c.colOf(call.End())-1:]
	joined := joinPieces(string(c.src[c.offset(call.Pos()):c.offset(call.End())]))
	if w := width(prefix, 4) + width(joined, 4) + width(suffix, 4); w <= maxLine {
		c.report(call.Pos(), "go.fits-one-line", fmt.Sprintf("log call fits on one line (%d chars), so don't split it", w))
	}
}

var (
	longString = regexp.MustCompile("\"[^\"]{80,}\"|`[^`]{80,}`")
	homePath   = personalHome()
)

// personalHome returns the home directory of whoever runs the linter, so the
// home-path check flags their own paths without naming anyone. It returns ""
// when the home is unknown or the filesystem root, which turns the check off.
func personalHome() string {
	home, err := os.UserHomeDir()
	if err != nil || home == "/" {
		return ""
	}
	return home
}

func (c *fileContext) checkLines() {
	for i, line := range c.lines {
		if homePath != "" && strings.Contains(line, homePath) {
			c.reportLine(i+1, "code.home-path", "no personal home-directory paths in checked-in code; mark a personal follow-up TODO: <YOUR NAME>: instead")
		}
		trimmed := strings.TrimSpace(line)
		if strings.HasPrefix(trimmed, "//") || longString.MatchString(line) {
			continue
		}

		// Tabs count one wide, matching lll, so only clear overruns fire.
		if w := width(line, 1); w > maxLine {
			c.reportLine(i+1, "go.line-length", fmt.Sprintf("line is %d chars; past %d, fully expand one item per line", w, maxLine))
		}
	}
}
