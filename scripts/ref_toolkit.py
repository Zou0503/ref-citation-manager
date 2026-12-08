#!/usr/bin/env python3
"""ref_toolkit.py — 参考文献与引用管理确定性工具集(编号连锁更新 + 文献去重合并)。

仅依赖 Python 标准库。所有子命令以 JSON 输出结构化结果,失败时以非零码退出。

子命令:
  load      读取文献库(JSON / BibTeX / RIS),规范化字段并分配稳定 ID(ref-001 ...)
  dedup     按优先级判据去重合并,输出 merge_decisions 与 uncertainty 标记
  format    按 GB/T 7714-2015(顺序编码制/著者-出版年制)或 APA 7th 渲染文献条目
  renumber  扫描正文中 [ref-XXX] 标记,按首次出现顺序重排为顺序编码制 [1],[2] ...
  check     校验正文-文献表一致性(悬空引用、未被引用条目、编号连续性、缺字段)
  run       串联 load→dedup→(renumber)→format→check,产出完整 result.json

示例:
  python3 ref_toolkit.py run --library library.json --manuscript draft.md \
      --style gbt7714 --scheme numeric --outdir out/
"""
import argparse
import json
import os
import re
import sys
import unicodedata

# ---------------------------------------------------------------------------
# 字段规范化
# ---------------------------------------------------------------------------

TYPE_ALIASES = {
    "journal": "journal", "article": "journal", "journal-article": "journal",
    "j": "journal", "jour": "journal", "article-journal": "journal",
    "conference": "conference", "inproceedings": "conference",
    "proc": "conference", "conf": "conference", "c": "conference",
    "preprint": "preprint", "arxiv": "preprint", "workingpaper": "preprint",
    "book": "book", "monograph": "book", "m": "book",
    "incollection": "contribution", "inbook": "contribution",
    "chapter": "contribution", "contribution": "contribution",
    "thesis": "thesis", "phdthesis": "thesis", "mastersthesis": "thesis",
    "d": "thesis",
    "report": "report", "techreport": "report", "r": "report",
    "patent": "patent", "p": "patent",
    "standard": "standard", "s": "standard",
    "newspaper": "newspaper", "news": "newspaper", "n": "newspaper",
    "electronic": "electronic", "webpage": "electronic", "online": "electronic",
    "eb": "electronic", "misc": "electronic",
}

GB_TYPE_CODE = {
    "journal": "J", "conference": "C", "book": "M", "contribution": "M",
    "thesis": "D", "report": "R", "patent": "P", "standard": "S",
    "newspaper": "N", "electronic": "EB", "preprint": "EB",
}

# 不得合并的类型对(借鉴 OpenAlex 的"永不同一作品"规则):会议版与期刊版、
# 学位论文与其衍生期刊论文、图书与其章节等,无标识符关联时一律不合并。
NEVER_MERGE_TYPE_PAIRS = {
    frozenset({"journal", "conference"}),
    frozenset({"journal", "thesis"}),
    frozenset({"book", "contribution"}),
    frozenset({"journal", "contribution"}),
    frozenset({"conference", "contribution"}),
}

CJK_RE = re.compile(r"[一-鿿぀-ヿ가-힯]")
DOI_RE = re.compile(r"10\.\d{4,9}/\S+", re.I)
ARXIV_RE = re.compile(r"(?:arxiv[:\s]*)?(\d{4}\.\d{4,5}(?:v\d+)?)", re.I)
YEAR_RE = re.compile(r"(19|20)\d{2}")


def is_cjk(text):
    return bool(text) and bool(CJK_RE.search(text))


def norm_doi(doi):
    if not doi:
        return ""
    doi = str(doi).strip().lower()
    doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", doi)
    doi = re.sub(r"^doi[:\s]*", "", doi)
    return doi.rstrip(".")


def norm_arxiv(value):
    if not value:
        return ""
    m = ARXIV_RE.search(str(value))
    return m.group(1) if m else ""


def norm_text(text):
    """题名归一化:NFKD、小写、去标点、压缩空白。"""
    if not text:
        return ""
    text = unicodedata.normalize("NFKD", str(text)).lower()
    text = re.sub(r"[^0-9a-z一-鿿぀-ヿ가-힯]+", " ", text)
    return " ".join(text.split())


