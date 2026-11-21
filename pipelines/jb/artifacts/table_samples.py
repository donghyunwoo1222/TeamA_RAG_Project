"""Side-by-side e1/e2 table samples and per-section table detection counts.

Usage (repository root):
    .\\.venv\\Scripts\\python.exe pipelines/jb/artifacts/table_samples.py \\
        --base pipelines/jb/artifacts/blocks.jsonl --variant pipelines/jb/artifacts/blocks_e2.jsonl

Writes pipelines/jb/artifacts/table_samples.md:
    1. Large sections L01-L26 of Data Source/reference/large_sections.md (L23/L25 have no target
       model): Markdown tables found in the variant, characters in base vs variant. A section
       with 0 tables is a detection failure case.
    2. Three spec/settings sections, a window of e1 text and the same place in e2 next to each other.
"""

import argparse
import html
import json
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent

INKJET, LASER = "MAN-INKJET-CVT830", "MAN-LASER-CVL2508"
# (id, document, section title, table count listed in large_sections.md section 3)
LARGE_SECTIONS = [
    ("L01", INKJET, "제어판 개요", 1),
    ("L02", INKJET, "제품의 제어판 설정 마법사를 사용하여 제품의 무선 네트워크 구성", 0),
    ("L03", INKJET, "WPS(Wi-Fi Protected Setup™)의 PIN 방법을 사용하여 제품의 무선 네트워크 구성", 0),
    ("L04", INKJET, "무선 LAN 보고서 오류 코드", 2),
    ("L05", INKJET, "제품의 네트워크에 문제가 있을 경우", 5),
    ("L06", INKJET, "설정 테이블(1줄 LCD)", 12),
    ("L07", INKJET, "설정 테이블 (4.5cm(1.8인치) 컬러 LCD)", 9),
    ("L08", INKJET, "기능 테이블 (4.5cm(1.8인치) 컬러 LCD)", 9),
    ("L09", INKJET, "웹 기반 관리 액세스", 0),
    ("L10", INKJET, "사양", 15),
    ("L11", LASER, "제어판 개요", 0),
    ("L12", LASER, "제품의 제어판 설정 마법사를 사용하여 제품의 무선 네트워크 구성", 0),
    ("L13", LASER, "WPS(Wi-Fi Protected Setup™)의 PIN 방법을 사용하여 제품의 무선 네트워크 구성", 0),
    ("L14", LASER, "SSID가 동보 전송이 아닐 때 무선 네트워크용으로 제품 구성", 4),
    ("L15", LASER, "엔터프라이즈 무선 네트워크용 제품 구성", 4),
    ("L16", LASER, "무선 LAN 보고서 오류 코드", 2),
    ("L17", LASER, "인쇄 품질 개선", 1),
    ("L18", LASER, "전화 및 팩스 문제", 7),
    ("L19", LASER, "오류 메시지", 4),
    ("L20", LASER, "설정 테이블 (2줄 LCD MFC 모델)", 14),
    ("L21", LASER, "설정 테이블 (2줄 LCD DCP 모델)", 14),
    ("L22", LASER, '설정표 (2.7" 터치패널 MFC 모델 및 3.5" 터치패널 MFC 모델)', 19),
    ("L24", LASER, '기능 표 (2.7" 터치패널 MFC 모델 및 3.5" 터치패널 MFC 모델)', 16),
    ("L26", LASER, "사양", 14),
]
# (label, document, section title, keyword that anchors the window, lines before, lines after)
SAMPLES = [
    ("L10 잉크젯 사양 - 소비 전력", INKJET, "사양", "소비 전력", 4, 30),
    ("L06 잉크젯 설정 테이블(1줄 LCD) - 일반 설정", INKJET, "설정 테이블(1줄 LCD)", "General Setup", 2, 34),
    ("L26 레이저 사양 - 메모리·용지함", LASER, "사양", "메모리", 4, 30),
]
SEPARATOR = re.compile(r"^\|(?:\s*---\s*\|)+\s*$")


