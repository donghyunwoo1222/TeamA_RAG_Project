"""Write chunk_samples.md: how chunking A and B cut a few long blocks, side by side.

Usage (repository root):
    .\\.venv\\Scripts\\python.exe pipelines/jb/artifacts/chunk_samples.py
    .\\.venv\\Scripts\\python.exe pipelines/jb/artifacts/chunk_samples.py --blocks MAN-LASER-CVL2508#s0441 ...

For each block: a piece table (A | B: chunk_id, split_method, pages, tokens, first line), automatic
checks on the B pieces, and the full text of every B piece.

Checks per B piece:
    cond-at-end   the last line is a model condition such as "(DCP-T830DW/" or "• (MFC-L2885DW)",
                  i.e. the condition was separated from its value (should be 0)
    header        a piece with table rows starts its table with a header + separator row
"""

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))

from pipelines.jb.chunk import MODEL_CONDITION, SEPARATOR_LINE, TOKEN_METHOD  # noqa: E402

DEFAULT_BLOCKS = (
    ("사양", "MAN-LASER-CVL2508#s0441"),
    ("설정표", "MAN-LASER-CVL2508#s0429"),
    ("오류 메시지", "MAN-LASER-CVL2508#s0348-g1"),
)


def read_jsonl(path):
    with open(path, encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def first_line(chunk, skip=1):
    """First body line after the prefix (the prefix is the first `skip` lines)."""
    lines = [line for line in chunk["text"].split("\n") if line.strip()]
    body = lines[skip:] or lines
    return body[0][:60].replace("|", "\\|")


def prefix_size(chunk):
    lines = chunk["text"].split("\n")
    return 2 if len(lines) > 1 and re.fullmatch(r"(?:(?:DCP|MFC|HL)-[A-Z0-9]+/?)+", lines[1].strip()) else 1


def pages(chunk):
    start, end = chunk["pdf_page_start"], chunk["pdf_page_end"]
    return f"p{start}" if start == end else f"p{start}-{end}"


def checks(chunk):
    lines = [line for line in chunk["text"].split("\n") if line.strip()]
    problems = []
    last = lines[-1].strip() if lines else ""
    if MODEL_CONDITION.match(last) and ("(" in last or "•" in last):
        problems.append("cond-at-end")
    for index, line in enumerate(lines):
        if line.startswith("|") and not SEPARATOR_LINE.match(line.strip()):
            if index + 1 >= len(lines) or not SEPARATOR_LINE.match(lines[index + 1].strip()):
                problems.append("rows without header")
            break
    return problems


def describe(chunk, with_method):
    cells = [f"`{chunk['chunk_id'].split('#', 1)[1]}`"]
    if with_method:
        cells.append(chunk["split_method"])
    cells += [pages(chunk), str(chunk["tokens"]), first_line(chunk, prefix_size(chunk))]
    return cells


def block_section(kind, block_id, a_chunks, b_chunks):
    a = [c for c in a_chunks if c["block_id"] == block_id]
    b = [c for c in b_chunks if c["block_id"] == block_id]
    if not b:
        return [f"## {kind}: `{block_id}` — 청크 없음", ""]
    head = b[0]
    pages_a = f"p{min(c['pdf_page_start'] for c in a)}-{max(c['pdf_page_end'] for c in a)}" if a else "-"
    out = [
        f"## {kind}: `{block_id}` {head['title']}",
        "",
        f"- 쪽: 블록 {pages_a}, 모델: {', '.join(head['applicable_models'])}",
        f"- A: {len(a)}조각, 토큰 {[c['tokens'] for c in a]}",
        f"- B: {len(b)}조각, 토큰 {[c['tokens'] for c in b]}",
    ]
    problems = {c["chunk_id"]: checks(c) for c in b}
    flagged = {cid: p for cid, p in problems.items() if p}
    out.append(f"- B 점검: 조건 줄이 조각 끝에 홀로 남음 {sum('cond-at-end' in p for p in flagged.values())}건, "
               f"머리행 없는 표 조각 {sum('rows without header' in p for p in flagged.values())}건"
               + (f" ({', '.join(f'{cid}: {p}' for cid, p in flagged.items())})" if flagged else ""))
    out += ["", "| # | A 조각 | 쪽 | 토큰 | 첫 줄 | B 조각 | 방법 | 쪽 | 토큰 | 첫 줄(머리말 다음) |",
            "|---|---|---|---|---|---|---|---|---|---|"]
    for index in range(max(len(a), len(b))):
        left = describe(a[index], False) if index < len(a) else ["", "", "", ""]
        right = describe(b[index], True) if index < len(b) else ["", "", "", "", ""]
        out.append("| " + " | ".join([str(index + 1)] + left + right) + " |")
    out += ["", "<details><summary>B 조각 본문</summary>", ""]
    for chunk in b:
        out += [f"#### `{chunk['chunk_id']}` · {chunk['split_method']} · {pages(chunk)} · {chunk['tokens']} 토큰", "",
                "```text", chunk["text"], "```", ""]
    out += ["</details>", ""]
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--a", type=Path, default=HERE / "chunks_A.jsonl")
    parser.add_argument("--b", type=Path, default=HERE / "chunks_B.jsonl")
    parser.add_argument("--blocks", nargs="+", help="block ids (default: laser spec, settings table, error table)")
    parser.add_argument("--out", type=Path, default=HERE / "chunk_samples.md")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")

    targets = [("표본", block_id) for block_id in args.blocks] if args.blocks else DEFAULT_BLOCKS
    a_chunks, b_chunks = read_jsonl(args.a), read_jsonl(args.b)
    out = [
        "# 청크 분할 표본: 청킹 A 대 B",
        "",
        f"- 입력: `{args.a.name}`, `{args.b.name}`; 토큰: {TOKEN_METHOD}",
        "- A: 블록 1개 = 청크 1개, 2,048토큰 초과만 줄 경계로 자름(조각 쪽 범위 = 블록 전체)",
        "- B: 800토큰 초과 블록을 소제목 → 번호 단계 → 표 행(오류 표는 1행 1청크) → 문단 순으로 자름. "
        "조각 첫 줄은 \"절 제목 > 소제목\", 표 조각은 머리행 반복, 쪽 범위는 조각 줄이 실제로 있는 쪽",
        "- 첫 줄 열: A는 블록 첫 줄 다음, B는 머리말(절 제목 > 소제목, -g 블록은 모델 그룹 줄) 다음 줄",
    ]
    split = [c for c in b_chunks if c["part_count"] > 1]
    flagged = [(c["chunk_id"], checks(c)) for c in split if checks(c)]
    out.append(f"- B 전체 점검(분할 조각 {len(split)}개): 조건 줄이 조각 끝에 홀로 남음 "
               f"{sum('cond-at-end' in p for _, p in flagged)}건, 머리행 없는 표 조각 "
               f"{sum('rows without header' in p for _, p in flagged)}건"
               + (f" — {', '.join(f'`{cid}` {p}' for cid, p in flagged[:12])}" if flagged else ""))
    out.append("")
    for kind, block_id in targets:
        out += block_section(kind, block_id, a_chunks, b_chunks)
    text = "\n".join(out) + "\n"
    args.out.write_text(text, encoding="utf-8")
    print(text[:3000])
    print(f"saved {args.out}")


if __name__ == "__main__":
    main()