def title_sim(a, b):
    ta, tb = set(norm_text(a).split()), set(norm_text(b).split())
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def parse_author(raw):
    """把 'Family, Given'、'Given Family' 或中文姓名解析为 {family, given}。"""
    raw = re.sub(r"\s+", " ", str(raw).strip().strip("{}"))
    if not raw:
        return {"family": "", "given": "", "raw": raw}
    if is_cjk(raw):
        return {"family": raw, "given": "", "raw": raw}
    if "," in raw:
        fam, _, given = raw.partition(",")
        return {"family": fam.strip(), "given": given.strip(), "raw": raw}
    parts = raw.split()
    return {"family": parts[-1], "given": " ".join(parts[:-1]), "raw": raw}


def author_key(author):
    return norm_text(author.get("family", ""))


def first_author_key(rec):
    return author_key(rec["authors"][0]) if rec.get("authors") else ""


def normalize_record(rec, idx):
    """把任意来源的记录规范为统一字段;分配稳定 ID。"""
    out = {
        "id": rec.get("id") or f"ref-{idx:03d}",
        "type": TYPE_ALIASES.get(str(rec.get("type", "")).strip().lower(), "journal"),
        "title": str(rec.get("title", "")).strip(),
        "authors": [],
        "year": str(rec.get("year", "")).strip()[:4],
        "date": str(rec.get("date", "")).strip(),
        "venue": str(rec.get("venue") or rec.get("journal") or rec.get("booktitle", "")).strip(),
        "volume": str(rec.get("volume", "")).strip(),
        "issue": str(rec.get("issue") or rec.get("number", "")).strip(),
        "pages": str(rec.get("pages", "")).replace("—", "-").replace("–", "-").strip(),
        "publisher": str(rec.get("publisher", "")).strip(),
        "address": str(rec.get("address") or rec.get("place", "")).strip(),
        "doi": norm_doi(rec.get("doi", "")),
        "arxiv": norm_arxiv(rec.get("arxiv") or rec.get("eprint", "")),
        "pmid": str(rec.get("pmid", "")).strip(),
        "url": str(rec.get("url", "")).strip(),
        "is_preprint_of": str(rec.get("is_preprint_of") or rec.get("is-preprint-of", "")).strip(),
        "is_version_of": str(rec.get("is_version_of") or rec.get("is-version-of", "")).strip(),
        "status": "active",
        "flags": [],
        "source_ids": rec.get("source_ids") or [rec.get("id") or f"ref-{idx:03d}"],
    }
    raw_authors = rec.get("authors") or rec.get("author") or []
    if isinstance(raw_authors, str):
        raw_authors = [a.strip() for a in re.split(r"\s*(?:;| and )\s*", raw_authors) if a.strip()]
    out["authors"] = [parse_author(a) if isinstance(a, str) else
                      {"family": a.get("family", a.get("last", "")), "given": a.get("given", a.get("first", "")), "raw": a.get("raw", "")}
                      for a in raw_authors]
    if not out["year"]:
        m = YEAR_RE.search(out["date"])
        out["year"] = m.group(0) if m else ""
    # arXiv DOI (10.48550/arXiv.xxxx) 同时回填 arxiv 字段
    if out["doi"].startswith("10.48550/arxiv.") and not out["arxiv"]:
        out["arxiv"] = norm_arxiv(out["doi"])
    if not out["arxiv"] and "arxiv.org" in out["url"]:
        out["arxiv"] = norm_arxiv(out["url"])
    if out["arxiv"] and out["type"] in ("journal", "electronic"):
        # arXiv DOI(10.48550/arXiv.*)或刊名含 arXiv 的记录实为预印本,纠正类型而非误作期刊论文
        if not out["doi"] or out["doi"].startswith("10.48550/arxiv.") or \
                re.search(r"arxiv", out["venue"], re.I):
            out["type"] = "preprint"
    if not out["doi"]:
        out["flags"].append("identifier_missing")
    return out


# ---------------------------------------------------------------------------
# 输入解析:JSON / BibTeX / RIS
# ---------------------------------------------------------------------------

def load_library(path):
    ext = os.path.splitext(path)[1].lower()
    text = open(path, encoding="utf-8-sig").read()
    if ext in (".bib", ".bibtex"):
        raw = parse_bibtex(text)
    elif ext == ".ris":
        raw = parse_ris(text)
    else:
        data = json.loads(text)
        if isinstance(data, dict):
            data = data.get("references") or data.get("records") or data.get("library") or [data]
        raw = data
    return [normalize_record(r, i + 1) for i, r in enumerate(raw)]


