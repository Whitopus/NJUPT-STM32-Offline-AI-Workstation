import argparse
import json
import re
import sqlite3
import sys
import time
from pathlib import Path

import pymupdf

WS_ROOT = Path(__file__).resolve().parents[1]
OFFICIAL_DIR = WS_ROOT / "knowledge" / "official"
INDEX_PATH = OFFICIAL_DIR / ".pdf_fts_index.sqlite"

DOC_ALIASES = {
    "rm0008": "RM0008.pdf",
    "ds5319": "DS5319.pdf",
    "es096": "ES096.pdf",
    "pm0056": "PM0056.pdf",
    "pm0075": "PM0075.pdf",
    "spl": "SPL-user-manual.pdf",
    "spl-user-manual": "SPL-user-manual.pdf",
}


def _normalize_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def resolve_doc_name(doc_hint: str) -> str:
    """将手册别名或前缀解析为 knowledge/official 下的真实 PDF 文件名。"""
    key = doc_hint.strip().lower()
    if not key:
        return ""
    if key in DOC_ALIASES:
        return DOC_ALIASES[key]
    pdfs = sorted(p.name for p in OFFICIAL_DIR.glob("*.pdf"))
    for name in pdfs:
        if name.lower() == key or Path(name).stem.lower() == key:
            return name
    for name in pdfs:
        if key in name.lower():
            return name
    raise FileNotFoundError(f"未找到匹配的手册: {doc_hint} (可选: {', '.join(pdfs)})")


def _needs_rebuild(con: sqlite3.Connection, pdfs: list[Path]) -> bool:
    try:
        rows = {r[0]: (r[1], r[2]) for r in con.execute("SELECT filename, size, mtime_ns FROM meta").fetchall()}
    except sqlite3.Error:
        return True
    if set(rows.keys()) != {p.name for p in pdfs}:
        return True
    for p in pdfs:
        st = p.stat()
        if rows.get(p.name) != (st.st_size, st.st_mtime_ns):
            return True
    return False


def ensure_index(force: bool = False) -> tuple[sqlite3.Connection, list[dict], float]:
    """确保 SQLite FTS5 索引存在且与 official/*.pdf 同步。"""
    pdfs = sorted(OFFICIAL_DIR.glob("*.pdf"))
    if not pdfs:
        raise FileNotFoundError(f"目录中无 PDF: {OFFICIAL_DIR}")

    t0 = time.monotonic()
    con = sqlite3.connect(str(INDEX_PATH))
    if not force and not _needs_rebuild(con, pdfs):
        stats = [
            {"filename": r[0], "pages": r[1]}
            for r in con.execute("SELECT filename, pages FROM meta ORDER BY filename").fetchall()
        ]
        return con, stats, time.monotonic() - t0

    try:
        with con:
            con.execute("BEGIN IMMEDIATE")
            # A parallel invocation may already have rebuilt the cache while this one waited.
            if not force and not _needs_rebuild(con, pdfs):
                stats = [{"filename": row[0], "pages": row[1]}
                         for row in con.execute("SELECT filename, pages FROM meta ORDER BY filename")]
                return con, stats, time.monotonic() - t0
            con.execute("DROP TABLE IF EXISTS meta")
            con.execute("DROP TABLE IF EXISTS pages")
            con.execute("DROP TABLE IF EXISTS pages_fts")
            con.execute("CREATE TABLE meta (filename TEXT PRIMARY KEY, size INTEGER, mtime_ns INTEGER, pages INTEGER)")
            con.execute("CREATE TABLE pages (doc TEXT, page INTEGER, body TEXT, PRIMARY KEY(doc, page))")
            con.execute(
                "CREATE VIRTUAL TABLE pages_fts USING fts5(doc UNINDEXED, page UNINDEXED, body, tokenize='unicode61 tokenchars ''_''')"
            )

            stats: list[dict] = []
            for p in pdfs:
                st = p.stat()
                with pymupdf.open(str(p)) as doc:
                    n_pages = len(doc)
                    page_rows = [(p.name, idx + 1, _normalize_text(doc[idx].get_text("text")))
                                 for idx in range(n_pages)]

                con.execute(
                    "INSERT INTO meta(filename, size, mtime_ns, pages) VALUES (?, ?, ?, ?)",
                    (p.name, st.st_size, st.st_mtime_ns, n_pages),
                )
                con.executemany("INSERT INTO pages(doc, page, body) VALUES (?, ?, ?)", page_rows)
                con.executemany("INSERT INTO pages_fts(doc, page, body) VALUES (?, ?, ?)", page_rows)
                stats.append({"filename": p.name, "pages": n_pages})

    except Exception:
        con.close()
        raise
    return con, stats, time.monotonic() - t0


def _make_snippet(body: str, tokens: list[str], radius: int = 85) -> str:
    flat = re.sub(r"\s+", " ", body).strip()
    if not flat:
        return ""
    low = flat.lower()
    pos = -1
    for tok in tokens:
        idx = low.find(tok.lower())
        if idx != -1:
            pos = idx
            break
    if pos == -1:
        return flat[: radius * 2] + ("..." if len(flat) > radius * 2 else "")
    start = max(0, pos - radius)
    end = min(len(flat), pos + radius + 40)
    prefix = "..." if start > 0 else ""
    suffix = "..." if end < len(flat) else ""
    return prefix + flat[start:end] + suffix


