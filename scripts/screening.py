#!/usr/bin/env python3
"""
screening.py — the screening register: what was searched, what was found,
what was included or excluded and why, and where each included paper now
stands in the knowledge base. The data contract behind screen.py, the
`screening` block of the webapp export and the explorer's Coverage view.

Two tracked files under screening/ (the protocol is docs/SCREENING.md):

* ``searches.yaml`` — one record per search run or file import: database,
  verbatim query, filters, date, hits, and ``for`` (the evidence gaps or
  KB entries the search serves).
* ``candidates.yaml`` — one record per de-duplicated candidate paper:
  identifiers, bibliographic fields, the sources it came from, and its
  screening history (title/abstract decision, then full-text decision —
  each with reason, who and when). A model's opinion, if asked for, is
  stored separately under ``suggestion`` and is never a decision.

Everything *after* inclusion is derived here from what already exists —
``citations.md`` (registered, refused), ``papers/`` (PDF present),
``drafts/`` (extracted, in review, rejected) and the canonical folders
(approved findings) — so there is one source of truth for each fact.

Nothing here calls a model or the network.
"""
from __future__ import annotations
from paper_paths import citation_stem

import collections
import datetime as dt
import difflib
import hashlib
import os
import re
import string
import subprocess
import sys
import unicodedata
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]  # repository root (this file lives in scripts/)
sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling modules in scripts/
from aphasia_kb import parse_markdown  # noqa: E402

DIR = ROOT / "screening"
SEARCHES = DIR / "searches.yaml"
CANDIDATES = DIR / "candidates.yaml"
ABSTRACTS = DIR / "abstracts.jsonl"          # local cache, git-ignored
STRATEGIES = DIR / "strategies.yaml"         # pre-specified search strategies (part of the protocol)
PROTOCOL_FILES = ("docs/SCREENING.md", "screening/strategies.yaml")

CANONICAL_BUCKETS = ("regions", "impairments", "therapies", "predictors", "reviews")
DRAFT_BUCKETS = ("regions", "impairments", "therapies", "predictors", "reviews")

STAGES = ("title_abstract", "full_text")
DECISIONS = ("include", "exclude", "unsure")
# A decision with `role: check` is a second screener's independent decision on a
# sample (docs/SCREENING.md §4): kept for the agreement statistic, never the
# decision of record.
CHECK_ROLE = "check"

# Exclusion reasons (docs/SCREENING.md §2). `ft_only` reasons apply at full text.
REASONS: dict[str, dict] = {
    "not_stroke": {"label": "Population outside scope", "ft_only": False,
                   "text": "The population is not stroke (tumour, TBI, primary progressive aphasia, "
                           "dementia). Healthy-volunteer language-mapping syntheses and explicitly documented pillar papers are exceptions."},
    "not_aphasia": {"label": "Outcome outside scope", "ft_only": False,
                    "text": "No aphasia / language / communication (motor speech — dysarthria, apraxia of speech — and "
                            "prosody included) or domain-general cognitive measure is reported (e.g. motor recovery "
                            "only, spatial neglect only)."},
    "no_imaging_primary": {"label": "Primary study: no imaging link", "ft_only": False,
                           "text": "A primary study with no brain imaging or lesion data related to the outcome (e.g. a "
                                   "clinical prognostic cohort); its evidence enters through systematic reviews and "
                                   "meta-analyses. A therapy study is therapy_no_patient_factors instead (protocol v6)."},
    "narrative_review_out_of_scope": {"label": "Narrative review out of scope", "ft_only": False,
                                      "text": "A narrative (non-systematic) review that does not cover neuroimaging or "
                                              "lesion evidence in stroke."},
    "design_out_of_scope": {"label": "Study design outside scope", "ft_only": False,
                            "text": "Reports no lesion–behaviour, therapy-response, recovery-predictor or "
                                    "network evidence the schema can hold (e.g. pure modelling, instrument "
                                    "validation without brain or outcome data)."},
    "not_full_report": {"label": "No eligible research results", "ft_only": False,
                        "text": "Protocol, editorial, commentary or erratum without eligible research results. "
                                "A short article or research letter is not excluded merely because of its format. "
                                "Theses, books and conference records use grey_literature."},
    "grey_literature": {"label": "Thesis, book or conference record", "ft_only": False,
                        "text": "A thesis or dissertation, a book or book chapter, or a conference abstract or "
                                "proceedings paper (protocol v4); preprints are eligible."},
    "duplicate_report": {"label": "Redundant report of same study", "ft_only": False,
                         "text": "A redundant report of the same analyses already covered by the retained report; "
                                 "identify that report. A shared cohort alone is insufficient: distinct outcomes or "
                                 "analyses may contribute new evidence. Preprint/publication versions are linked "
                                 "in duplicate removal, not excluded here."},
    "therapy_no_patient_factors": {"label": "Therapy: no patient-factor analysis", "ft_only": False,
                                   "text": "A therapy study (trial, case series, single-case design) without imaging that "
                                           "reports the therapy's overall effect but relates no patient characteristic to "
                                           "the response (protocol v5-v6); its efficacy evidence enters through syntheses."},
    "out_of_date_range": {"label": "Outside the date range", "ft_only": False,
                          "text": "Published before the protocol's first year (screening/strategies.yaml `years`) and not "
                                  "entered as a pillar paper by citation chasing."},
    "insufficient_sample": {"label": "Sample below protocol minimum", "ft_only": False,
                            "text": "Below the sample threshold set in docs/SCREENING.md for the question asked."},
    "language": {"label": "Language not readable by reviewer", "ft_only": False,
                 "text": "Not available in a language the screener reads."},
    "not_retrieved": {"label": "Full text not retrieved", "ft_only": True,
                      "text": "The full text could not be obtained through the screener's access."},
    "not_extractable": {"label": "Findings cannot be extracted", "ft_only": True,
                        "text": "Read in full, but the findings cannot be written into the schema with "
                                "verbatim support (see the note)."},
    "not_screened_stopping_rule": {"label": "Not screened (stopping rule met)", "ft_only": False,
                                   "text": "Left unscreened when the prioritised-screening stopping rule was met "
                                           "(docs/SCREENING.md §4.1); reported separately, not an exclusion for cause."},
    "other": {"label": "Other (see note)", "ft_only": False,
              "text": "Any other reason; the note is required."},
}

SOURCE_KINDS = {
    "search": "database search",
    "hand_picked": "hand-picked by a curator",
    "citation_chasing": "cited by an extracted paper",
    "gap_analysis": "suggested by the evidence-gap analysis",
    "registered": "registered automatically from a PDF in papers/",
    "seed": "starter reference",
}

# Where an included (or legacy) paper stands in the KB, in pipeline order.
KB_STATES = ("not_registered", "no_pdf", "awaiting_extraction", "in_review", "in_kb", "rejected", "refused")

# The one stage label the explorer facets and PRISMA boxes use.
STAGE_LABELS = {
    "duplicate": "duplicate (merged)",
    "awaiting_ta": "awaiting title/abstract screening",
    "excluded_ta": "excluded at title/abstract",
    "unsure_ta": "unsure at title/abstract",
    "awaiting_ft": "awaiting full-text assessment",
    "not_retrieved": "full text not retrieved",
    "excluded_ft": "excluded at full text",
    "unsure_ft": "unsure at full text",
    "included": "included",
}


# ---------------------------------------------------------------------------
# Loading and saving
# ---------------------------------------------------------------------------