def parse_bibtex(text):
    entries = []
    for m in re.finditer(r"@(\w+)\s*[{(]\s*([^,]+),([\s\S]*?)\n?\s*}\s*(?=@|\Z)", text):
        etype, key, body = m.group(1), m.group(2).strip(), m.group(3)
        rec = {"type": etype.lower(), "citekey": key}
        for fm in re.finditer(r"(\w+)\s*=\s*[\{\"]([\s\S]*?)[}\"]\s*,?\s*(?=\w+\s*=|$)", body):
            field, val = fm.group(1).lower(), re.sub(r"\s+", " ", fm.group(2)).strip()
            if field == "author":
                rec["authors"] = val
            elif field == "journal":
                rec["venue"] = val
            elif field == "booktitle":
                rec["venue"] = val
                rec["type"] = "conference"
            else:
                rec[field] = val
        entries.append(rec)
    return entries


RIS_MAP = {"TY": "type", "TI": "title", "T1": "title", "JO": "venue", "JF": "venue",
           "T2": "venue", "PY": "year", "Y1": "date", "VL": "volume", "IS": "issue",
           "SP": "pages", "EP": "_endpage", "DO": "doi", "UR": "url", "PB": "publisher",
           "CY": "address", "ID": "id"}


def parse_ris(text):
    records, rec = [], None
    for line in text.splitlines():
        m = re.match(r"^([A-Z0-9]{2})  - (.*)$", line)
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "TY":
            rec = {"type": val.lower()}
        elif tag == "ER":
            if rec is not None:
                records.append(rec)
            rec = None
        elif rec is not None:
            if tag in ("AU", "A1"):
                rec.setdefault("authors", []).append(val)
            elif tag in RIS_MAP:
                rec[RIS_MAP[tag]] = val
    if rec is not None:
        records.append(rec)
    for r in records:
        if r.get("_endpage"):
            r["pages"] = f"{r.get('pages', '')}-{r.pop('_endpage')}"
    return records


# ---------------------------------------------------------------------------
# 去重合并(优先级判据,见 references/dedup-rules.md)
# ---------------------------------------------------------------------------

