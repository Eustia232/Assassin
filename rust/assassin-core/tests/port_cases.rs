//! Ported test cases from tests/test_parser.py, tests/test_text_search.py
//! and tests/test_regex_rules.py, plus CJK-specific edge cases.

use assassin_core::{find_matches, split_into_chapters, Chapter, Scope};

const DEFAULT_PATTERN: &str = r"^(第.*?章|CHAPTER\s+\w+)";
const SUIFAI_RULE: &str = "^[ \t　]*((?:第[一二三四五六七八九十百]+卷|短篇集[ \t　]+照常运转)(?![^\r\n]*[ \t　]插图[ \t　]*$)[ \t　]+[^\r\n]+?)\\s*$";
// 乡村教师 rule: fixed-word alternation, used for the CRLF/fullwidth case.
const XIANGCUN_RULE: &str = "^[ \t　]*(?:镜子|流浪地球|梦之海|全频带阻塞干扰|人和吞食者|赡养人类|赡养上帝|诗云|思想者|坍缩|微纪元|乡村教师|中国太阳|附录：刘慈欣创作年表)[ \t\r　]*$";

fn chapters(titles: &[&str]) -> Vec<Chapter> {
    titles
        .iter()
        .map(|t| Chapter {
            title: (*t).to_string(),
            text: (*t).to_string(),
        })
        .collect()
}

// ---- parser: defaults ----

#[test]
fn split_simple() {
    let text = "第1章 开始\n这里是正文。\n第2章 继续\n更多内容。";
    let chaps = split_into_chapters(text, DEFAULT_PATTERN).unwrap();
    assert!(chaps.len() >= 2);
    assert!(chaps[0].title.contains("第1章"));
}

#[test]
fn split_with_custom_regex() {
    let text = "SECTION A\nAlpha\nSECTION B\nBeta";
    let chaps = split_into_chapters(text, r"^SECTION\s+\w+").unwrap();
    assert_eq!(chaps.len(), 2);
    assert_eq!(chaps[0].title, "SECTION A");
}

#[test]
fn no_matches_falls_back_to_10k_chunks() {
    // "无标题文本。" is 6 chars; 6 * 3500 = 21 000 chars -> 3 parts
    let text = "无标题文本。".repeat(3500);
    let chaps = split_into_chapters(&text, DEFAULT_PATTERN).unwrap();
    assert_eq!(chaps.len(), 3);
    assert_eq!(chaps[0].title, "Part 1");
    assert_eq!(chaps[0].text.chars().count(), 10_000);
}

#[test]
fn preface_becomes_intro_chapter() {
    let text = "前言内容。\n第1章 开始\n正文";
    let chaps = split_into_chapters(text, DEFAULT_PATTERN).unwrap();
    assert_eq!(chaps[0].title, "Intro");
    assert_eq!(chaps[0].text, "前言内容。");
    assert_eq!(chaps[1].title, "第1章");
}

#[test]
fn capture_group_becomes_title() {
    let text = "第一章 经济学十大原理\n正文。\n第一章中所讨论的原理之一。\n第二章 像经济学家一样思考\n正文。";
    // 经济学原理 rule shape: whole heading line captured through group 1
    let pattern = r"^第[一二三四五六七八九十百]+章\s+([^\r\n]+)\s*$";
    let chaps = split_into_chapters(text, pattern).unwrap();
    assert_eq!(chaps.len(), 2);
    assert_eq!(chaps[0].title, "经济学十大原理");
    assert_eq!(chaps[1].title, "像经济学家一样思考");
}

#[test]
fn body_lines_mentioning_the_heading_do_not_split() {
    let text = "第一章 经济学十大原理\n正文。\n第一章中所讨论的经济学十大原理之一是人们面临着交替关系。\n第二章 像经济学家一样思考\n正文。";
    let pattern = r"^第[一二三四五六七八九十百]+章\s+[^\r\n]+$";
    let chaps = split_into_chapters(text, pattern).unwrap();
    assert_eq!(chaps.len(), 2);
}

#[test]
fn pattern_tolerates_crlf_and_fullwidth_spaces() {
    // Ported from tests/test_regex_rules.py, using the real 乡村教师 rule.
    let text = "　镜子 \r\n正文。\r\n流浪地球\r\n尾部";
    let chaps = split_into_chapters(text, XIANGCUN_RULE).unwrap();
    assert_eq!(chaps.iter().map(|c| &c.title).collect::<Vec<_>>(), &["镜子", "流浪地球"]);
}

