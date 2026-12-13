//! Chapter splitting — a faithful port of `split_into_chapters` from
//! `src/parser.py`, including the capture-group title rule, the "Intro"
//! preface chapter and the no-match 10 000-char fallback chunking.

use fancy_regex::Regex;
use std::fmt;
use std::fs;
use std::io;
use std::path::Path;

/// One chapter: heading title + body text (mirrors `src.models.Chapter`).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Chapter {
    pub title: String,
    pub text: String,
}

#[derive(Debug)]
pub enum ParseError {
    InvalidPattern(String),
}

impl fmt::Display for ParseError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            ParseError::InvalidPattern(p) => write!(f, "invalid chapter pattern: {p}"),
        }
    }
}

impl std::error::Error for ParseError {}

/// Compile a chapter pattern with the same flags as Python's
/// `re.compile(pattern, re.I | re.M)`.
///
/// fancy-regex exposes multi-line only as the inline `(?m)` flag, so both
/// flags ride on the `(?im)` prefix (equivalent to `re.I | re.M`).
fn compile(pattern: &str) -> Result<Regex, ParseError> {
    Regex::new(&format!("(?im){pattern}")).map_err(|e| ParseError::InvalidPattern(format!("{e}")))
}

/// Read a book as UTF-8 with Python's universal-newline semantics.
///
/// `src.parser.read_text` opens files in text mode, which translates
/// `\r\n` -> `\n`; byte-based Rust IO must do the same or every downstream
/// offset and chunk boundary diverges on CRLF books.
pub fn read_text(file_path: &Path) -> io::Result<String> {
    let raw = fs::read_to_string(file_path)?;
    Ok(normalize_newlines(&raw))
}

/// Translate `\r\n` and lone `\r` to `\n` (Python text-mode newlines=None).
pub fn normalize_newlines(text: &str) -> String {
    if !text.contains('\r') {
        return text.to_string();
    }
    let mut out = String::with_capacity(text.len());
    let mut chars = text.chars().peekable();
    while let Some(c) = chars.next() {
        if c == '\r' {
            if chars.peek() == Some(&'\n') {
                chars.next();
            }
            out.push('\n');
        } else {
            out.push(c);
        }
    }
    out
}

/// Python's `str.strip()`: trim Unicode whitespace (incl. U+3000).
fn py_strip(s: &str) -> &str {
    s.trim()
}

/// Slice `n` Unicode scalar values (Python code points) starting at
/// `start_char`, to mirror `text[i : i + 10000]`.
fn char_slice(text: &str, start_char: usize, n: usize) -> String {
    text.chars().skip(start_char).take(n).collect()
}

/// Split text into chapters, mirroring `src.parser.split_into_chapters`.
///
/// - headings found via `pattern` (case-insensitive, multiline);
/// - a capture group, when present, becomes the displayed title
///   (Python: `m.group(1) if m.groups() else m.group(0)`);
/// - non-empty preface text before the first heading becomes `Intro`;
/// - no headings -> 10 000-char chunks titled `Part N`.
pub fn split_into_chapters(text: &str, chapter_pattern: &str) -> Result<Vec<Chapter>, ParseError> {
    let re = compile(chapter_pattern)?;

    let matches: Vec<(usize, usize, Option<String>)> = {
        // (byte_start, byte_end, group1) collected first, like Python's
        // `list(chapter_re.finditer(text))`.
        let mut collected = Vec::new();
        for cap_result in re.captures_iter(text) {
            let cap = match cap_result {
                Ok(cap) => cap,
                Err(_) => continue,
            };
            let whole = match cap.get(0) {
                Some(m) => m,
                None => continue,
            };
            // Python truthiness of m.groups(): non-empty tuple == pattern
            // declares at least one capture group. A declared-but-absent
            // group 1 falls back to the whole match (Python would crash on
            // None.strip(); the port chooses the robust path instead).
            let g1 = if cap.len() > 1 {
                cap.get(1).map(|m| m.as_str().to_string())
            } else {
                None
            };
            collected.push((whole.start(), whole.end(), g1));
        }
        collected
    };

    if matches.is_empty() {
        // fallback: chunk by size (~10k chars), same as the Python version.
        // Python titles chunks "Part {i + 1}" with i = the chunk's start
        // offset, so the sequence is Part 1, Part 10001, Part 20001, ...
        let total_chars = text.chars().count();
        let mut chapters = Vec::new();
        let mut start = 0;
        while start < total_chars {
            chapters.push(Chapter {
                title: format!("Part {}", start + 1),
                text: char_slice(text, start, 10_000),
            });
            start += 10_000;
        }
        return Ok(chapters);
    }

    let mut chapters: Vec<Chapter> = Vec::new();

    // preface before the first chapter
    let first_start = matches[0].0;
    if first_start > 0 {
        let pre = py_strip(&text[..first_start]);
        if !pre.is_empty() {
            chapters.push(Chapter {
                title: "Intro".to_string(),
                text: pre.to_string(),
            });
        }
    }

    for (idx, (byte_start, byte_end, g1)) in matches.iter().enumerate() {
        let title = match g1 {
            Some(g) => py_strip(g).to_string(),
            None => py_strip(&text[*byte_start..*byte_end]).to_string(),
        };
        let title = if title.is_empty() {
            format!("Chapter {}", chapters.len() + 1)
        } else {
            title
        };
        let body_start = *byte_end;
        let body_end = if idx + 1 < matches.len() {
            matches[idx + 1].0
        } else {
            text.len()
        };
        chapters.push(Chapter {
            title,
            text: py_strip(&text[body_start..body_end]).to_string(),
        });
    }

    Ok(chapters)
}