def dedup(records):
    """返回 (合并后记录, merge_decisions, uncertainties)。保守原则:拿不准就分开。"""
    decisions, uncertainties = [], []
    parent = {r["id"]: r["id"] for r in records}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b, reason, confidence):
        ra, rb = find(a), find(b)
        if ra == rb:
            return
        # 保留更"正式"的记录为代表:有 DOI 优先,类型优先级 journal>conference>book>preprint
        rank = {"journal": 0, "conference": 1, "book": 2, "contribution": 3,
                "report": 4, "thesis": 5, "preprint": 6, "electronic": 7}
        rec_a = by_id[ra]
        rec_b = by_id[rb]
        keep, drop = (ra, rb) if (rank.get(rec_a["type"], 9), not rec_a["doi"]) <= \
                                 (rank.get(rec_b["type"], 9), not rec_b["doi"]) else (rb, ra)
        parent[drop] = keep
        decisions.append({"kept_id": keep, "merged_ids": [drop],
                          "reason": reason, "confidence": confidence,
                          "source_ids": [keep, drop]})

    by_id = {r["id"]: r for r in records}
    # ① 共享标识符 → 必须合并
    for field, key in (("doi", "DOI 完全相同"), ("arxiv", "arXiv ID 相同"), ("pmid", "PubMed ID 相同")):
        seen = {}
        for r in records:
            v = r[field]
            if not v:
                continue
            if v in seen:
                union(seen[v], r["id"], f"必须合并:{key}({v})", "certain")
            else:
                seen[v] = r["id"]
    # ② 声明的版本关系 → 合并
    for r in records:
        for link_field, label in (("is_preprint_of", "is-preprint-of"), ("is_version_of", "is-version-of")):
            target = r[link_field]
            if not target:
                continue
            tid = target if target in by_id else None
            if tid is None:
                tnorm = norm_doi(target)
                tid = next((o["id"] for o in records if o["doi"] and o["doi"] == tnorm), None)
            if tid and tid != r["id"]:
                if norm_doi(target) and by_id[tid]["doi"] and by_id[tid]["doi"] != norm_doi(target):
                    uncertainties.append({
                        "type": "doi_conflict",
                        "records": [r["id"], tid],
                        "detail": f"记录 {r['id']} 声明 {label}({target}),但与目标记录 DOI 冲突,未合并"})
                else:
                    union(r["id"], tid, f"可以合并:声明了 {label} 关系({target})", "declared")
    # ③ DOI 不同但标题与作者完全一致、年份差 ≤1 → 疑似预印本/正式版,合并并标记
    # ④ 仅标题相似但无标识符关联 → 不合并,标记人工确认
    actives = [r for r in records]
    for i in range(len(actives)):
        for j in range(i + 1, len(actives)):
            a, b = actives[i], actives[j]
            if find(a["id"]) == find(b["id"]):
                continue
            sim = title_sim(a["title"], b["title"])
            if sim < 0.85:
                continue
            same_first = first_author_key(a) and first_author_key(a) == first_author_key(b)
            try:
                year_gap = abs(int(a["year"]) - int(b["year"])) if a["year"] and b["year"] else 99
            except ValueError:
                year_gap = 99
            # 永不同一作品的类型对,无标识符关联时不合并
            if frozenset({a["type"], b["type"]}) in NEVER_MERGE_TYPE_PAIRS and not (
                    a["doi"] and a["doi"] == b["doi"]):
                uncertainties.append({
                    "type": "suspected_duplicate_not_merged",
                    "records": [a["id"], b["id"]],
                    "detail": f"标题相似度 {sim:.2f},但类型组合({a['type']} vs {b['type']})按规则不得合并;"
                              f"无标识符关联,需人工确认"})
                continue
            if a["doi"] and b["doi"] and a["doi"] != b["doi"]:
                if sim >= 0.97 and same_first and year_gap <= 1:
                    union(a["id"], b["id"],
                          "可以合并:DOI 不同但标题与第一作者完全一致且年份差 ≤1"
                          "(疑似同一文献的预印本/正式版,已合并)", "high")
                else:
                    uncertainties.append({
                        "type": "doi_conflict",
                        "records": [a["id"], b["id"]],
                        "detail": f"标题相似度 {sim:.2f} 但 DOI 冲突({a['doi']} vs {b['doi']}),未合并"})
                continue
            if sim >= 0.97 and same_first and year_gap <= 1:
                union(a["id"], b["id"],
                      "可以合并:标题与第一作者完全一致且年份差 ≤1(疑似重复版本,已合并)", "high")
            else:
                reason = []
                if not same_first:
                    reason.append("作者不同")
                if year_gap > 1:
                    reason.append(f"年份差 {year_gap}")
                if sim < 0.97:
                    reason.append(f"标题相似度 {sim:.2f} 低于阈值 0.97")
                uncertainties.append({
                    "type": "suspected_duplicate_not_merged",
                    "records": [a["id"], b["id"]],
                    "detail": f"疑似重复,未合并({';'.join(reason)}),需人工确认"})

    merged = {}
    for r in records:  # 第一遍:建立所有保留条目(被合并记录可能先出现)
        root = find(r["id"])
        if root == r["id"]:
            merged[root] = r
    for r in records:  # 第二遍:把被合并记录的信息补入保留条目
        root = find(r["id"])
        if root != r["id"]:
            keeper = merged[root]
            keeper["source_ids"] = sorted(set(keeper["source_ids"]) | {r["id"]} | set(r["source_ids"]))
            for f in ("doi", "arxiv", "pmid", "venue", "volume", "issue", "pages", "year",
                      "publisher", "address", "url"):
                if not keeper[f] and r[f]:
                    keeper[f] = r[f]
            keeper["flags"] = sorted(set(keeper["flags"]) | set(r["flags"]) - {"identifier_missing"}
                                     if keeper["doi"] else set(keeper["flags"]) | set(r["flags"]))
    kept = sorted(merged.values(), key=lambda r: r["id"])
    if not decisions and not uncertainties:
        decisions.append({"kept_id": None, "merged_ids": [], "reason": "未发现重复记录",
                          "confidence": "n/a", "source_ids": []})
    redirect = {r["id"]: find(r["id"]) for r in records if find(r["id"]) != r["id"]}
    return kept, decisions, uncertainties, redirect


# ---------------------------------------------------------------------------
# 文献条目渲染:GB/T 7714-2015 与 APA 7th
# ---------------------------------------------------------------------------

def render_authors_gbt(authors):
    """GB/T 7714 8.1:≤3 名全录;>3 名录前 3 名加 ', 等' / ', et al.'。"""
    def one(a):
        if is_cjk(a["raw"] or a["family"]):
            return a["raw"] or a["family"]
        initials = "".join(p[0].upper() for p in re.split(r"[\s\-.]+", a["given"]) if p)
        return f"{a['family'].upper()} {initials}".strip()
    if not authors:
        return "佚名"
    cjk = is_cjk(authors[0].get("raw", "") or authors[0].get("family", ""))
    shown = [one(a) for a in authors[:3]]
    if len(authors) > 3:
        return ", ".join(shown) + (", 等" if cjk else ", et al.")
    return ", ".join(shown)


