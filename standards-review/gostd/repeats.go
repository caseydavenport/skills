package main

import (
	"fmt"
	"go/ast"
	"go/parser"
	"go/token"
	"path/filepath"
	"strings"
	"unicode"
)

const (
	// phraseLength is how many consecutive words make a phrase. A caveat like "without Calico IPAM" survives the
	// rewording that hides a copied sentence, so short phrases catch it where long ones don't.
	phraseLength = 3

	// repeatThreshold is how many comment groups must carry a phrase before it reads as repeated.
	repeatThreshold = 4
)

// caveatWords open a condition. A phrase counts only when it starts with one: a repeated condition is a copy to merge,
// while repeated domain terms ("the node list") are the package's vocabulary.
var caveatWords = map[string]bool{
	"without": true,
	"unless":  true,
	"except":  true,
	"until":   true,
	"once":    true,
	"before":  true,
	"after":   true,
	"when":    true,
	"if":      true,
}

// fillerWords can't carry a caveat's subject, so "without the" or "when a" doesn't start a phrase.
var fillerWords = map[string]bool{
	"a":    true,
	"an":   true,
	"the":  true,
	"it":   true,
	"its":  true,
	"this": true,
	"that": true,
	"any":  true,
	"one":  true,
	"is":   true,
	"are":  true,
	"we":   true,
}

// commentSite is one comment group: the file it sits in and the line it starts on.
type commentSite struct {
	file string
	line int
}

// phraseSites maps each phrase in a package's comments to the comment groups that carry it, one entry per group.
type phraseSites map[string][]commentSite

// packagePhrases indexes the comments of every non-test Go file in dir, so a caveat repeated across the package is
// caught even when only one copy is in the diff.
func packagePhrases(dir string) phraseSites {
	matches, err := filepath.Glob(filepath.Join(dir, "*.go"))
	if err != nil {
		return nil
	}
	sites := phraseSites{}
	fset := token.NewFileSet()
	for _, m := range matches {
		if strings.HasSuffix(m, "_test.go") {
			continue
		}
		f, err := parser.ParseFile(fset, m, nil, parser.ParseComments|parser.SkipObjectResolution)
		if err != nil || ast.IsGenerated(f) {
			continue
		}
		for _, group := range f.Comments {
			site := commentSite{file: filepath.Clean(m), line: fset.Position(group.Pos()).Line}
			for phrase := range commentPhrases(group) {
				sites[phrase] = append(sites[phrase], site)
			}
		}
	}
	return sites
}

// checkRepeatedComments reports a comment carrying a phrase that at least repeatThreshold comments in the package
// carry. It's a suggestion for checklist C2: the reviewer decides whether it's a caveat said many times or just a
// domain term.
func (c *fileContext) checkRepeatedComments() {
	if c.phraseSites == nil || c.isTest {
		return
	}
	for _, group := range c.file.Comments {
		for phrase := range commentPhrases(group) {
			sites := c.phraseSites[phrase]
			if len(sites) < repeatThreshold {
				continue
			}
			c.report(group.Pos(), "comment.repeated", fmt.Sprintf("%q appears in %d comments across the package (%s); say it once, where it belongs (checklist C2)", phrase, len(sites), siteList(sites)))
			break
		}
	}
}

// commentPhrases is the set of phraseLength-word phrases in a comment group's prose, lowercased with punctuation
// dropped, keeping only phrases that open with a caveat word and name its subject. Directives and the copyright header
// yield nothing.
func commentPhrases(group *ast.CommentGroup) map[string]bool {
	var words []string
	for _, comment := range group.List {
		text := comment.Text
		if !strings.HasPrefix(text, "//") || strings.HasPrefix(text, "//go:") || strings.HasPrefix(text, "//nolint") || copyrightLine.MatchString(text) {
			continue
		}
		for word := range strings.FieldsSeq(strings.TrimPrefix(text, "//")) {
			if word = strings.ToLower(strings.TrimFunc(word, isPunctuation)); word != "" {
				words = append(words, word)
			}
		}
	}
	phrases := map[string]bool{}
	for i := 0; i+phraseLength <= len(words); i++ {
		run := words[i : i+phraseLength]
		if caveatWords[run[0]] && !fillerWords[run[1]] && !fillerWords[run[2]] {
			phrases[strings.Join(run, " ")] = true
		}
	}
	return phrases
}

// siteList names up to four sites as file:line, so the report points at the copies to merge.
func siteList(sites []commentSite) string {
	var names []string
	for _, site := range sites[:min(len(sites), 4)] {
		names = append(names, fmt.Sprintf("%s:%d", filepath.Base(site.file), site.line))
	}
	if len(sites) > 4 {
		names = append(names, "...")
	}
	return strings.Join(names, ", ")
}

func isPunctuation(r rune) bool {
	return !unicode.IsLetter(r) && !unicode.IsDigit(r) && r != '_'
}
