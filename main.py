#!/usr/bin/env python3
# main.py
import os, re, json, time, argparse, unicodedata, requests
from urllib.parse import urlencode, urljoin
from pathlib import Path
from typing import List, Dict, Any

import pandas as pd
from bs4 import BeautifulSoup
from tqdm import tqdm
from tenacity import retry, wait_exponential, stop_after_attempt
from rapidfuzz import fuzz, process
from dotenv import load_dotenv

from deepseek_enrichment import summarize_row, categorize_row

load_dotenv()

DATA_RAW = Path("data/raw")
DATA_ENR = Path("data/enriched")
DATA_RAW.mkdir(parents=True, exist_ok=True)
DATA_ENR.mkdir(parents=True, exist_ok=True)

OPENALEX_BASE = "https://api.openalex.org"

# ---------- HTTP session with browser UA ----------
SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/119.0.0.0 Safari/537.36"
})

# ---------- utilities ----------
def _norm_title(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").lower().strip()
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    s = re.sub(r"\s+", " ", s)
    return s

YEAR_RE = re.compile(r"(19|20)\d{2}")

def _clean_nans(df: pd.DataFrame) -> pd.DataFrame:
    """
    Replace pandas NaN with empty strings for selected text columns, and
    remove literal 'nan' strings created by prior bad casts.
    """
    text_cols = ["title","title_norm","abstract","url","doi","openalex_id",
                 "summary","topic","methods","domain","match_group"]
    for col in text_cols:
        if col in df.columns:
            df[col] = df[col].astype(str)
            df[col] = df[col].replace({"nan": "", "None": "", "NaN": ""})
            df[col] = df[col].fillna("")
    # Fix year dtype cleanly
    if "year" in df.columns:
        df["year"] = pd.to_numeric(df["year"], errors="coerce").astype("Int64")
    return df

# ---------- EXTRACT ----------
@retry(wait=wait_exponential(min=1, max=16), stop=stop_after_attempt(4))
def fetch_openalex_works(topic: str, max_records: int = 200) -> List[Dict[str, Any]]:
    """Search works by topic, paged. Simple page-based pagination (per-page up to 200)."""
    out, page, per_page = [], 1, 200
    while len(out) < max_records:
        params = {"search": topic, "page": page, "per-page": per_page}
        url = f"{OPENALEX_BASE}/works?{urlencode(params)}"
        r = SESSION.get(url, timeout=60)
        r.raise_for_status()
        data = r.json()
        results = data.get("results", [])
        if not results:
            break
        out.extend(results)
        page += 1
        time.sleep(0.2)
        if len(results) < per_page:
            break
    return out[:max_records]

def scrape_autolab_publications(lab_url: str) -> list[dict]:
    """
    Berkeley AUTOLAB publications (strict).
    Keep only items that look like actual papers:
      - must have a year (1980–current)
      - must have a usable URL (prefer .pdf; else path under /assets/publications or /papers)
      - title from emphasized tag in the same row; sensible fallbacks
    Skip:
      - section/category headers (short Title Case like "Safety, Security, Privacy")
      - contribution sentences ("we propose...", "we design...")
      - rows with no useful link
      - obvious auxiliary links (PDF/Bib/Bibtex/Project/Code...)
    """
    AUX = {"pdf", "bib", "bibtex", "abstract", "supplement", "project", "code", "slides", "demo", "website"}
    VALID_URL_HINTS = (".pdf", "/pdf", "/assets/publications/", "/papers/")
    CURRENT_YEAR = pd.Timestamp.now().year

    resp = SESSION.get(lab_url, timeout=60)
    resp.raise_for_status()
    html = resp.text
    (DATA_RAW / "autolab_publications_raw.html").write_text(html, encoding="utf-8")

    soup = BeautifulSoup(html, "lxml")

    # Candidate rows: <li> and <tr>
    rows = []
    rows += soup.select("ul li, ol li")
    rows += soup.select("table tr")

    def extract_year(text: str, anchors) -> str:
        m = YEAR_RE.search(text or "")
        if m:
            y = int(m.group(0))
            if 1980 <= y <= CURRENT_YEAR + 1:
                return str(y)
        # fallback: check hrefs
        for a in anchors:
            h = a.get("href", "")
            m = re.search(r"\b(19|20)\d{2}\b", h)
            if m:
                y = int(m.group(0))
                if 1980 <= y <= CURRENT_YEAR + 1:
                    return str(y)
        return ""

    def looks_like_header(title: str) -> bool:
        # short, Title Case, 2–6 words, no punctuation => likely a section header
        w = title.strip().split()
        if not (2 <= len(w) <= 6):
            return False
        if any(ch in title for ch in [":", ".", ",", ";", "—"]):
            return False
        # Title Case heuristic: most words capitalized (ignore stopwords)
        caps = sum(1 for t in w if t[:1].isupper())
        return caps >= max(2, int(0.7 * len(w)))

    items = []
    for row in rows:
        row_text = " ".join(row.get_text(" ", strip=True).split())
        if not row_text or len(row_text) < 10:
            continue

        anchors = row.find_all("a", href=True)

        # ---- year ----
        year = extract_year(row_text, anchors)
        if not year:
            continue

        # ---- pick URL (prefer PDF, else publications-ish link) ----
        url = ""
        pdf_a = None
        for a in anchors:
            href = a["href"].strip()
            hlow = href.lower()
            if hlow.endswith(".pdf") or "/pdf" in hlow:
                pdf_a = a
                break
        if pdf_a:
            url = urljoin(lab_url, pdf_a["href"])
        else:
            for a in anchors:
                href = a["href"].strip()
                hlow = href.lower()
                atxt = (a.get_text(" ", strip=True) or "").lower()
                if atxt in AUX or any(w in atxt for w in AUX):
                    continue
                if any(h in hlow for h in VALID_URL_HINTS):
                    url = urljoin(lab_url, href)
                    break
        if not url:
            # no useful link -> skip
            continue

        # ---- title ----
        title_tag = row.find(["b", "strong", "i", "em", "cite"])
        if title_tag and title_tag.get_text(strip=True):
            title = " ".join(title_tag.get_text(" ", strip=True).split())
        else:
            # try longest non-aux anchor text
            title = ""
            best_len = 0
            for a in anchors:
                t = " ".join(a.get_text(" ", strip=True).split())
                tl = t.lower()
                if not t or len(t) < 8:
                    continue
                if tl in AUX or any(w in tl for w in AUX):
                    continue
                if len(t) > best_len:
                    best_len = len(t)
                    title = t
            if not title:
                # fallback: take text up to '[' or ';'
                cut = row_text.split("[", 1)[0]
                cut = cut.split(";", 1)[0]
                cut = re.sub(r"\s+", " ", cut).strip()
                # strip leading authors if pattern "Lastname, ..." then title in quotes or italics
                title = cut

        # clean/validate title
        title_clean = re.sub(r"\s+", " ", (title or "")).strip()
        if not title_clean or len(title_clean) < 10:
            continue
        if title_clean.lower().startswith("we "):  # contribution sentence, not a title
            continue
        if looks_like_header(title_clean):        # category header like "Other Topics"
            continue

        items.append({
            "title": title_clean[:500],
            "link": url,
            "year": year
        })

    # dedupe
    seen, cleaned = set(), []
    for it in items:
        tnorm = _norm_title(it["title"])
        if tnorm and tnorm not in seen:
            seen.add(tnorm)
            cleaned.append(it)

    print(f"[autolab_scrape_strict] kept {len(cleaned)} items")
    return cleaned


# ---------- TRANSFORM ----------
def to_dataframe(openalex: List[Dict[str,Any]], lab_items: List[Dict[str,Any]]) -> pd.DataFrame:
    oa_rows = []
    for w in openalex:
        pl = w.get("primary_location") or {}
        src = pl.get("source") or {}
        url = (
            src.get("homepage_url")
            or pl.get("landing_page_url")
            or src.get("host_organization_url")
            or ""
        )
        inv = w.get("abstract_inverted_index") or {}
        abstract_text = " ".join(inv.keys()) if isinstance(inv, dict) else ""

        oa_rows.append({
            "source": "openalex",
            "title": w.get("display_name") or "",
            "title_norm": _norm_title(w.get("display_name") or ""),
            "year": w.get("publication_year") or "",
            "abstract": abstract_text,
            "doi": w.get("doi") or "",
            "openalex_id": w.get("id") or "",
            "url": url
        })

    lab_rows = [{
        "source": "lab",
        "title": it.get("title",""),
        "title_norm": _norm_title(it.get("title","")),
        "year": it.get("year",""),
        "abstract": "",
        "doi": "",
        "openalex_id": "",
        "url": it.get("link","")
    } for it in lab_items]

    df = pd.DataFrame(oa_rows + lab_rows)

    # Clean NaNs early (pre-enrichment)
    df = _clean_nans(df)

    # Drop empties & dedupe
    df = df[df["title_norm"] != ""].drop_duplicates(subset=["source","title_norm"]).reset_index(drop=True)
    return df

def fuzzy_join_lab_to_openalex(df: pd.DataFrame, threshold=93) -> pd.DataFrame:
    lab = df[df["source"]=="lab"]
    oa  = df[df["source"]=="openalex"]
    if "match_group" not in df.columns:
        df["match_group"] = ""

    if len(lab) == 0 or len(oa) == 0:
        return _clean_nans(df)

    groups = {}
    for i, row in lab.iterrows():
        title = row["title"]
        candidates = process.extract(
            _norm_title(title),
            oa["title_norm"].tolist(),
            scorer=fuzz.token_sort_ratio,
            limit=3
        )
        best = candidates[0] if candidates else None
        if best and best[1] >= threshold:
            idx = oa.index[oa["title_norm"]==best[0]].tolist()
            gid = f"match-{idx[0] if idx else 'lab-'+str(i)}"
        else:
            gid = f"lab-only-{i}"
        groups[i] = gid

    df.loc[lab.index, "match_group"] = df.loc[lab.index].index.map(groups)
    for j in oa.index:
        df.loc[j, "match_group"] = df.loc[j, "title_norm"]
    return _clean_nans(df)

# ---------- ENRICH ----------
def enrich_with_deepseek(df: pd.DataFrame, limit:int|None=None) -> pd.DataFrame:
    df = df.copy()
    # never feed NaN into prompts
    df[["title","abstract"]] = df[["title","abstract"]].fillna("")

    rows = df if limit is None else df.head(limit)

    summaries, topics, methods, domains = [], [], [], []
    for _, r in tqdm(rows.iterrows(), total=len(rows), desc="DeepSeek"):
        title = r["title"] or ""
        abstract = r.get("abstract","") or ""

        s = summarize_row(title, abstract) or ""
        c = categorize_row(title, abstract) or {}

        # normalize after each call
        if not isinstance(c, dict):
            c = {"topic": str(c)[:80], "methods": [], "domain": ""}

        topic = str(c.get("topic","") or "")
        meth = c.get("methods", [])
        if not isinstance(meth, list):
            if isinstance(meth, str):
                meth = [m.strip() for m in meth.split(",") if m.strip()]
            else:
                meth = []
        domain = str(c.get("domain","") or "")

        summaries.append(s)
        topics.append(topic)
        methods.append(", ".join(meth))
        domains.append(domain)

    df.loc[rows.index, "summary"] = summaries
    df.loc[rows.index, "topic"] = topics
    df.loc[rows.index, "methods"] = methods
    df.loc[rows.index, "domain"] = domains

    # global cleanup to ensure no "nan" literals sneak through
    return _clean_nans(df)

# ---------- MAIN ----------
def main():
    p = argparse.ArgumentParser(description="OpenAlex + Oxford VGG publications ETL with DeepSeek enrichment")
    p.add_argument("--topic", required=True, help="OpenAlex search phrase (e.g., 'vision language model distillation')")
    p.add_argument("--lab_url", required=True, help="Publications page URL (HTML)")
    p.add_argument("--max_works", type=int, default=300)
    p.add_argument("--enrich_limit", type=int, default=120, help="Cap rows for AI calls (cost/time control)")
    args = p.parse_args()

    # EXTRACT
    oa = fetch_openalex_works(args.topic, max_records=args.max_works)
    lab = scrape_autolab_publications(args.lab_url)

    # Save RAW for grading transparency
    (DATA_RAW / "openalex_raw.json").write_text(json.dumps(oa, indent=2), encoding="utf-8")
    raw_html = SESSION.get(args.lab_url, timeout=60).text
    (DATA_RAW / "lab_publications_raw.html").write_text(raw_html, encoding="utf-8")

    # TRANSFORM
    df = to_dataframe(oa, lab)
    df = fuzzy_join_lab_to_openalex(df)

    # Save cleaned pre-AI
    df.to_csv(DATA_ENR / "cleaned_pre_ai.csv", index=False)

    # ENRICH
    df = enrich_with_deepseek(df, limit=args.enrich_limit)

    # LOAD (final)
    # Ensure no 'nan' strings / NaNs on save
    df = _clean_nans(df)
    df.to_csv(DATA_ENR / "enriched.csv", index=False)
    # In JSON, prefer empty strings over nulls for a clean diff
    # ---- SAVE JSON safely (only fill text columns with "")
    df_for_json = df.copy()

    # Fill empties only for object (string-like) columns
    obj_cols = df_for_json.select_dtypes(include=["object"]).columns
    df_for_json[obj_cols] = df_for_json[obj_cols].fillna("")

    # Leave numeric columns (e.g., year: Int64) as-is; NaNs will become null in JSON
    records = json.loads(df_for_json.to_json(orient="records"))

    (DATA_ENR / "enriched.json").write_text(
        json.dumps(records, indent=2, ensure_ascii=False),
        encoding="utf-8"
    )

    n_lab = (df["source"] == "lab").sum()
    n_oa  = (df["source"] == "openalex").sum()
    print(f"Done. Rows -> lab: {n_lab}, openalex: {n_oa}. Saved to data/enriched/")

if __name__ == "__main__":
    main()