def render_authors_apa(authors):
    def one(a):
        if is_cjk(a["raw"] or a["family"]):
            return a["raw"] or a["family"]
        initials = ". ".join(p[0].upper() for p in re.split(r"[\s\-.]+", a["given"]) if p)
        return f"{a['family']}, {initials}." if initials else a["family"]
    if not authors:
        return "Anonymous"
    if len(authors) <= 20:
        names = [one(a) for a in authors]
        return ", ".join(names[:-1]) + (", & " + names[-1] if len(names) > 1 else names[0])
    names = [one(a) for a in authors[:19]]
    return ", ".join(names) + ", ... " + one(authors[-1])


def vol_issue_pages(rec):
    s = ""
    if rec["year"] or rec["volume"] or rec["issue"]:
        s = rec["year"]
        if rec["volume"]:
            s += f", {rec['volume']}"
        if rec["issue"]:
            s += f"({rec['issue']})"
    if rec["pages"]:
        s += f": {rec['pages']}" if s else rec["pages"]
    return s


def _clean(s):
    return re.sub(r"\.{2,}", ".", s.replace("..", "."))


def format_gbt7714(rec, access_date=None):
    a = render_authors_gbt(rec["authors"])
    t, typ = rec["title"], rec["type"]
    code = GB_TYPE_CODE.get(typ, "Z")
    online = bool(rec["url"]) and typ not in ("journal", "conference", "contribution") or \
             (typ == "preprint")
    tag = f"[{code}/OL]" if online else f"[{code}]"
    # GB/T 7714 第 8.7 条:获取和访问路径中已含 DOI 时可省略 DOI 项
    doi_part = f" DOI:{rec['doi']}." if rec["doi"] and rec["doi"] not in rec["url"].lower() else ""
    cited = f"[{access_date}]" if access_date else ""
    return _clean(_format_gbt7714_raw(rec, a, t, typ, code, online, tag, doi_part, cited))


def _format_gbt7714_raw(rec, a, t, typ, code, online, tag, doi_part, cited):
    if typ == "journal":
        s = f"{a}. {t}[J]. {rec['venue']}, {vol_issue_pages(rec)}."
        if rec["url"] and not rec["venue"]:
            s = f"{a}. {t}[J/OL]. {vol_issue_pages(rec)}. {rec['url']}."
        return re.sub(r"\.\.", ".", s) + doi_part
    if typ == "conference":
        loc = f"{rec['address']}: {rec['publisher']}, " if rec["address"] or rec["publisher"] else ""
        s = f"{a}. {t}[C]. {loc}{rec['year']}"
        s += f": {rec['pages']}." if rec["pages"] else "."
        if rec["venue"]:
            s = f"{a}. {t}[C]//{rec['venue']}. {loc}{rec['year']}"
            s += f": {rec['pages']}." if rec["pages"] else "."
        return s + doi_part
    if typ == "contribution":
        loc = f"{rec['address']}: {rec['publisher']}, " if rec["address"] or rec["publisher"] else ""
        s = f"{a}. {t}[M]//{rec['venue']}. {loc}{rec['year']}"
        s += f": {rec['pages']}." if rec["pages"] else "."
        return s + doi_part
    if typ == "book":
        loc = f"{rec['address']}: {rec['publisher']}, " if rec["address"] or rec["publisher"] else ""
        s = f"{a}. {t}{tag}. {loc}{rec['year']}"
        s += f": {rec['pages']}." if rec["pages"] else "."
        return s + (f" {rec['url']}." if online and rec["url"] else "") + doi_part
    if typ == "thesis":
        loc = f"{rec['address']}: {rec['publisher']}, " if rec["address"] or rec["publisher"] else ""
        return f"{a}. {t}[D]. {loc}{rec['year']}." + doi_part
    if typ == "report":
        loc = f"{rec['address']}: {rec['publisher']}, " if rec["address"] or rec["publisher"] else ""
        return f"{a}. {t}[R]. {loc}{rec['year']}." + doi_part
    if typ == "patent":
        return f"{a}. {t}[P]. {rec['date'] or rec['year']}." + doi_part
    if typ == "newspaper":
        return f"{a}. {t}[N]. {rec['venue']}, {rec['date'] or rec['year']}." + doi_part
    if typ == "preprint":
        url = rec["url"] or (f"https://arxiv.org/abs/{rec['arxiv']}" if rec["arxiv"] else "")
        return f"{a}. {t}[EB/OL]. ({rec['date'] or rec['year']}){cited}. {url}." + doi_part
    # electronic / 其他
    return f"{a}. {t}{tag}. ({rec['date'] or rec['year']}){cited}. {rec['url']}.".rstrip() + doi_part