def load_searches(root: Path = ROOT) -> list[dict]:
    path = root / "screening" / "searches.yaml"
    if not path.exists():
        return []
    data = _load(path.read_text(encoding="utf-8")) or {}
    searches = list(data.get("searches") or [])
    monthly = root / "screening" / "monthly-searches.json"
    if monthly.exists():
        import json
        known = {r["id"] for r in searches}
        searches.extend(r for r in json.loads(monthly.read_text()) if r["id"] not in known)
    return searches


def load_candidates(root: Path = ROOT) -> list[dict]:
    path = root / "screening" / "candidates.yaml"
    if not path.exists():
        return []
    data = _load(path.read_text(encoding="utf-8")) or {}
    candidates = list(data.get("candidates") or [])
    monthly = root / "screening" / "monthly-candidates.json"
    if monthly.exists():
        import json
        known = {r["id"] for r in candidates}
        candidates.extend(r for r in json.loads(monthly.read_text()) if r["id"] not in known)
    return candidates


# libyaml (C) when available: the register holds ~20,000 candidates, and the pure-Python
# loader takes seconds where the C one takes about one.
_SafeLoader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def _load(text: str):
    return yaml.load(text, Loader=_SafeLoader)


class _Dumper(getattr(yaml, "CSafeDumper", yaml.SafeDumper)):
    pass


def _str_presenter(dumper, data):
    if "\n" in data or len(data) > 100:
        return dumper.represent_scalar("tag:yaml.org,2002:str", data, style=">" if len(data) > 100 and "\n" not in data else "|")
    return dumper.represent_scalar("tag:yaml.org,2002:str", data)


_Dumper.add_representer(str, _str_presenter)


def _dump(obj) -> str:
    return yaml.dump(obj, Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=100)


SEARCHES_HEADER = """# Search runs and file imports — one record each (docs/SCREENING.md §3).
# Written by screen.py; `for` and `notes` are meant to be edited by hand.
#   database: pubmed | openalex | scopus | embase | psycinfo | web_of_science | other
#   for:      evidence-gap ids (atlas_mapping/evidence_gaps.yaml) and/or KB entry ids this search serves
"""

CANDIDATES_HEADER = """# Screening register — one record per de-duplicated candidate paper (docs/SCREENING.md §4).
# Written by screen.py. Decisions are made by a named person; a model's opinion lives under
# `suggestion` and is never a decision. Abstracts are kept out of this file (screening/abstracts.jsonl,
# local). What happens after inclusion is derived from citations.md, papers/, drafts/ and the canonical
# folders — do not record it here.
"""


def load_withdrawn(root: Path = ROOT) -> list[dict]:
    """Search records withdrawn after they were recorded (e.g. an incomplete export), kept for the audit trail."""
    path = root / "screening" / "searches.yaml"
    if not path.exists():
        return []
    data = _load(path.read_text(encoding="utf-8")) or {}
    return list(data.get("withdrawn") or [])


def save_searches(searches: list[dict], root: Path = ROOT, withdrawn: list[dict] | None = None) -> None:
    (root / "screening").mkdir(exist_ok=True)
    if withdrawn is None:
        withdrawn = load_withdrawn(root)
    body = {"searches": searches}
    if withdrawn:
        body["withdrawn"] = withdrawn
    (root / "screening" / "searches.yaml").write_text(SEARCHES_HEADER + _dump(body), encoding="utf-8")


def save_candidates(candidates: list[dict], root: Path = ROOT) -> None:
    (root / "screening").mkdir(exist_ok=True)
    (root / "screening" / "candidates.yaml").write_text(CANDIDATES_HEADER + _dump({"candidates": candidates}),
                                                        encoding="utf-8")


# ---------------------------------------------------------------------------
# Identity and de-duplication
# ---------------------------------------------------------------------------

def norm_doi(doi) -> str | None:
    if not doi:
        return None
    d = str(doi).strip().lower()
    d = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "", d)
    d = d.rstrip(".,;")
    # a closing parenthesis is part of many DOIs (10.1044/1058-0360(2004/025)); strip it only when
    # it is unbalanced (text like "(doi:10.1/x)"), and restore one a citation parser cut off
    while d.endswith(")") and d.count(")") > d.count("("):
        d = d[:-1].rstrip(".,;")
    if d.count("(") > d.count(")"):
        d += ")"
    return d if d.startswith("10.") else None


