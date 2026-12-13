//! Substring search — a faithful port of `src.text_search.find_matches`.
//!
//! Case-insensitive like Python's `str.lower()` pipeline; match offsets are
//! **Unicode scalar-value (char) offsets** into the original chapter text,
//! matching Python's code-point indexing so highlight rendering can reuse
//! them unchanged.

use crate::parser::Chapter;

/// Search scope (mirrors SCOPE_CHAPTER / SCOPE_BOOK).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Scope {
    /// Only `chapters[current_index]`.
    Chapter,
    /// Every chapter in order.
    Book,
}

/// One match: chapter index + char offset into that chapter's raw text.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct TextMatch {
    pub chapter_index: usize,
    pub char_offset: usize,
}

/// Byte position -> char position (Unicode scalar values).
fn byte_to_char(text: &str, byte_pos: usize) -> usize {
    text[..byte_pos].chars().count()
}

/// Precompute `chapter.text.to_lowercase()` per chapter — the port of
/// `src.text_search.build_lowered_cache`. Building once and searching many
/// times (search-as-you-type) is dramatically cheaper.
pub fn build_lowered_cache(chapters: &[Chapter]) -> Vec<String> {
    chapters.iter().map(|c| c.text.to_lowercase()).collect()
}

/// Find non-overlapping case-insensitive occurrences of `query`, lowering
/// chapter text on every call. Prefer [`find_matches_cached`] with a
/// prebuilt cache for repeated searches.
pub fn find_matches(
    chapters: &[Chapter],
    query: &str,
    scope: Scope,
    current_index: usize,
) -> Vec<TextMatch> {
    let lowered: Vec<String> = build_lowered_cache(chapters);
    find_matches_cached(&lowered, query, scope, current_index)
}

/// Search against a prebuilt lowercase cache (Python `lowered_texts` parity).
///
/// Like the Python version, a cache shorter than the book's chapter count
/// only limits how far the search reaches: missing entries are skipped.
pub fn find_matches_cached(
    lowered_texts: &[String],
    query: &str,
    scope: Scope,
    current_index: usize,
) -> Vec<TextMatch> {
    if query.is_empty() {
        return Vec::new();
    }
    let needle = query.to_lowercase();

    let targets: Vec<usize> = match scope {
        Scope::Chapter => {
            if current_index >= lowered_texts.len() {
                return Vec::new();
            }
            vec![current_index]
        }
        Scope::Book => (0..lowered_texts.len()).collect(),
    };

    let mut matches = Vec::new();
    for chapter_index in targets {
        let haystack = &lowered_texts[chapter_index];
        // Advance in bytes through the lowered haystack, report offsets in
        // original-text chars — exactly the Python `pos = start + len(query)`
        // arithmetic for the CJK/ASCII queries this app handles.
        let mut pos = 0usize; // byte position into haystack
        while let Some(found) = haystack[pos..].find(&needle) {
            let byte_start = pos + found;
            matches.push(TextMatch {
                chapter_index,
                char_offset: byte_to_char(haystack, byte_start),
            });
            pos = byte_start + needle.len();
        }
    }
    matches
}
