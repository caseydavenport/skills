package main

import (
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
)

var (
	separatorComment = regexp.MustCompile(`^\s*[-=*#~_/+]{3,}|[\x{2500}-\x{257F}]`)
	changeWords      = regexp.MustCompile(`(?i)\b(now|no longer|used to)\b`)
	todoWord         = regexp.MustCompile(`\bTODO\b`)
	todoTicket       = regexp.MustCompile(`\bTODO\([A-Z][A-Z0-9]+-\d+\):|\bTODO: [A-Z]+:`)
	commentDash      = regexp.MustCompile(`[—–]|\s--\s`)
	copyrightLine    = regexp.MustCompile(`Copyright \(c\) (\d{4})(?:\s*-\s*(\d{4}))?,? Tigera`)
)

// Preceding words that mark purpose phrasing, as in "is used for", rather than history.
var usedToPurpose = map[string]bool{
	"is":    true,
	"are":   true,
	"be":    true,
	"been":  true,
	"being": true,
	"was":   true,
	"were":  true,
	"get":   true,
	"gets":  true,
	"got":   true,
}

func (c *fileContext) checkComments() {
	for _, group := range c.file.Comments {
		for _, comment := range group.List {
			if !strings.HasPrefix(comment.Text, "//") || strings.HasPrefix(comment.Text, "//go:") || strings.HasPrefix(comment.Text, "//nolint") {
				continue
			}
			body := strings.TrimPrefix(comment.Text, "//")
			c.checkCELComment(body, comment.Pos())
			if separatorComment.MatchString(body) {
				c.report(comment.Pos(), "comment.separator", "no decorative separator comments; a blank line is enough")
				continue
			}
			if word := historyWord(body); word != "" {
				c.report(comment.Pos(), "comment.change-words", fmt.Sprintf("%q describes the change, not the code; say what the code does today", word))
			}
			if todoWord.MatchString(body) && !todoTicket.MatchString(body) {
				c.report(comment.Pos(), "comment.todo", "TODOs reference a ticket, TODO(PROJ-123):")
			}
			if commentDash.MatchString(body) {
				c.report(comment.Pos(), "comment.dash", "no emdashes or ' -- '; use a hyphen, comma, or parentheses")
			}
		}
	}
}

func historyWord(body string) string {
	for _, m := range changeWords.FindAllStringIndex(body, -1) {
		word := strings.ToLower(body[m[0]:m[1]])
		before := body[:m[0]]
		after := body[m[1]:]
		switch word {
		case "now":
			if strings.HasSuffix(before, ".") || strings.HasPrefix(after, "(") {
				continue
			}
		case "used to":
			fields := strings.Fields(before)
			if len(fields) > 0 && usedToPurpose[strings.ToLower(fields[len(fields)-1])] {
				continue
			}
		}
		return word
	}
	return ""
}

func (c *fileContext) checkCopyright() {
	for _, group := range c.file.Comments {
		if group.Pos() > c.file.Package {
			break
		}
		for _, comment := range group.List {
			m := copyrightLine.FindStringSubmatch(comment.Text)
			if m == nil {
				continue
			}
			end := m[1]
			if m[2] != "" {
				end = m[2]
			}
			if endYear, err := strconv.Atoi(end); err == nil && endYear != c.year {
				c.reportFile(c.lineOf(comment.Pos()), "copyright", fmt.Sprintf("modified file: update the copyright end year to %d", c.year))
			}
			return
		}
	}
	if c.isNew && siblingHasTigeraHeader(c.path) {
		c.reportFile(1, "copyright", fmt.Sprintf("new file needs the header \"// Copyright (c) %d Tigera, Inc. All rights reserved.\"", c.year))
	}
}

func siblingHasTigeraHeader(path string) bool {
	matches, err := filepath.Glob(filepath.Join(filepath.Dir(path), "*.go"))
	if err != nil {
		return false
	}
	for _, sibling := range matches {
		if sibling == path {
			continue
		}
		data, err := os.ReadFile(sibling)
		if err != nil {
			continue
		}
		head := data[:min(len(data), 400)]
		if copyrightLine.Match(head) {
			return true
		}
	}
	return false
}