def format_apa7(rec):
    a = render_authors_apa(rec["authors"])
    year = rec["year"] or "n.d."
    t = rec["title"]
    doi_part = f" https://doi.org/{rec['doi']}" if rec["doi"] else \
               (f" {rec['url']}" if rec["url"] else "")
    if rec["type"] == "journal":
        vi = rec["volume"] or ""
        if rec["issue"]:
            vi += f"({rec['issue']})"
        vi = f", {vi}" if vi else ""
        pg = f", {rec['pages']}" if rec["pages"] else ""
        return f"{a} ({year}). {t}. {rec['venue']}{vi}{pg}.{doi_part}"
    if rec["type"] == "conference":
        return f"{a} ({year}). {t} [Paper presentation]. {rec['venue']}.{doi_part}"
    if rec["type"] == "preprint":
        repo = "arXiv" if rec["arxiv"] else "Preprint"
        return f"{a} ({year}). {t}. {repo}.{doi_part}"
    if rec["type"] == "book":
        return f"{a} ({year}). {t}. {rec['publisher']}.{doi_part}"
    return f"{a} ({year}). {t}. {rec['venue'] or rec['publisher']}.{doi_part}"


def format_all(records, style="gbt7714", order=None, access_date=None):
    def fmt(r):
        return format_gbt7714(r, access_date=access_date) if style.startswith("gbt") \
            else format_apa7(r)
    recs = {r["id"]: r for r in records}
    ordered = [recs[i] for i in order if i in recs] if order else records
    return [{"id": r["id"], "formatted": fmt(r), "source_records": r["source_ids"],
             "flags": r["flags"]} for r in ordered if r.get("status") == "active"]


# ---------------------------------------------------------------------------
# 编号连锁更新:稳定 ID ↔ 顺序编码制
# ---------------------------------------------------------------------------

CITE_RE = re.compile(r"\[((?:ref-\d+(?:\s*[,;]\s*ref-\d+)*)|removed:ref-\d+)\]")


def apply_redirect(manuscript, redirect):
    """把正文中引用被合并 ID 的标记改写为其保留 ID,并返回改写记录。"""
    if not redirect:
        return manuscript, []
    changes = []

    def repl(m):
        ids = [x.strip() for x in re.split(r"[,;]", m.group(1))]
        new = []
        for i in ids:
            tgt = redirect.get(i, i)
            if tgt != i:
                changes.append({"type": "citation_remapped",
                                "detail": f"正文引用 {i} 已随合并改写为保留 ID {tgt}",
                                "reason": "被合并 ID 的引用解析到其保留条目,引用不失效"})
            if tgt not in new:  # 合并后同一处可能出现重复 ID,去重
                new.append(tgt)
        return "[" + ",".join(new) + "]"

    text = CITE_RE.sub(repl, manuscript)
    seen, unique = set(), []
    for c in changes:
        if c["detail"] not in seen:
            seen.add(c["detail"])
            unique.append(c)
    return text, unique


def renumber(manuscript, records, scheme="numeric"):
    """scheme='numeric'(顺序编码制):按正文首次出现顺序把 [ref-XXX] 重排为 [1]/[1,3]/[2-4];
    scheme='stable':保留 [ref-XXX] 标记,仅按 ID 数值排序输出文献表。"""
    order, changes = [], []
    valid = {r["id"] for r in records if r.get("status") == "active"}

    def repl(m):
        raw = [x.strip() for x in re.split(r"[,;]", m.group(1))]
        ids = [i for i in raw if i in valid]
        if not ids:
            return m.group(0)  # 悬空引用原样保留,交 check 标记,不伪造编号
        for i in ids:
            if i not in order:
                order.append(i)
        if scheme == "stable":
            return "[" + ",".join(ids) + "]"
        nums = sorted(order.index(i) + 1 for i in ids)
        # 连续序号压缩为起讫区间(GB/T 7714 10.1.2)
        runs, start = [], None
        for k, n in enumerate(nums):
            if start is None:
                start = prev = n
            elif n == prev + 1:
                prev = n
            else:
                runs.append((start, prev))
                start = prev = n
        runs.append((start, prev))
        return "[" + ",".join(f"{a}-{b}" if a != b else str(a) for a, b in runs) + "]"

    new_text = CITE_RE.sub(repl, manuscript)
    if scheme == "numeric":
        changes.append({"type": "numbering_updated", "detail":
                        f"按正文首次出现顺序重排 {len(order)} 条引用为顺序编码制",
                        "reason": "任务要求顺序编码制/GB/T 7714 数字标注"})
    return new_text, order, changes


UNRESOLVED_RE = re.compile(r"\[\?\]")