#[test]
fn lookaround_rule_excludes_illustration_lines() {
    // The 人类衰退之后 rule uses a negative lookahead — fancy-regex required.
    // group(1) spans the whole heading line INCLUDING the 第X卷 prefix, which
    // matches Python: the real book shows titles like "第一卷 妖精们的地球".
    let text = "第一卷 卷一标题\n正文一。\n第一卷 卷一 插图\n正文二。\n短篇集 照常运转 短篇标题\n正文三。";
    let chaps = split_into_chapters(text, SUIFAI_RULE).unwrap();
    let titles: Vec<&str> = chaps.iter().map(|c| c.title.as_str()).collect();
    assert_eq!(titles, vec!["第一卷 卷一标题", "短篇集 照常运转 短篇标题"],
               "插图 line must not split");
}

#[test]
fn empty_capture_group_falls_back_to_chapter_n_title() {
    let text = "第章 标题\n正文";
    let pattern = r"^第(\d*)章";
    let chaps = split_into_chapters(text, pattern).unwrap();
    assert_eq!(chaps.len(), 1);
    assert_eq!(chaps[0].title, "Chapter 1");
}

#[test]
fn invalid_pattern_is_rejected() {
    assert!(split_into_chapters("text", r"^(unmatched[").is_err());
}

// ---- search: ports of test_text_search.py ----

#[test]
fn case_insensitive_ascii() {
    let cs = chapters(&["hello World hello"]);
    let ms = find_matches(&cs, "HELLO", Scope::Book, 0);
    assert_eq!(
        ms.iter().map(|m| m.char_offset).collect::<Vec<_>>(),
        vec![0, 12]
    );
    assert!(ms.iter().all(|m| m.chapter_index == 0));
}

#[test]
fn chinese_substring() {
    let text = "第一章\n内容是测试";
    let cs = vec![Chapter {
        title: "t".to_string(),
        text: text.to_string(),
    }];
    let ms = find_matches(&cs, "内容", Scope::Book, 0);
    assert_eq!(ms.len(), 1);
    assert_eq!(ms[0].chapter_index, 0);
    let offset = ms[0].char_offset;
    assert_eq!(offset, 4);
    assert_eq!(&text.chars().skip(offset).take(2).collect::<String>(), "内容");
}

#[test]
fn empty_query_returns_empty() {
    let cs = chapters(&["hello world"]);
    assert!(find_matches(&cs, "", Scope::Book, 0).is_empty());
    assert!(find_matches(&cs, "", Scope::Chapter, 0).is_empty());
}

#[test]
fn no_match_returns_empty() {
    let cs = chapters(&["hello world"]);
    assert!(find_matches(&cs, "xyz", Scope::Book, 0).is_empty());
}

#[test]
fn chapter_scope_only_current() {
    let cs = chapters(&["alpha alpha", "beta alpha", "alpha alpha alpha"]);
    let ms = find_matches(&cs, "alpha", Scope::Chapter, 1);
    assert_eq!(ms.len(), 1);
    assert_eq!(ms[0].chapter_index, 1);
    assert_eq!(ms[0].char_offset, 5);
}

#[test]
fn book_scope_ordered_across_chapters() {
    let cs = chapters(&["foo bar foo", "no match here", "bar foo"]);
    let ms = find_matches(&cs, "foo", Scope::Book, 0);
    let keys: Vec<(usize, usize)> = ms.iter().map(|m| (m.chapter_index, m.char_offset)).collect();
    assert_eq!(keys, vec![(0, 0), (0, 8), (2, 4)]);
    let mut sorted = keys.clone();
    sorted.sort();
    assert_eq!(keys, sorted);
}

#[test]
fn empty_chapter_list_returns_empty() {
    assert!(find_matches(&[], "hello", Scope::Book, 0).is_empty());
    assert!(find_matches(&[], "hello", Scope::Chapter, 0).is_empty());
}

#[test]
fn chapter_scope_out_of_range_returns_empty() {
    let cs = chapters(&["hello"]);
    assert!(find_matches(&cs, "hello", Scope::Chapter, 5).is_empty());
}

#[test]
fn offsets_are_char_based_for_multibyte_text() {
    // 14 chars of CJK prefix (前面 x7), each glyph 3 bytes: a byte-based
    // implementation would report offset 42 instead of 14.
    let text = "前面前面前面前面前面前面前面目标词后面";
    let cs = vec![Chapter {
        title: "t".to_string(),
        text: text.to_string(),
    }];
    let ms = find_matches(&cs, "目标词", Scope::Book, 0);
    assert_eq!(ms.len(), 1);
    assert_eq!(ms[0].char_offset, 14);
}

#[test]
fn overlapping_occurrences_are_non_overlapping() {
    let cs = chapters(&["aaa"]);
    let ms = find_matches(&cs, "aa", Scope::Book, 0);
    assert_eq!(ms.len(), 1); // Python advances by len(query), not by 1
    assert_eq!(ms[0].char_offset, 0);
}
