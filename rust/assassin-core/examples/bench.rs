//! Benchmark harness: parse a book and run whole-book searches, printing
//! elapsed milliseconds. Mirrors scripts/bench_python_core.py.
//!
//! Usage: cargo run --release --example bench -- <book.txt> [query] [runs]

use std::env;
use std::path::Path;
use std::time::Instant;

use assassin_core::{build_lowered_cache, find_matches_cached, read_text, split_into_chapters, Scope};

const DEFAULT_PATTERN: &str = r"^(第.*?章|CHAPTER\s+\w+)";

fn main() {
    let args: Vec<String> = env::args().collect();
    let path = args.get(1).expect("usage: bench <book.txt> [query] [runs]");
    let query = args.get(2).cloned().unwrap_or_else(|| "人类".to_string());
    let runs: usize = args
        .get(3)
        .and_then(|s| s.parse().ok())
        .unwrap_or(10);

    let text = read_text(Path::new(path)).expect("read book");
    println!(
        "book: {:.1} MB, {} chars",
        text.len() as f64 / 1e6,
        text.chars().count()
    );

    let t0 = Instant::now();
    let chapters = split_into_chapters(&text, DEFAULT_PATTERN).expect("parse");
    let t1 = Instant::now();
    println!(
        "split_into_chapters: {} chapters, {:.0} ms",
        chapters.len(),
        (t1 - t0).as_secs_f64() * 1000.0
    );

    let lowered = build_lowered_cache(&chapters);
    let t1b = Instant::now();
    println!(
        "build_lowered_cache: {:.0} ms",
        (t1b - t1).as_secs_f64() * 1000.0
    );

    let mut total = 0usize;
    let t2 = Instant::now();
    for _ in 0..runs {
        total += find_matches_cached(&lowered, &query, Scope::Book, 0).len();
    }
    let t3 = Instant::now();
    println!(
        "whole-book search x{} for {:?}: {} matches, {:.1} ms/run",
        runs,
        query,
        total / runs,
        (t3 - t2).as_secs_f64() * 1000.0 / runs as f64
    );
}