def check_consistency(manuscript, records, cited_ids):
    active = {r["id"] for r in records if r.get("status") == "active"}
    issues = []
    for m in UNRESOLVED_RE.finditer(manuscript):
        start = max(0, manuscript.rfind("\n", 0, m.start()) + 1)
        sent = manuscript[start:m.start()].strip()[-80:]
        issues.append({"type": "unresolved_citation", "id": None,
                       "detail": f"存在未解析的引用占位符 [?],需人工确认来源;"
                                 f"所在句:「{sent}」"})
    for cid in CITE_RE.findall(manuscript):
        for i in re.split(r"[,;]", cid):
            i = i.strip()
            if i.startswith("removed:"):
                continue
            if i not in active:
                issues.append({"type": "dangling_citation", "id": i,
                               "detail": f"正文引用了文献库中不存在的 ID {i},"
                                         f"不自动创建虚假条目,需人工处理"})
    uncited = sorted(active - set(cited_ids))
    for u in uncited:
        issues.append({"type": "uncited_reference", "id": u,
                       "detail": f"文献 {u} 在文献库中但正文未引用"})
    for r in records:
        missing = [f for f in ("title", "year") if not r.get(f)] + \
                  (["authors"] if not r.get("authors") else [])
        if r["type"] == "journal":
            if not r.get("venue"):
                missing.append("venue")
            if not r.get("volume") and not r.get("issue"):
                missing.append("volume/issue")
        if r["type"] in ("journal", "conference", "contribution") and not r.get("pages"):
            missing.append("pages")
        if r["type"] in ("conference", "contribution") and not r.get("publisher"):
            missing.append("publisher")
        if missing and r.get("status") == "active":
            issues.append({"type": "field_missing", "id": r["id"],
                           "detail": f"记录缺少字段:{', '.join(missing)}"
                                     f"(按 GB/T 7714 第 4 章该项目应著录,请补充或确认)"})
    return issues


# ---------------------------------------------------------------------------
# 子命令入口
# ---------------------------------------------------------------------------

def cmd_load(args):
    records = load_library(args.library)
    json.dump({"records": records}, sys.stdout, ensure_ascii=False, indent=2)


def cmd_dedup(args):
    records = load_library(args.library)
    kept, decisions, uncertainties, redirect = dedup(records)
    json.dump({"records": kept, "merge_decisions": decisions,
               "uncertainties": uncertainties, "redirect": redirect},
              sys.stdout, ensure_ascii=False, indent=2)


def cmd_format(args):
    records = load_library(args.library)
    if not args.no_dedup:
        records, decisions, uncertainties, _redirect = dedup(records)
    else:
        decisions, uncertainties = [], []
    order = None
    if args.manuscript:
        text = open(args.manuscript, encoding="utf-8").read()
        _, order, _ = renumber(text, records, scheme=args.scheme)
    entries = format_all(records, style=args.style, order=order,
                         access_date=args.access_date)
    json.dump({"reference_list": entries, "merge_decisions": decisions,
               "uncertainties": uncertainties}, sys.stdout, ensure_ascii=False, indent=2)


def cmd_renumber(args):
    records = load_library(args.library)
    text = open(args.manuscript, encoding="utf-8").read()
    new_text, order, changes = renumber(text, records, scheme=args.scheme)
    json.dump({"manuscript": new_text, "citation_order": order,
               "changes": changes}, sys.stdout, ensure_ascii=False, indent=2)


def cmd_check(args):
    records = load_library(args.library)
    records, _decisions, _unc, redirect = dedup(records)
    text = open(args.manuscript, encoding="utf-8").read()
    text, _remap = apply_redirect(text, redirect)
    _, order, _ = renumber(text, records, scheme="stable")
    issues = check_consistency(text, records, order)
    json.dump({"ok": not any(i["type"] == "dangling_citation" for i in issues),
               "issues": issues}, sys.stdout, ensure_ascii=False, indent=2)
    if any(i["type"] == "dangling_citation" for i in issues):
        sys.exit(1)


