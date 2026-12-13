//! Assassin core: chapter parsing + substring search.
//!
//! Spike port of `src/parser.py` and `src/text_search.py`, kept deliberately
//! dependency-light (fancy-regex only, needed because the project's chapter
//! rules already use look-arounds). See
//! `docs/plans/2026-12-13-rust-core-port-evaluation.md` for the rationale
//! and the migration roadmap.

pub mod parser;
pub mod search;

pub use parser::{normalize_newlines, read_text, split_into_chapters, Chapter, ParseError};
pub use search::{build_lowered_cache, find_matches, find_matches_cached, Scope, TextMatch};
