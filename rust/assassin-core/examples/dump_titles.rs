//! Debug helper: dump chapter titles for cross-language diffing.
//!
//! Usage: cargo run --release --example dump_titles -- <book.txt> [pattern]

use std::env;
use std::path::Path;

use assassin_core::{read_text, split_into_chapters};

fn main() {
    let args: Vec<String> = env::args().collect();
    let path = args.get(1).expect("usage: dump_titles <book.txt> [pattern]");
    let pattern = args
        .get(2)
        .cloned()
        .unwrap_or_else(|| r"^(第.*?章|CHAPTER\s+\w+)".to_string());

    let text = read_text(Path::new(path)).expect("read book");
    let chapters = split_into_chapters(&text, &pattern).expect("parse");
    for (i, c) in chapters.iter().enumerate() {
        let head: String = c.text.chars().take(24).collect();
        println!("{i}\t{}\t{}", c.title.replace('\n', "\\n"), head.replace('\n', "\\n"));
    }
}