def norm_title(title) -> str:
    t = unicodedata.normalize("NFKD", str(title or "")).lower()
    t = "".join(ch for ch in t if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", "", t)


def identity_keys(rec: dict) -> list[str]:
    """Keys under which a record is the same paper: doi, pmid, then title+year."""
    keys = []
    d = norm_doi(rec.get("doi"))
    if d:
        keys.append(f"doi:{d}")
    if rec.get("pmid"):
        keys.append(f"pmid:{str(rec['pmid']).strip()}")
    t = norm_title(rec.get("title"))
    if len(t) >= 20:
        keys.append(f"title:{t}:{rec.get('year') or ''}")
    return keys


def next_id(candidates: list[dict]) -> str:
    n = 0
    for c in candidates:
        m = re.match(r"^C(\d+)$", str(c.get("id") or ""))
        if m:
            n = max(n, int(m.group(1)))
    return f"C{n + 1:04d}"


def _conflicting_ids(a: dict, b: dict) -> bool:
    """Two records with different PMIDs or different DOIs are different papers, whatever their titles."""
    pa, pb = str(a.get("pmid") or "").strip(), str(b.get("pmid") or "").strip()
    if pa and pb and pa != pb:
        return True
    da, db_ = norm_doi(a.get("doi")), norm_doi(b.get("doi"))
    return bool(da and db_ and da != db_)


def near_duplicates(candidates: list[dict]) -> list[tuple[dict, dict]]:
    """(keep, duplicate) pairs the import could not merge: the same normalised title
    (first 90 characters) with publication years at most one apart (epub vs print)
    and no conflicting PMID or DOI. The record with identifiers, else the older id, is kept."""
    groups = collections.defaultdict(list)
    for c in candidates:
        if c.get("duplicate_of"):
            continue
        t = norm_title(c.get("title"))
        if len(t) >= 30:
            groups[t[:90]].append(c)
    out = []
    for v in groups.values():
        if len(v) < 2:
            continue
        v = sorted(v, key=lambda c: (not (c.get("doi") or c.get("pmid")), not c.get("key"), str(c.get("id"))))
        keep = v[0]
        for d in v[1:]:
            if _conflicting_ids(keep, d) or (doc_type(keep)[0] == "preprint") != (doc_type(d)[0] == "preprint"):
                continue
            ya, yb = keep.get("year"), d.get("year")
            if ya and yb and abs(int(ya) - int(yb)) > 1:
                continue
            out.append((keep, d))
    return out


def merge_duplicate(keep: dict, dup: dict, by: str, date: str) -> None:
    """Mark ``dup`` as a duplicate of ``keep``; its sources and identifiers move to ``keep``."""
    for src in dup.get("sources") or []:
        if src not in (keep.get("sources") or []):
            keep.setdefault("sources", []).append(src)
    for k in ("doi", "pmid", "openalex", "journal", "key"):
        if not keep.get(k) and dup.get(k):
            keep[k] = dup[k]
    if dup.get("benchmark"):
        keep["benchmark"] = True
    dup["duplicate_of"] = keep["id"]
    dup["duplicate"] = {"by": by, "date": date}


# ---------------------------------------------------------------------------
# Document type: grey literature (protocol v4: theses, books/chapters, conference
# records are excluded; preprints are eligible)
# ---------------------------------------------------------------------------

GREY_TYPES = {"thesis": "thesis or dissertation", "book": "book or book chapter", "conference": "conference abstract or paper"}
RIS_TYPES = {"THES": "thesis", "BOOK": "book", "EBOOK": "book", "EDBOOK": "book", "CHAP": "book", "ECHAP": "book",
             "CONF": "conference", "CPAPER": "conference", "ABST": "conference", "JOUR": "journal", "JFULL": "journal",
             "EJOUR": "journal", "MGZN": "journal"}
SCOPUS_TYPES = {"conference paper": "conference", "conference review": "conference", "book chapter": "book", "book": "book",
                "article": "journal", "review": "journal", "letter": "journal", "note": "journal", "editorial": "journal",
                "erratum": "journal", "short survey": "journal", "data paper": "journal"}
_PREPRINT_DOI = re.compile(r"^10\.(?:1101/(?=\d)|(?:21203|31234|20944|2139|31219|64898)/)")
_PREPRINT_J = re.compile(r"preprint|research square|biorxiv|medrxiv|psyarxiv|\bssrn\b", re.I)
_BOOK_DOI = re.compile(r"^10\.(1007/978-|1016/b978-|1016/b0-|1017/97[89]|1093/acprof|1093/oso/|4324/97[89]|1201/97[89]|1002/97[89]|1037/0000|5772/)")
_THESIS_J = re.compile(r"dissertation|\bthes[ie]s\b", re.I)
_BOOK_J = re.compile(r"handbook|encyclop[a]?edia|textbook|\bbook\b|companion to", re.I)
_CONF_J = re.compile(r"\b(conference|symposium|workshop|congress|meeting|colloquium)\b|lecture notes in"
                     r"|^proceedings of (?!the national academy|the royal society)|\bproc\.\s", re.I)


def doc_type_from_export(ty: str | None, m3: str | None = None) -> str | None:
    """The record type an export states: RIS TY, refined by Scopus's document type (M3)."""
    t = SCOPUS_TYPES.get(str(m3 or "").strip().lower())
    return t or RIS_TYPES.get(str(ty or "").strip().upper())


# journals whose titles look like meetings
_JOURNAL_NOT_MEETING = re.compile(r"^yeni symposium|^hemodialysis international", re.I)


def doc_type(cand: dict) -> tuple[str | None, str]:
    """(thesis | book | conference | preprint | journal | None, evidence). The export's own record
    type wins; otherwise the DOI prefix and the source title are read."""
    t = cand.get("doc_type")
    if t in GREY_TYPES:
        return t, f"export type {cand.get('doc_type_raw') or t}"
    doi = norm_doi(cand.get("doi")) or ""
    src = str(cand.get("journal") or "")
    if t == "preprint" or _PREPRINT_DOI.match(doi) or _PREPRINT_J.search(src):
        return "preprint", f"DOI {doi}" if doi else f"source: {src[:60]}"
    if t == "journal":
        return "journal", f"export type {cand.get('doc_type_raw') or t}"
    if _THESIS_J.search(src):
        return "thesis", f"source: {src[:60]}"
    if _BOOK_DOI.match(doi):
        return "book", f"DOI {doi}"
    if _BOOK_J.search(src):
        return "book", f"source: {src[:60]}"
    if _CONF_J.search(src) and not _JOURNAL_NOT_MEETING.search(src):
        return "conference", f"source: {src[:60]}"
    return t, ""


def preprint_candidates(candidates: list[dict], abstracts: dict[str, str] | None = None) -> list[tuple[dict, dict, float]]:
    """Changed-title candidates, never automatic merge evidence. Same first author,
    within five years, and overlapping title words or similar titles."""
    live = [c for c in candidates if not c.get("duplicate_of")]
    published = collections.defaultdict(list)
    for c in live:
        if doc_type(c)[0] not in {"preprint", *GREY_TYPES} and c.get("doi"):
            published[norm_title(c.get("first_author") or "")].append(c)
    pairs = []
    for pre in live:
        if doc_type(pre)[0] != "preprint":
            continue
        author = norm_title(pre.get("first_author") or "")
        if not author:
            continue
        for pub in published[author]:
            if pre.get("year") and pub.get("year") and abs(int(pre["year"]) - int(pub["year"])) > 5:
                continue
            a, b = norm_title(pre.get("title")), norm_title(pub.get("title"))
            words_a = set(re.findall(r"[a-z0-9]+", str(pre.get("title") or "").lower()))
            words_b = set(re.findall(r"[a-z0-9]+", str(pub.get("title") or "").lower()))
            overlap = len(words_a & words_b) / max(1, min(len(words_a), len(words_b)))
            score = difflib.SequenceMatcher(None, a, b).ratio()
            aa = set(re.findall(r"[a-z0-9]+", (abstracts or {}).get(pre["id"], "").lower()))
            ab = set(re.findall(r"[a-z0-9]+", (abstracts or {}).get(pub["id"], "").lower()))
            abstract_overlap = len(aa & ab) / max(1, len(aa | ab))
            if score >= .6 or (len(words_a & words_b) >= 5 and overlap >= .65) or (min(len(aa), len(ab)) >= 50 and abstract_overlap >= .55):
                pairs.append((pub, pre, round(score, 3)))
    return pairs


def merge_preprint(keep: dict, preprint: dict, by: str, date: str, evidence: list[dict]) -> None:
    """Retain both versions' identities and history; only sources transfer.
    A publisher/server relationship or a documented source comparison is required.
    This does not approve the published article or its findings."""
    if keep is preprint or keep.get("duplicate_of") or preprint.get("duplicate_of") or doc_type(preprint)[0] != "preprint":
        raise ValueError("Expected a preprint and a live published record")
    if doc_type(keep)[0] in {"preprint", *GREY_TYPES} or not evidence:
        raise ValueError("Published version and supporting evidence required")
    for src in preprint.get("sources") or []:
        if src not in (keep.get("sources") or []):
            keep.setdefault("sources", []).append(src)
    preprint["duplicate_of"] = keep["id"]
    preprint["duplicate"] = {"kind": "preprint_published", "by": by, "date": date,
                             "evidence": evidence}


def ruled_out(cand: dict) -> bool:
    """Excluded at title/abstract by a pre-specified rule (grey literature), not by reading."""
    d = last_decision(cand, "title_abstract")
    return bool(d and d.get("rule"))


def find_duplicate(rec: dict, index: dict[str, dict]) -> dict | None:
    for k in identity_keys(rec):
        if k in index:
            if k.startswith("title:") and _conflicting_ids(rec, index[k]):
                continue          # same title and year, different paper (e.g. two case reports)
            return index[k]
    return None


def build_identity_index(candidates: list[dict]) -> dict[str, dict]:
    index: dict[str, dict] = {}
    for c in candidates:
        for k in identity_keys(c):
            index.setdefault(k, c)
    return index


# ---------------------------------------------------------------------------
# What the KB already knows about a citation key
# ---------------------------------------------------------------------------

_CITE_HEAD = re.compile(r"^##\s+(@\S+)\s*(?:\[(.*?)\])?", re.M)


def citation_blocks(root: Path = ROOT) -> dict[str, dict]:
    """@Key -> {tag, section, doi, title, year, first_author, note} from citations.md."""
    path = root / "citations.md"
    out: dict[str, dict] = {}
    if not path.exists():
        return out
    section = ""
    cur = None
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## ") and not line.startswith("## @"):
            section = line[3:].strip()
            cur = None
            continue
        m = _CITE_HEAD.match(line)
        if m:
            cur = m.group(1)
            out[cur] = {"tag": m.group(2) or "", "section": section, "doi": None, "title": None,
                        "year": None, "first_author": None, "note": "", "_lines": []}
            ym = re.search(r"(19|20)\d{2}", cur)
            out[cur]["year"] = int(ym.group(0)) if ym else None
            am = re.match(r"@([A-Za-z][A-Za-z'\-]*?)(?=\d{4})", cur)
            out[cur]["first_author"] = am.group(1) if am else None
            continue
        if cur is None:
            continue
        rec = out[cur]
        s = line.strip()
        if s.startswith(">"):
            rec["note"] += s.lstrip("> ").strip() + " "
            continue
        if s.startswith("#"):
            continue
        md = re.search(r"doi:\s*(10\.\S+)", s, re.I)
        if md and not rec["doi"]:
            rec["doi"] = norm_doi(md.group(1))
            continue
        if s and not s.startswith("*") and not s.startswith("---"):
            rec["_lines"].append(s)
    for rec in out.values():
        lines = rec.pop("_lines")
        # Author line(s) look like "Surname AB, Surname C." (match_papers._AUTHOR_LINE), possibly
        # wrapped over several lines or starting with a consortium name; the title follows them.
        title_lines, in_title = [], False
        for l in lines:
            if not in_title:
                if _is_author_line(l):
                    continue
                in_title = True
            title_lines.append(l)
            if l.endswith((".", "?")):
                break
        rec["title"] = " ".join(title_lines).strip().rstrip(".") or None
        rec["note"] = rec["note"].strip()
    return out


# "Leff AP" / "Rothi LJG" / "van der Meulen I" / "Vry M-S" — one author token of a citation line
_AUTHOR_TOKEN = re.compile(r"^(?:[A-Za-z][\w'’\-]*\s+)*[A-Z][\w'’\-]+\s+[A-Z][A-Z\-]{0,4}\.?$")
_AUTHOR_TAIL = re.compile(r"^(et al\.?|\(\d{4}\)\.?|\d{4}\.?|[A-Z][\w\-]+ (team|Team|group|Group|Consortium|Collaborators))$")


def _is_author_line(line: str) -> bool:
    """True for "Surname AB, Surname C, et al." style lines, also when wrapped
    mid-list, ending in "(1997)." or naming a consortium. A title never
    looks like a list of surname+initials tokens."""
    s = line.strip().rstrip(".")
    if re.match(r"^(The )?[A-Z].*\b(Collaborators|Group|Consortium|Investigators)\b", s):
        return True
    tokens = [t.strip() for t in s.split(",") if t.strip()]
    if not tokens:
        return False
    ok = sum(1 for t in tokens if _AUTHOR_TOKEN.match(t) or _AUTHOR_TAIL.match(t)
             or (" " in t and _AUTHOR_TOKEN.match(t.rsplit(" (", 1)[0])))
    return ok >= max(1, round(0.7 * len(tokens)))


def kb_facts(root: Path = ROOT) -> dict[str, dict]:
    """@Key -> {registered, tag, pdf, drafts, draft_rejected, approved_findings, refused}.

    One pass over citations.md, papers/, drafts/ and the canonical folders."""
    cites = citation_blocks(root)
    facts: dict[str, dict] = {}

    def f(key):
        return facts.setdefault(key, {"registered": key in cites, "tag": (cites.get(key) or {}).get("tag", ""),
                                      "pdf": False, "drafts": 0, "draft_rejected": 0, "draft_open": 0,
                                      "approved_findings": 0, "refused": False, "entries": set()})

    for key, rec in cites.items():
        f(key)["refused"] = rec["tag"] == "refused"
    papers = root / "papers"
    if papers.is_dir():
        for p in papers.iterdir():
            if p.suffix.lower() in (".pdf", ".txt") and not p.stem.endswith("_annotated"):
                f(f"@{citation_stem(p)}")["pdf"] = True
    else:
        # papers/ is local only (copyright): where it is absent — CI, another machine — PDF
        # presence is unknown and must not be reported as "no PDF".
        for rec in facts.values():
            rec["pdf"] = None
    for b in DRAFT_BUCKETS:
        d = root / "drafts" / b
        if not d.is_dir():
            continue
        for p in sorted(d.glob("*.md")):
            try:
                fm, _ = parse_markdown(p)
            except Exception:  # noqa: BLE001
                continue
            keys = {str(x.get("citation")) for x in (fm.get("findings") or [])
                    if isinstance(x, dict) and re.match(r"^@[A-Za-z]", str(x.get("citation") or ""))}
            m = re.match(r"^(.*)__(\S+)\.md$", p.name)
            if m:
                keys.add(f"@{m.group(2)}")
            for key in keys:
                rec = f(key)
                rec["drafts"] += 1
                if fm.get("status") == "rejected":
                    rec["draft_rejected"] += 1
                else:
                    rec["draft_open"] += 1
    for b in CANONICAL_BUCKETS:
        d = root / b
        if not d.is_dir():
            continue
        for p in sorted(d.glob("*.md")):
            try:
                fm, _ = parse_markdown(p)
            except Exception:  # noqa: BLE001
                continue
            if fm.get("status") != "approved":
                continue
            for x in fm.get("findings") or []:
                if isinstance(x, dict) and re.match(r"^@[A-Za-z]", str(x.get("citation") or "")):
                    rec = f(str(x["citation"]))
                    rec["approved_findings"] += 1
                    rec["entries"].add(f"{b}/{p.stem}")
    for rec in facts.values():
        rec["entries"] = sorted(rec["entries"])
        if not papers.is_dir():
            rec["pdf"] = None
    return facts


def kb_state(fact: dict | None) -> str | None:
    """Pipeline state of a registered paper, from kb_facts()."""
    if not fact or not fact.get("registered"):
        return "not_registered"
    if fact.get("refused"):
        return "refused"
    if fact.get("approved_findings"):
        return "in_kb"
    if fact.get("drafts") and fact.get("draft_open") == 0:
        return "rejected"
    if fact.get("draft_open"):
        return "in_review"
    if fact.get("pdf") is False:
        return "no_pdf"
    return "awaiting_extraction"


# ---------------------------------------------------------------------------
# Derived stage of a candidate
# ---------------------------------------------------------------------------

def last_decision(cand: dict, stage: str, role: str | None = None) -> dict | None:
    """The decision of record at a stage (role None), or the last check decision (role 'check')."""
    out = None
    for d in cand.get("screening") or []:
        if d.get("stage") == stage and d.get("role") == role:
            out = d
    return out


def stage_of(cand: dict) -> tuple[str, str | None]:
    """(stage, reason) from the screening history alone."""
    if cand.get("duplicate_of"):
        return "duplicate", None
    ta = last_decision(cand, "title_abstract")
    ft = last_decision(cand, "full_text")
    # A paper that came in with full text already (hand-picked, registered) may have no T/A step —
    # but only while it is in the other-methods arm: once a database search finds it, it is
    # screened at title/abstract like every other database record.
    if ta is None and ft is None:
        skip = cand.get("skip_title_abstract") and arm_of(cand) == "other"
        return ("awaiting_ft" if skip else "awaiting_ta"), None
    if ta is not None and ft is None:
        if ta.get("decision") == "exclude":
            return "excluded_ta", ta.get("reason")
        if ta.get("decision") == "unsure":
            return "unsure_ta", None
        return "awaiting_ft", None
    if ft.get("decision") == "include":
        return "included", None
    if ft.get("decision") == "unsure":
        return "unsure_ft", None
    return ("not_retrieved" if ft.get("reason") == "not_retrieved" else "excluded_ft"), ft.get("reason")


def arm_of(cand: dict) -> str:
    """PRISMA 2020 arm: 'databases' if any source is a search, else 'other'."""
    for s in cand.get("sources") or []:
        if isinstance(s, dict) and s.get("search"):
            return "databases"
    return "other"


def enrich(candidates: list[dict], facts: dict[str, dict]) -> list[dict]:
    """Candidates with derived fields: stage, reason, arm, kb (state + counts), decided_by/on."""
    out = []
    for c in candidates:
        stage, reason = stage_of(c)
        key = c.get("key")
        fact = facts.get(key) if key else None
        kb = None
        if stage == "included" or (key and fact):
            kb = {"state": kb_state(fact), "pdf": bool(fact and fact.get("pdf")),
                  "drafts": int(fact["drafts"]) if fact else 0,
                  "draft_rejected": int(fact["draft_rejected"]) if fact else 0,
                  "approved_findings": int(fact["approved_findings"]) if fact else 0,
                  "entries": list(fact["entries"]) if fact else [],
                  "tag": fact.get("tag") if fact else None}
        last = ([d for d in (c.get("screening") or []) if d.get("role") != CHECK_ROLE] or [None])[-1]
        row = dict(c)
        row.update({"stage": stage, "reason": reason, "arm": arm_of(c), "kb": kb,
                    "decided_by": (last or {}).get("by"), "decided_on": str((last or {}).get("date") or "") or None})
        out.append(row)
    return out


# ---------------------------------------------------------------------------
# PRISMA 2020 counts and coverage per gap
# ---------------------------------------------------------------------------

def prisma_counts(rows: list[dict], searches: list[dict]) -> dict:
    """The numbers of a PRISMA 2020 flow diagram (two identification arms) plus
    the KB's own stages after inclusion. `rows` are enrich()ed candidates."""
    by_db = collections.Counter()
    for s in searches:
        # An explicit zero is a complete retrieval with no new records, not a
        # missing count. Monthly re-queries retain the full hit count for audit.
        retrieved = s.get("retrieved")
        by_db[str(s.get("database") or "other")] += int((s.get("hits") if retrieved is None else retrieved) or 0)
    by_kind = collections.Counter()
    for r in rows:
        if r["arm"] == "other":
            kinds = {str(s.get("kind") or "hand_picked") for s in (r.get("sources") or []) if isinstance(s, dict)}
            for k in kinds or {"hand_picked"}:
                by_kind[k] += 1
    dups = [r for r in rows if r["stage"] == "duplicate"]
    live = [r for r in rows if r["stage"] != "duplicate"]
    ruled = [r for r in live if r["arm"] == "databases" and ruled_out(r)]
    ruled_types = collections.Counter(str((last_decision(r, "title_abstract") or {}).get("rule", "")).split(":")[-1] for r in ruled)
    db = [r for r in live if r["arm"] == "databases" and not ruled_out(r)]
    other = [r for r in live if r["arm"] == "other"]

    def n(rs, *stages):
        return sum(1 for r in rs if r["stage"] in stages)

    def reasons(rs, *stages):
        c = collections.Counter(str(r["reason"] or "other") for r in rs if r["stage"] in stages)
        return dict(c.most_common())

    # Records that reached full text in each arm: included at T/A (or came in with full text).
    db_sought = [r for r in db if r["stage"] in ("awaiting_ft", "not_retrieved", "excluded_ft", "unsure_ft", "included")]
    other_sought = other  # the other-methods arm has no title/abstract step in PRISMA 2020
    included = [r for r in live if r["stage"] == "included"]
    kb = collections.Counter((r["kb"] or {}).get("state") or "not_registered" for r in included)
    return {
        "identification": {
            "databases": {"records": sum(by_db.values()), "byDatabase": dict(by_db), "candidates": len(db) + sum(1 for r in dups if r["arm"] == "databases")},
            "other": {"records": len(other) + sum(1 for r in dups if r["arm"] == "other"), "byKind": dict(by_kind)},
            # PRISMA "duplicates removed": every database record that did not become a new
            # candidate (merged on import by DOI / PMID / title + year), plus merges made later
            "duplicatesRemoved": max(0, sum(by_db.values()) - len(db) - len(ruled) - sum(1 for r in dups if r["arm"] == "databases")) + len(dups),
            # PRISMA 2020 "records removed before screening … for other reasons": grey literature by rule
            "removedByRule": len(ruled), "removedByRuleTypes": dict(ruled_types),
            "duplicatesMerged": len(dups),
            # A subset of duplicatesRemoved, not an additional subtraction.
            "preprintsSuperseded": sum((r.get("duplicate") or {}).get("kind") == "preprint_published" for r in dups),
        },
        "screening": {
            "screened": len(db),
            "awaitingTitleAbstract": n(db, "awaiting_ta"),
            "unsureTitleAbstract": n(db, "unsure_ta"),
            "excludedTitleAbstract": n(db, "excluded_ta"),
            "excludedTitleAbstractReasons": reasons(db, "excluded_ta"),
            "sought": len(db_sought),
            "notRetrieved": n(db_sought, "not_retrieved"),
            "assessed": n(db_sought, "excluded_ft", "included"),
            "awaitingFullText": n(db_sought, "awaiting_ft"),
            "unsureFullText": n(db_sought, "unsure_ft"),
            "excludedFullText": n(db_sought, "excluded_ft"),
            "excludedFullTextReasons": reasons(db_sought, "excluded_ft"),
            "included": n(db_sought, "included"),
        },
        "other": {
            "sought": len(other_sought),
            "notRetrieved": n(other_sought, "not_retrieved"),
            "assessed": n(other_sought, "excluded_ft", "excluded_ta", "included"),
            "awaitingFullText": n(other_sought, "awaiting_ft", "awaiting_ta"),
            "unsureFullText": n(other_sought, "unsure_ft", "unsure_ta"),
            "excludedFullText": n(other_sought, "excluded_ft", "excluded_ta"),
            "excludedFullTextReasons": reasons(other_sought, "excluded_ft", "excluded_ta"),
            "included": n(other_sought, "included"),
        },
        "included": {
            "total": len(included),
            "kb": {k: int(kb.get(k, 0)) for k in KB_STATES},
            "approvedFindings": sum((r["kb"] or {}).get("approved_findings", 0) for r in included),
        },
    }


def load_gaps(root: Path = ROOT) -> dict[str, dict]:
    path = root / "atlas_mapping" / "evidence_gaps.yaml"
    if not path.exists():
        return {}
    data = _load(path.read_text(encoding="utf-8")) or {}
    return {str(k): dict(v or {}) for k, v in (data.get("gaps") or {}).items()}


def coverage(rows: list[dict], searches: list[dict], gaps: dict[str, dict]) -> list[dict]:
    """Per gap (and per any other `for` target named by a search or candidate):
    how many candidates were found, screened, included, extracted, in the KB."""
    targets: dict[str, dict] = {}

    def t(tid):
        g = gaps.get(tid) or {}
        return targets.setdefault(tid, {"id": tid, "kind": g.get("kind"), "areas": list(g.get("areas") or []),
                                        "need": g.get("need"), "suggested": list(g.get("papers") or []),
                                        "searches": 0, "found": 0, "screened": 0, "included": 0,
                                        "in_kb": 0, "approved_findings": 0, "candidates": []})

    search_for: dict[str, list[str]] = {}
    for s in searches:
        ids = [str(x) for x in (s.get("for") or [])]
        search_for[str(s.get("id"))] = ids
        for tid in ids:
            t(tid)["searches"] += 1
    for tid in gaps:
        t(tid)
    for r in rows:
        if r["stage"] == "duplicate":
            continue
        ids = set(str(x) for x in (r.get("for") or []))
        for s in r.get("sources") or []:
            if isinstance(s, dict) and s.get("search"):
                ids.update(search_for.get(str(s["search"]), []))
        # a candidate that became a suggested paper of a gap counts for that gap too
        for gid, g in gaps.items():
            if r.get("key") and r["key"] in (g.get("papers") or []):
                ids.add(gid)
        for tid in ids:
            rec = t(tid)
            rec["found"] += 1
            if r["stage"] not in ("awaiting_ta", "awaiting_ft", "unsure_ta", "unsure_ft"):
                rec["screened"] += 1
            if r["stage"] == "included":
                rec["included"] += 1
                if (r["kb"] or {}).get("state") == "in_kb":
                    rec["in_kb"] += 1
                    rec["approved_findings"] += (r["kb"] or {}).get("approved_findings", 0)
            rec["candidates"].append(r["id"])
    return sorted(targets.values(), key=lambda x: (x["kind"] is None, x["id"]))


# ---------------------------------------------------------------------------
# Backfill: the bibliography as it stood before the register existed
# ---------------------------------------------------------------------------

def _section_kind(section: str, tag: str) -> str:
    s = section.lower()
    if "registered automatically" in s:
        return "registered"
    if "gap" in s:
        return "gap_analysis"
    if tag == "cited":
        return "citation_chasing"
    if tag == "seed" or "seed" in s:
        return "seed"
    return "hand_picked"


def backfill_candidates(root: Path = ROOT, by: str = "legacy", date: str | None = None) -> tuple[list[dict], int]:
    """Add every citations.md key that is not yet a candidate, as an
    'other sources' record with the decisions its tag implies:

    * [extracted] / [extracted-as-review] / [re-extracted-as-review], or any key
      that drafts or canonical findings cite: full text assessed and included
      (it was read and findings were written);
    * [refused]: full text assessed and excluded, reason not_extractable;
    * [seed] / [cited]: identified, awaiting full-text assessment (no decision
      is invented for it).

    Decisions are stamped ``by: legacy`` with a note, so the register never
    claims a person screened what entered the bibliography before it existed."""
    candidates = load_candidates(root)
    index = build_identity_index(candidates)
    by_key = {c.get("key"): c for c in candidates if c.get("key")}
    cites = citation_blocks(root)
    facts = kb_facts(root)
    today = date or dt.date.today().isoformat()
    added = 0
    for key, rec in cites.items():
        if key in by_key:
            continue
        probe = {"doi": rec["doi"], "title": rec["title"], "year": rec["year"]}
        dup = find_duplicate(probe, index)
        if dup is not None:
            if not dup.get("key"):
                dup["key"] = key
            continue
        kind = _section_kind(rec["section"], rec["tag"])
        cand = {
            "id": next_id(candidates),
            "key": key,
            "doi": rec["doi"],
            "title": rec["title"],
            "year": rec["year"],
            "first_author": rec["first_author"],
            "sources": [{"kind": kind, "date": today, "note": f"citations.md [{rec['tag'] or 'untagged'}] — {rec['section']}"}],
            "skip_title_abstract": True,
            "screening": [],
        }
        tag = rec["tag"]
        fact = facts.get(key) or {}
        if tag in ("extracted", "extracted-as-review", "re-extracted-as-review") or fact.get("drafts") or fact.get("approved_findings"):
            cand["screening"].append({"stage": "full_text", "decision": "include", "by": by, "date": today,
                                      "note": "Entered the bibliography and was extracted before the screening register existed."})
        elif tag == "refused":
            cand["screening"].append({"stage": "full_text", "decision": "exclude", "reason": "not_extractable", "by": by,
                                      "date": today, "note": (rec["note"] or "")[:300]})
        candidates.append(cand)
        for k in identity_keys(cand):
            index.setdefault(k, cand)
        added += 1
    return candidates, added


# ---------------------------------------------------------------------------
# The protocol: search strategies, fingerprint, lock
# ---------------------------------------------------------------------------

def load_strategies(root: Path = ROOT) -> dict:
    path = root / "screening" / "strategies.yaml"
    if not path.exists():
        return {"version": None, "status": None, "blocks": {}, "strategies": []}
    data = _load(path.read_text(encoding="utf-8")) or {}
    data.setdefault("blocks", {})
    data.setdefault("strategies", [])
    return data


ALL_QUESTIONS = "all_questions"


def question_strategies(strategies: dict) -> list[dict]:
    """The question-family strategies (q…), not the evidence-gap ones."""
    return [s for s in strategies.get("strategies") or [] if str(s.get("id", "")).startswith("q")]


def strategy(strategies: dict, sid: str) -> dict:
    if sid == ALL_QUESTIONS:
        # one search per database that ORs every question strategy: one export instead of seven.
        qs = question_strategies(strategies)
        out = {"id": ALL_QUESTIONS, "question": "all question families (q1–q5) in one search",
               "buckets": sorted({b for s in qs for b in s.get("buckets") or []}),
               "for": sorted({f for s in qs for f in s.get("for") or []})}
        for db in ("pubmed", "openalex", "scopus", "psycinfo", "embase", "cinahl", "web_of_science"):
            if qs and all(s.get(db) for s in qs):
                out[db] = " OR ".join(f"({' '.join(str(s[db]).split())})" for s in qs)
        return out
    for s in strategies.get("strategies") or []:
        if s.get("id") == sid:
            return s
    known = ", ".join(s.get("id", "?") for s in strategies.get("strategies") or [])
    raise KeyError(f"no strategy {sid!r} in screening/strategies.yaml (known: {known})")


def expand_query(strategies: dict, sid: str, db: str) -> str:
    """The verbatim query a strategy runs on a database, ${blocks} pasted in."""
    st = strategy(strategies, sid)
    q = st.get(db)
    if not q:
        dbs = [k for k in ("pubmed", "openalex", "scopus", "embase", "psycinfo", "cinahl", "web_of_science") if st.get(k)]
        raise KeyError(f"strategy {sid} has no {db} query (it has: {', '.join(dbs) or 'none'})")
    blocks = dict((strategies.get("blocks") or {}).get(db) or {})
    try:
        out = string.Template(str(q)).substitute({k: " ".join(str(v).split()) for k, v in blocks.items()})
    except KeyError as e:
        raise KeyError(f"strategy {sid} uses block {e} that has no {db} version under blocks.{db}") from None
    return " ".join(out.split())


def strategy_years(strategies: dict, sid: str | None = None) -> str | None:
    """The publication-year window of a strategy: its own `years`, else the protocol's."""
    if sid:
        st = strategy(strategies, sid)
        if st.get("years"):
            return str(st["years"])
    return str(strategies["years"]) if strategies.get("years") else None


def year_window(spec: str | None) -> tuple[int | None, int | None]:
    m = re.match(r"^\s*(\d{4})?\s*-\s*(\d{4})?\s*$", str(spec or ""))
    if not m:
        return None, None
    return (int(m.group(1)) if m.group(1) else None), (int(m.group(2)) if m.group(2) else None)


def query_for_run(strategies: dict, sid: str, db: str) -> str:
    """The string to run in a database's own interface. For Scopus the year window
    is part of the string (PUBYEAR); PubMed and OpenAlex get it as a filter."""
    q = expand_query(strategies, sid, db)
    lo, hi = year_window(strategy_years(strategies, sid))
    if db == "scopus" and (lo or hi):
        q = f"({q})" + (f" AND PUBYEAR > {lo - 1}" if lo else "") + (f" AND PUBYEAR < {hi + 1}" if hi else "")
    return q


def protocol_fingerprint(root: Path = ROOT) -> str:
    h = hashlib.sha256()
    for rel in PROTOCOL_FILES:
        p = root / rel
        h.update(rel.encode())
        h.update(p.read_bytes() if p.exists() else b"")
    return h.hexdigest()[:12]


def protocol_state(root: Path = ROOT) -> dict:
    """Fingerprint, version, status and whether the protocol files are committed.

    `locked` is True only when strategies.yaml says `status: locked` *and* git
    reports both protocol files committed and unchanged. `committed` is None when
    git cannot be asked (no git, not a checkout)."""
    st = load_strategies(root)
    state = {"fingerprint": protocol_fingerprint(root), "version": st.get("version"), "status": st.get("status"),
             "committed": None, "commit": None, "locked": False}
    env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0"}
    try:
        r = subprocess.run(["git", "status", "--porcelain", "--", *PROTOCOL_FILES], cwd=root, env=env,
                           capture_output=True, text=True, timeout=20)
        if r.returncode == 0:
            state["committed"] = not r.stdout.strip()
            c = subprocess.run(["git", "log", "-1", "--format=%h", "--", *PROTOCOL_FILES], cwd=root, env=env,
                               capture_output=True, text=True, timeout=20)
            state["commit"] = c.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        pass
    state["locked"] = state["status"] == "locked" and state["committed"] is True
    return state


# ---------------------------------------------------------------------------
# Re-baselining: the legacy bibliography becomes a benchmark, not a decision
# ---------------------------------------------------------------------------

def _legacy(d: dict) -> bool:
    return str(d.get("by") or "").lower() == "legacy"


def is_benchmark(cand: dict) -> bool:
    """A paper the curator judged relevant before the protocol existed: it was
    read in full and findings were extracted (legacy full-text include). Used to
    measure whether the searches find what is already known to be relevant."""
    if cand.get("benchmark"):
        return True
    return any(_legacy(d) and d.get("stage") == "full_text" and d.get("decision") == "include"
               for d in cand.get("screening") or [])


def rebaseline(candidates: list[dict], date: str, protocol: str | None = None) -> dict:
    """Move every legacy decision out of `screening` into `legacy`, so each
    candidate is screened afresh under the protocol. Legacy includes become the
    benchmark set (`benchmark: true`). Nothing is deleted: `legacy.decisions`
    keeps what was recorded, with the date of the re-baseline. Idempotent."""
    out = {"benchmark": 0, "refused": 0, "candidates": 0}
    for c in candidates:
        legacy = [d for d in c.get("screening") or [] if _legacy(d)]
        if not legacy:
            continue
        if any(d.get("stage") == "full_text" and d.get("decision") == "include" for d in legacy):
            c["benchmark"] = True
            out["benchmark"] += 1
        elif any(d.get("decision") == "exclude" for d in legacy):
            out["refused"] += 1
        c["screening"] = [d for d in c.get("screening") or [] if not _legacy(d)]
        rec = c.setdefault("legacy", {})
        rec.setdefault("decisions", []).extend(legacy)
        rec["rebaselined"] = date
        if protocol:
            rec["protocol"] = protocol
        out["candidates"] += 1
    return out


def kb_buckets(root: Path = ROOT) -> dict[str, set[str]]:
    """@Key -> the KB folders its findings live in (drafts and canonical)."""
    out: dict[str, set[str]] = collections.defaultdict(set)
    for base in (root / "drafts", root):
        for b in CANONICAL_BUCKETS + ("ingredients",):
            d = base / b
            if not d.is_dir():
                continue
            for p in sorted(d.glob("*.md")):
                m = re.match(r"^(.*)__(\S+)\.md$", p.name)
                if m:
                    out[f"@{m.group(2)}"].add(b)
                try:
                    fm, _ = parse_markdown(p)
                except Exception:  # noqa: BLE001
                    continue
                for x in fm.get("findings") or []:
                    if isinstance(x, dict) and re.match(r"^@[A-Za-z]", str(x.get("citation") or "")):
                        out[str(x["citation"])].add(b)
    return dict(out)


def benchmark_hits(records: list[dict], candidates: list[dict]) -> list[dict]:
    """Benchmark candidates that a set of search records (not yet merged) would find."""
    bench = [c for c in candidates if is_benchmark(c) and not c.get("duplicate_of")]
    index = build_identity_index(bench)
    hit: dict[str, dict] = {}
    for r in records:
        c = find_duplicate(r, index)
        if c is not None:
            hit[c["id"]] = c
    return list(hit.values())


def recall(candidates: list[dict], searches: list[dict], strategies: dict, buckets: dict[str, set[str]]) -> dict:
    """Relative recall of the searches against the benchmark (legacy includes).

    overall: benchmark papers found by any database search / all benchmark papers.
    byStrategy: for each strategy, the benchmark papers in its KB folders
    (`buckets`) and how many of them its runs found — the number to look at
    before screening; a strategy that misses papers its question should find
    needs another term. missed: the benchmark papers no search found, for
    the curator to classify (out of scope under §2, or a search gap)."""
    bench_all = [c for c in candidates if is_benchmark(c) and not c.get("duplicate_of")]
    lo, hi = year_window(strategy_years(strategies))
    in_window = (lambda c: not ((lo and (c.get("year") or 9999) < lo) or (hi and (c.get("year") or 0) > hi)))
    # A benchmark paper the protocol has since excluded at full text (for a reason other than
    # not retrieving it) is out of scope: it no longer counts against the searches.
    def out_of_scope(c):
        d = last_decision(c, "full_text")
        return bool(d and d.get("decision") == "exclude" and d.get("reason") != "not_retrieved" and not _legacy(d))
    outside = [c for c in bench_all if not in_window(c)]
    excluded = [c for c in bench_all if in_window(c) and out_of_scope(c)]
    bench = [c for c in bench_all if in_window(c) and not out_of_scope(c)]
    s_by_id = {str(s.get("id")): s for s in searches}

    def found_by(c):
        sids, strats, dbs = set(), set(), set()
        for src in c.get("sources") or []:
            if isinstance(src, dict) and src.get("search"):
                s = s_by_id.get(str(src["search"])) or {}
                sids.add(str(src["search"]))
                if s.get("strategy"):
                    strats.add(str(s["strategy"]))
                if s.get("database"):
                    dbs.add(str(s["database"]))
        return sids, strats, dbs

    rows = []
    for c in bench:
        sids, strats, dbs = found_by(c)
        rows.append({"id": c["id"], "key": c.get("key"), "title": c.get("title"), "year": c.get("year"),
                     "buckets": sorted(buckets.get(c.get("key") or "", set())), "searches": sorted(sids),
                     "strategies": sorted(strats), "databases": sorted(dbs)})
    found = [r for r in rows if r["searches"]]
    by_strategy = []
    for st in strategies.get("strategies") or []:
        sid = st.get("id")
        runs = [s for s in searches if s.get("strategy") == sid]
        want = set(st.get("buckets") or [])
        scope = [r for r in rows if want & set(r["buckets"])]
        hit = [r for r in scope if sid in r["strategies"]]
        by_strategy.append({"id": sid, "question": st.get("question"), "runs": len(runs),
                            "databases": sorted({str(s.get("database")) for s in runs}),
                            "inScope": len(scope), "found": len(hit),
                            "recall": (len(hit) / len(scope)) if (scope and runs) else None,
                            "missed": [r["id"] for r in scope if sid not in r["strategies"]] if runs else []})
    by_db = collections.Counter(d for r in found for d in r["databases"])
    brief = (lambda c: {"id": c["id"], "key": c.get("key"), "year": c.get("year"), "title": c.get("title"),
                        "reason": (last_decision(c, "full_text") or {}).get("reason")})
    return {"benchmark": len(rows), "found": len(found), "benchmarkAll": len(bench_all),
            "window": strategy_years(strategies), "outsideWindow": [brief(c) for c in outside],
            "excludedUnderProtocol": [brief(c) for c in excluded],
            "recall": (len(found) / len(rows)) if rows and searches else None,
            "byDatabase": dict(by_db), "byStrategy": by_strategy,
            "missed": [r for r in rows if not r["searches"]]}


# ---------------------------------------------------------------------------
# Prioritised screening: benchmark split and the stopping rule (§4.1)
# ---------------------------------------------------------------------------

def prioritised_config(strategies: dict) -> dict:
    cfg = dict(strategies.get("prioritised_screening") or {})
    stop = dict(cfg.get("stop") or {})
    stop.setdefault("min_screened_fraction", 0.30)
    stop.setdefault("consecutive_exclusions", 200)
    stop.setdefault("validation_found", 0.95)
    cfg["stop"] = stop
    cfg.setdefault("seed", 1)
    cfg.setdefault("prior_fraction", 0.5)
    return cfg


def benchmark_split(candidates: list[dict], strategies: dict) -> tuple[set[str], set[str]]:
    """(prior ids, validation ids) among the in-window benchmark papers — a seeded, reproducible split."""
    import prioritise as P
    cfg = prioritised_config(strategies)
    lo, hi = year_window(strategy_years(strategies))
    prior, val = set(), set()
    for c in candidates:
        if not is_benchmark(c) or c.get("duplicate_of"):
            continue
        y = c.get("year")
        if (lo and (y or 9999) < lo) or (hi and (y or 0) > hi):
            continue
        (prior if P.is_prior(c["id"], cfg["seed"], float(cfg["prior_fraction"])) else val).add(c["id"])
    return prior, val


def _person_ta(c: dict) -> dict | None:
    d = last_decision(c, "title_abstract")
    return d if d and not _legacy(d) else None


def stopping_state(candidates: list[dict], strategies: dict) -> dict:
    """Where prioritised screening stands against the stopping rule."""
    cfg = prioritised_config(strategies)
    stop = cfg["stop"]
    db = [c for c in candidates if not c.get("duplicate_of") and arm_of(c) == "databases" and not ruled_out(c)]
    screened = [c for c in db if _person_ta(c) and _person_ta(c).get("reason") != "not_screened_stopping_rule"]
    events = []
    for c in db:
        for d in c.get("screening") or []:
            if d.get("stage") == "title_abstract" and d.get("role") is None and not _legacy(d) and d.get("seq"):
                events.append((int(d["seq"]), d.get("decision")))
    events.sort()
    run = 0
    for _, dec in reversed(events):
        if dec != "exclude":
            break
        run += 1
    _, val = benchmark_split(candidates, strategies)
    val_db = [c for c in db if c["id"] in val]
    val_found = [c for c in val_db if _person_ta(c)]
    n = len(db)
    frac = len(screened) / n if n else 0.0
    vfrac = len(val_found) / len(val_db) if val_db else None
    checks = {"screened": frac >= float(stop["min_screened_fraction"]),
              "consecutive": run >= int(stop["consecutive_exclusions"]),
              "validation": vfrac is not None and vfrac >= float(stop["validation_found"])}
    return {"records": n, "screened": len(screened), "fraction": frac, "consecutiveExclusions": run,
            "validation": len(val_db), "validationScreened": len(val_found), "validationFraction": vfrac,
            "stop": stop, "checks": checks, "met": bool(n) and all(checks.values()),
            "included": sum(1 for c in screened if _person_ta(c).get("decision") in ("include", "unsure"))}


# ---------------------------------------------------------------------------
# Dual screening on a sample: agreement
# ---------------------------------------------------------------------------

def agreement(candidates: list[dict], stage: str = "title_abstract") -> dict:
    """Cohen's kappa between the decision of record and a second screener's
    `role: check` decision on the same candidates. At title/abstract `unsure`
    counts as include (it goes forward); at full text pairs with an unsure on
    either side are left out of kappa and counted."""
    pairs, skipped = [], 0
    for c in candidates:
        a, b = last_decision(c, stage), last_decision(c, stage, role=CHECK_ROLE)
        if not a or not b or _legacy(a):
            continue
        da, db_ = a.get("decision"), b.get("decision")
        if stage == "title_abstract":
            da = "include" if da == "unsure" else da
            db_ = "include" if db_ == "unsure" else db_
        elif "unsure" in (da, db_):
            skipped += 1
            continue
        pairs.append((c, da, db_, a, b))
    n = len(pairs)
    if not n:
        return {"stage": stage, "pairs": 0, "skipped": skipped, "kappa": None, "observed": None, "disagreements": []}
    agree = sum(1 for _, x, y, _, _ in pairs if x == y)
    po = agree / n
    pa = sum(1 for _, x, _, _, _ in pairs if x == "include") / n
    pb = sum(1 for _, _, y, _, _ in pairs if y == "include") / n
    pe = pa * pb + (1 - pa) * (1 - pb)
    kappa = (po - pe) / (1 - pe) if pe < 1 else 1.0
    table = collections.Counter((x, y) for _, x, y, _, _ in pairs)
    per = {}
    for who in sorted({str(b.get("by")) for *_, b in pairs}):
        sub = [x for x in pairs if str(x[4].get("by")) == who]
        m = len(sub)
        o = sum(1 for _, x, y, _, _ in sub if x == y) / m
        a_ = sum(1 for _, x, _, _, _ in sub if x == "include") / m
        b_ = sum(1 for _, _, y, _, _ in sub if y == "include") / m
        e = a_ * b_ + (1 - a_) * (1 - b_)
        per[who] = {"pairs": m, "observed": o, "kappa": (o - e) / (1 - e) if e < 1 else 1.0}
    return {"stage": stage, "pairs": n, "skipped": skipped, "observed": po, "expected": pe, "kappa": kappa,
            "byCheckScreener": per,
            "table": {f"{x}/{y}": v for (x, y), v in sorted(table.items())},
            "screeners": sorted({str(a.get("by")) for _, _, _, a, _ in pairs} | {str(b.get("by")) for *_, b in pairs}),
            "disagreements": [{"id": c["id"], "title": c.get("title"), "record": x, "check": y,
                               "record_reason": a.get("reason"), "check_reason": b.get("reason")}
                              for c, x, y, a, b in pairs if x != y]}


# ---------------------------------------------------------------------------
# One call for the export and the status script
# ---------------------------------------------------------------------------

def collect(root: Path = ROOT) -> dict:
    searches = load_searches(root)
    candidates = load_candidates(root)
    facts = kb_facts(root)
    rows = enrich(candidates, facts)
    gaps = load_gaps(root)
    strategies = load_strategies(root)
    return {
        "protocol": protocol_state(root),
        "recall": recall(candidates, searches, strategies, kb_buckets(root)),
        "agreement": {st: agreement(candidates, st) for st in STAGES},
        "stopping": stopping_state(candidates, strategies),
        "searches": searches,
        "candidates": rows,
        "prisma": prisma_counts(rows, searches),
        "coverage": coverage(rows, searches, gaps),
        "reasons": {k: {"label": v["label"], "fullTextOnly": v["ft_only"]} for k, v in REASONS.items()},
        "sourceKinds": dict(SOURCE_KINDS),
        "stageLabels": dict(STAGE_LABELS),
        "kbStates": list(KB_STATES),
        "facts": facts,
    }