def cmd_run(args):
    os.makedirs(args.outdir, exist_ok=True)
    case_id = "unknown-case"
    if args.case_id:
        case_id = args.case_id
    uncertainties, changes = [], []
    # 1. load
    records = load_library(args.library)
    changes.append({"type": "library_loaded", "detail": f"载入并规范化 {len(records)} 条记录",
                    "reason": "统一字段并分配稳定 ID"})
    # 2. dedup
    kept, merge_decisions, dedup_unc, redirect = dedup(records)
    uncertainties.extend(dedup_unc)
    for d in merge_decisions:
        if d["merged_ids"]:
            changes.append({"type": "ref_merged",
                            "detail": f"{d['merged_ids']} 并入 {d['kept_id']}",
                            "reason": d["reason"]})
    for r in kept:
        if "identifier_missing" in r["flags"]:
            uncertainties.append({"type": "identifier_missing", "id": r["id"],
                                  "detail": f"记录 {r['id']} 缺少 DOI,不因此拒绝合并,"
                                            f"但标记 identifier_missing 提示合并置信度受限"})
    # 3. renumber(若提供稿件)
    new_text, order = "", None
    if args.manuscript:
        text = open(args.manuscript, encoding="utf-8").read()
        text, remap_changes = apply_redirect(text, redirect)
        changes.extend(remap_changes)
        new_text, order, rn_changes = renumber(text, kept, scheme=args.scheme)
        changes.extend(rn_changes)
        changes.append({"type": "citation_inserted",
                        "detail": f"正文共定位 {len(order)} 个引用位点",
                        "reason": "扫描 [ref-XXX] 稳定标记;插入位置由 SKILL.md 引用插入规则人工/模型确定"})
        with open(os.path.join(args.outdir, "manuscript.md"), "w", encoding="utf-8") as f:
            f.write(new_text)
    # 4. format
    entries = format_all(kept, style=args.style, order=order,
                         access_date=args.access_date)
    with open(os.path.join(args.outdir, "reference_list.txt"), "w", encoding="utf-8") as f:
        for k, e in enumerate(entries, 1):
            prefix = f"[{k}] " if args.scheme == "numeric" and order else ""
            f.write(prefix + e["formatted"] + "\n")
    # 5. check
    issues = check_consistency(new_text, kept, order or []) if args.manuscript else []
    uncertainties.extend(issues)
    dangling = [i for i in issues if i["type"] == "dangling_citation"]
    status = "partial" if (dangling or
                           any(u["type"] in ("doi_conflict", "unresolved_citation")
                               for u in uncertainties)) else "ok"
    result = {
        "case_id": case_id,
        "manuscript": new_text or None,
        "reference_list": entries,
        "changes": changes,
        "merge_decisions": merge_decisions,
        "status": status,
        "uncertainties": uncertainties,
    }
    with open(os.path.join(args.outdir, "result.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(json.dumps({"status": status, "outdir": args.outdir,
                      "refs": len(entries), "merges": sum(1 for d in merge_decisions if d["merged_ids"]),
                      "uncertainties": len(uncertainties)}, ensure_ascii=False))
    if dangling:
        sys.exit(1)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def base(name, help_):
        p = sub.add_parser(name, help=help_)
        p.add_argument("--library", required=True, help="文献库文件(.json/.bib/.ris)")
        return p

    base("load", "规范化文献库并分配稳定 ID").set_defaults(fn=cmd_load)

    base("dedup", "按优先级判据去重合并").set_defaults(fn=cmd_dedup)

    p = base("format", "渲染文献条目")
    p.add_argument("--style", default="gbt7714", choices=["gbt7714", "apa7"])
    p.add_argument("--scheme", default="numeric", choices=["numeric", "stable"])
    p.add_argument("--manuscript", help="提供稿件时按正文引用顺序排序")
    p.add_argument("--access-date", help="电子资源引用日期(YYYY-MM-DD,GB/T 7714)")
    p.add_argument("--no-dedup", action="store_true")
    p.set_defaults(fn=cmd_format)

    p = base("renumber", "编号连锁更新")
    p.add_argument("--manuscript", required=True)
    p.add_argument("--scheme", default="numeric", choices=["numeric", "stable"])
    p.set_defaults(fn=cmd_renumber)

    p = base("check", "一致性校验")
    p.add_argument("--manuscript", required=True)
    p.set_defaults(fn=cmd_check)

    p = base("run", "全流程:load→dedup→renumber→format→check")
    p.add_argument("--manuscript")
    p.add_argument("--style", default="gbt7714", choices=["gbt7714", "apa7"])
    p.add_argument("--scheme", default="numeric", choices=["numeric", "stable"])
    p.add_argument("--case-id")
    p.add_argument("--access-date", help="电子资源引用日期(YYYY-MM-DD,GB/T 7714)")
    p.add_argument("--outdir", required=True)
    p.set_defaults(fn=cmd_run)

    args = ap.parse_args()
    try:
        args.fn(args)
    except (OSError, json.JSONDecodeError, KeyError, ValueError) as e:
        print(json.dumps({"status": "error", "error": f"{type(e).__name__}: {e}"},
                         ensure_ascii=False), file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