def ns(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFC", text))


def load(path):
    sections = defaultdict(list)  # (document, title without spaces) -> block texts in file order
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                block = json.loads(line)
                sections[(block["document_id"], ns(block["title"]))].append(block)
    return sections


def joined(blocks):
    return "\n".join(block["text"] for block in blocks)


def count_tables(text):
    return sum(1 for line in text.split("\n") if SEPARATOR.match(line.strip()))


def window(text, keyword, before, after):
    lines = text.split("\n")
    index = next((i for i, line in enumerate(lines) if keyword in line), None)
    if index is None:
        return f"(키워드 '{keyword}' 없음)\n" + "\n".join(lines[: before + after])
    return "\n".join(lines[max(0, index - before) : index + after])


def side_by_side(left, right):
    cell = 'style="vertical-align:top"'
    return [
        "<table><tr><th>e1 (일반 텍스트)</th><th>e2 (Markdown 표)</th></tr>",
        f"<tr><td {cell}><pre>{html.escape(left)}</pre></td><td {cell}><pre>{html.escape(right)}</pre></td></tr></table>",
    ]


def main(argv=None):
    parser = argparse.ArgumentParser(description="Write e1/e2 table samples.")
    parser.add_argument("--base", type=Path, default=HERE / "blocks.jsonl")  # final e1 (pymupdf_blocks/c1/d2)
    parser.add_argument("--variant", type=Path, default=HERE / "blocks_e2.jsonl")
    parser.add_argument("--out", type=Path, default=HERE / "table_samples.md")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    base, variant = load(args.base), load(args.variant)

    out = [
        f"# 표 처리 변형 예시 (e1 vs {args.variant.stem.removeprefix('blocks_')})",
        "",
        f"- 기준: `{args.base.name}` · 변형: `{args.variant.name}`",
        "- 표 수는 변형 블록 텍스트의 Markdown 구분줄(`| --- |`) 개수입니다. 쪽마다 따로 검출되므로 여러 쪽에 걸친 표는 쪽 수만큼 셉니다.",
        "",
        "## 1. 큰 절별 표 검출 (L23·L25 제외)",
        "",
        "| ID | 문서 | 절 제목 | 블록 수 | 참고 표 수 | 변형 표 수 | e1 글자 | 변형 글자 | 판정 |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for lid, doc, title, expected in LARGE_SECTIONS:
        key = (doc, ns(title))
        b, v = joined(base.get(key, [])), joined(variant.get(key, []))
        tables = count_tables(v)
        if not v:
            verdict = "블록 없음"
        elif expected == 0:
            verdict = "표 없음(정상)" if tables == 0 else "참고에 없는 표"
        elif tables == 0:
            verdict = "검출 실패"
        else:
            verdict = "검출" if tables >= expected else "일부 검출"
        out.append(f"| {lid} | {doc.split('-')[1]} | {title} | {len(variant.get(key, []))} | {expected} | {tables} "
                   f"| {len(b)} | {len(v)} | {verdict} |")
    total_base = sum(len(blocks) for blocks in base.values())
    with_tables = sum(1 for blocks in variant.values() for block in blocks if count_tables(block["text"]))
    out += ["", f"전체 블록 {total_base}개 중 Markdown 표가 들어간 변형 블록 {with_tables}개", ""]

    out += ["## 2. 사양·설정 절 나란히 비교", ""]
    for label, doc, title, keyword, before, after in SAMPLES:
        key = (doc, ns(title))
        b, v = joined(base.get(key, [])), joined(variant.get(key, []))
        out += [f"### {label}", "", f"`{doc}` · 절 `{title}` · e1 {len(b)}자 / e2 {len(v)}자 · e2 표 {count_tables(v)}개", ""]
        out += side_by_side(window(b, keyword, before, after), window(v, keyword, before, after)) + [""]

    text = "\n".join(out) + "\n"
    args.out.write_text(text, encoding="utf-8")
    print(text)
    print(f"saved {args.out}")


if __name__ == "__main__":
    main()