def search_pdfs(query: str, doc_filter: str = "", limit: int = 6) -> dict:
    """在官方 PDF 索引中秒搜，仅返回 Top K 页码与紧凑摘要。"""
    q = query.strip()
    if not q:
        raise ValueError("查询词不能为空")
    limit = max(1, min(10, int(limit)))
    target_doc = resolve_doc_name(doc_filter) if doc_filter.strip() else ""

    tokens = re.findall(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]+", q)
    if not tokens:
        raise ValueError(f"查询词无有效字符: {query}")

    con, _, _ = ensure_index(force=False)
    try:
        quoted = [f'"{t}"' for t in tokens]
        fts_and = " AND ".join(quoted)
        where_doc = " AND doc = ?" if target_doc else ""
        params_base = [fts_and] + ([target_doc] if target_doc else []) + [limit]

        rows = con.execute(
            f"SELECT doc, page, body FROM pages_fts WHERE pages_fts MATCH ?{where_doc} ORDER BY bm25(pages_fts) LIMIT ?",
            params_base,
        ).fetchall()

        if not rows and len(quoted) > 1:
            fts_or = " OR ".join(quoted)
            params_or = [fts_or] + ([target_doc] if target_doc else []) + [limit]
            rows = con.execute(
                f"SELECT doc, page, body FROM pages_fts WHERE pages_fts MATCH ?{where_doc} ORDER BY bm25(pages_fts) LIMIT ?",
                params_or,
            ).fetchall()

        if not rows:
            like_pat = f"%{tokens[0]}%"
            like_sql = "SELECT doc, page, body FROM pages WHERE body LIKE ?" + (" AND doc = ?" if target_doc else "") + " LIMIT ?"
            like_params = [like_pat] + ([target_doc] if target_doc else []) + [limit]
            rows = con.execute(like_sql, like_params).fetchall()

        matches = [
            {
                "doc": doc_name,
                "pdf_page": page_num,
                "snippet": _make_snippet(body, tokens),
            }
            for doc_name, page_num, body in rows
        ]
        return {"query": q, "doc_filter": target_doc or "ALL", "matches": matches}
    finally:
        con.close()


def read_page(doc_hint: str, page_num: int, max_chars: int = 2400, offset: int = 0) -> dict:
    """精读指定手册的指定 1 页，硬截断控制上下文。"""
    doc_name = resolve_doc_name(doc_hint)
    max_chars = max(200, min(3000, int(max_chars)))
    offset = max(0, int(offset))
    if page_num < 1:
        raise ValueError("页码必须 >= 1")

    con, _, _ = ensure_index(force=False)
    try:
        row = con.execute("SELECT body FROM pages WHERE doc = ? AND page = ?", (doc_name, page_num)).fetchone()
        if not row:
            raise ValueError(f"{doc_name} 不存在第 {page_num} 页")
        full_text = row[0]
    finally:
        con.close()

    total_len = len(full_text)
    sliced = full_text[offset : offset + max_chars]
    remaining = max(0, total_len - (offset + len(sliced)))
    return {
        "doc": doc_name,
        "pdf_page": page_num,
        "offset": offset,
        "total_chars": total_len,
        "remaining_chars": remaining,
        "text": sliced,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="STM32 原厂 PDF 离线秒级检索引擎 (SQLite FTS5)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("build", help="构建或强制重建离线 FTS5 索引")
    sub.add_parser("list", help="列出已索引手册与页数")

    sp_search = sub.add_parser("search", help="按关键词搜索 6 本原厂 PDF")
    sp_search.add_argument("query", help="关键词，如 IWDG_PR、TIM1_BDTR、GPIO_PinRemapConfig")
    sp_search.add_argument("--doc", default="", help="限定手册，如 RM0008 / DS5319 / SPL")
    sp_search.add_argument("--limit", type=int, default=6, help="返回条数 (1..10)")
    sp_search.add_argument("--json", action="store_true", help="输出 JSON 格式")

    sp_page = sub.add_parser("page", help="精读指定手册的某一页")
    sp_page.add_argument("doc", help="手册名或别名，如 RM0008 / DS5319 / SPL")
    sp_page.add_argument("page_num", type=int, help="PDF 页码 (1-based)")
    sp_page.add_argument("--max-chars", type=int, default=2400, help="最大输出字符数 (200..3000)")
    sp_page.add_argument("--offset", type=int, default=0, help="起始字符偏移")
    sp_page.add_argument("--json", action="store_true", help="输出 JSON 格式")

    args = parser.parse_args()

    if args.cmd == "build":
        con, stats, elapsed = ensure_index(force=True)
        con.close()
        total_p = sum(s["pages"] for s in stats)
        print(f"Built FTS5 index: {INDEX_PATH} ({len(stats)} PDFs, {total_p} pages, {elapsed:.2f}s)")
        for s in stats:
            print(f"  - {s['filename']}: {s['pages']} pages")
        return 0

    if args.cmd == "list":
        con, stats, _ = ensure_index(force=False)
        con.close()
        for s in stats:
            print(f"{s['filename']:22s} {s['pages']} pages")
        return 0

    if args.cmd == "search":
        res = search_pdfs(args.query, args.doc, args.limit)
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"=== PDF_SEARCH: {res['query']} (doc={res['doc_filter']}, hits={len(res['matches'])}) ===")
            for m in res["matches"]:
                print(f"[{m['doc']} p.{m['pdf_page']}] {m['snippet']}")
        return 0

    if args.cmd == "page":
        res = read_page(args.doc, args.page_num, args.max_chars, args.offset)
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"=== {res['doc']} p.{res['pdf_page']} (offset={res['offset']}, total={res['total_chars']}) ===")
            print(res["text"])
            if res["remaining_chars"] > 0:
                next_off = res["offset"] + len(res["text"])
                print(f"\n[已截断，剩余 {res['remaining_chars']} 字；加 --offset {next_off} 查看续段]")
        return 0

    return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, sqlite3.Error, RuntimeError) as error:
        print(f"离线 PDF 查询失败：{error}", file=sys.stderr)
        sys.exit(2)
