#!/usr/bin/env python3
"""Deterministic classification of pending draft blockers for focused human review.

Turns deterministic checks, frontmatter state, repair audits and independent
model review reports into a closed set of machine-readable blocker codes:
- `auto`       machine-solvable preparation or infrastructure state
- `human`      one focused judgement/check for a person
- `structural` upstream routing, anchoring, or integrity defect requiring correction
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

import yaml

AUTO_PREP_EXACT = frozenset({
    "core_profile_machine_prepared",
    "core_text_check_only",
    "pdf_visual_review_pending",
})
AGENT_AUTHOR_FLAGS = frozenset({
    "agent_source_repair_pending_human_review",
    "agent_repaired_unapproved",
})
CONVERTER_MARK_ID = "relationship-source-check"
CONVERTER_MARK_BY = "agent:relationship-converter"
PREDICTOR_LIKE_ENTITY_RE = re.compile(
    r"^(age|sex|gender|lesion_volume|lesion_size|total_lesion|"
    r"time_post|time_since|education|handedness|stroke_severity|initial_aphasia)"
)
_FIELD_SUPPORT_ORDER = {
    "confounders_not_controlled": ("confounders", "statistics", "method", "claim"),
    "confounders_controlled": ("confounders", "statistics", "method", "claim"),
    "statistics": ("statistics", "claim"),
    "sample.n": ("sample", "claim"),
    "sample.phase": ("sample", "claim"),
    "sample.population": ("sample", "claim"),
    "sample.time_post_onset": ("sample", "claim"),
    "method": ("method", "statistics", "claim"),
    "author_limitations": ("limitation", "claim"),
}
_LABELS = {
    "bucket_tier_b": "Policy review required for this entry category",
    "evidence_tier_b": "Evidence type requires human review",
    "strength_tier_b": "Evidence strength requires human review",
    "needs_consolidation": "Possible duplicate of an existing finding from this paper",
    "prior_paper_reconciliation": "Reconcile with earlier curated decisions for this paper",
    "publication_correction": "Verify source-repair correction recorded before publication",
    "agent_authored": "Verify agent-repaired text and provenance against the source PDF",
    "phase_span": "Verify recovery phase classification against the reported time range",
    "model_concern": "Check the point flagged by the independent model reviewer",
    "numeric_text_layer_damaged": "Verify numbers from the PDF page image (damaged text layer)",
    "contradictions": "Resolve recorded contradictions against the source paper",
    "unresolved_mark": "Resolve open reviewer mark against the source PDF",
    "new_region_slug": "Novel region slug needs canonical anchoring before approval",
    "misrouted_bucket": "Entry appears mis-routed into regions/ and needs re-bucketing",
    "identity_changed": "Repair altered finding identity (id, citation, target, or target_kind)",
    "quote_absent": "One or more quoted passages did not match the source PDF",
    "schema_invalid": "Draft frontmatter failed schema validation",
    "screening_hold": "Paper is currently held in screening",
    "multi_finding": "Draft contains zero or multiple findings (needs per-finding split/review)",
    "unclassified": "Unclassified review blocker requires full human review",
    "review_incomplete": "Model review run hit an infrastructure or token-limit error",
}


def is_auto_prep_flag(flag: str) -> bool:
    return flag in AUTO_PREP_EXACT or flag.startswith(("not_transcribed:", "proposed_concept:"))


def _bucket_for(draft_path: Path, root: Path) -> str:
    try:
        rel = draft_path.resolve().relative_to((root / "drafts").resolve())
        if rel.parts:
            return rel.parts[0]
    except Exception:
        pass
    parts = draft_path.parts
    if len(parts) >= 2:
        return parts[-2]
    return "?"


def _page(value):
    try:
        return int(value) if int(value) > 0 else None
    except (TypeError, ValueError):
        return None


def _passage_for_field(finding: dict | None, field: str | None = None) -> tuple[int | None, str | None]:
    if not isinstance(finding, dict):
        return None, None
    passages = [p for p in (finding.get("source_passages") or []) if isinstance(p, dict)]
    if not passages:
        return None, None
    wanted = _FIELD_SUPPORT_ORDER.get(field or "", ("claim",))
    for sup in wanted:
        for p in passages:
            if p.get("supports") == sup and p.get("page") and p.get("quote"):
                return _page(p["page"]), str(p["quote"])
    for p in passages:
        if p.get("page") and p.get("quote"):
            return _page(p["page"]), str(p["quote"])
    return None, None


def _add_blocker(
    bucket_map: dict[str, dict[str, Any]],
    *,
    code: str,
    kind: str,
    detail: str,
    field: str | None = None,
    page: int | None = None,
    quote: str | None = None,
    label: str | None = None,
) -> None:
    existing = bucket_map.get(code)
    if existing is None:
        base_label = label or _LABELS.get(code)
        if base_label is None and code.startswith("repair_unresolved:"):
            base_label = f"Confirm unresolved field ({code.split(':', 1)[1]}) from source PDF"
        if base_label is None and code.startswith("model_concern:"):
            base_label = f"Check model reviewer concern ({code.split(':', 1)[1].replace('_', ' ')})"
        bucket_map[code] = {
            "code": code,
            "kind": kind,
            "label": base_label or code,
            "detail": detail.strip(),
            "field": field,
            "page": page,
            "quote": quote,
        }
        return
    if detail and detail.strip() and detail.strip() not in existing["detail"]:
        existing["detail"] = f"{existing['detail']}; {detail.strip()}" if existing["detail"] else detail.strip()
    if existing["page"] is None and page is not None:
        existing["page"] = page
    if existing["quote"] is None and quote is not None:
        existing["quote"] = quote
    if existing["field"] is None and field is not None:
        existing["field"] = field


def _repair_phase_problem(finding: dict) -> str | None:
    from repair_for_auto_review import phase_problem
    return phase_problem(finding)


def _latest_report_run(report: dict | None, draft_sha256: str | None) -> dict | None:
    if not isinstance(report, dict) or not draft_sha256:
        return None
    runs = report.get("runs") or []
    latest_hold = None
    for run in reversed(runs):
        if not isinstance(run, dict):
            continue
        if run.get("mode") == "manual_review" or not run.get("llm_review"):
            continue
        if run.get("draft_sha256") not in ({draft_sha256} if isinstance(draft_sha256, str) else draft_sha256):
            continue
        if isinstance(run['llm_review'], dict) and run['llm_review'].get('preflight_hold'):
            if latest_hold is None:
                latest_hold = run
            continue  # A skipped model call cannot clear a substantive reading.
        return run
    return latest_hold


def _extract_model_opinion(report_run: dict | None) -> tuple[dict | None, bool, list[tuple[str, str]]]:
    """Return (model_opinion, incomplete_flag, [(code, detail), ...]) from a matching report run."""
    if not isinstance(report_run, dict):
        return None, False, []
    llm = report_run.get("llm_review")
    if not isinstance(llm, dict) or not llm:
        return {"summary": "Model review payload is unreadable"}, True, []

    vote_reviews = llm.get("vote_reviews") or []
    guardrails = [str(g) for g in (llm.get("guardrails") or [])]
    if any("failed to reach Ollama" in g for g in guardrails):
        return (
            {
                "model": llm.get("model"),
                "agree": 0,
                "total": len(vote_reviews),
                "summary": "Model reviewer could not reach Ollama",
            },
            True,
            [],
        )

    if llm.get("preflight_hold"):
        return {"summary": "Automatic review held before model calls; no completed model reading"}, False, []

    if not vote_reviews:
        return {"summary": "Model review has no completed votes"}, True, []

    vote_verdicts: list[str | None] = []
    agree = 0
    fallbacks = []
    failing_keys: dict[str, list[str]] = {}
    has_incomplete_vote = llm.get("independent") is not True or bool(llm.get("incomplete")) or any(
        any(token in g.lower() for token in ("no paper text", "no source text", "paper text unavailable"))
        for g in guardrails)
    for vote in vote_reviews:
        if not isinstance(vote, dict):
            has_incomplete_vote = True
            continue
        parsed = vote.get("parsed") if isinstance(vote.get("parsed"), dict) else None
        verdict = (parsed or {}).get("overall_verdict")
        vote_verdicts.append(verdict)
        if vote.get("error") or not parsed or verdict not in ("approve", "defer", "reject"):
            has_incomplete_vote = True
            continue
        probs = [str(p) for p in (vote.get("problems") or [])]
        numeric = vote.get('numeric_problems') or []
        damage_only = bool(numeric) and all(isinstance(p, dict) and p.get('code') == 'numeric_text_layer_damaged' for p in numeric)
        if vote.get('incomplete') or vote.get('thinking_fallback') or (numeric and not damage_only) or (probs and not (damage_only and len(probs) == len(numeric))):
            has_incomplete_vote = True
        if vote.get('thinking_fallback'):
            fallbacks.append(str(vote['thinking_fallback']))
        failed_checks = any(isinstance(pf, dict) and any(pf.get(k) is False for k in
            ('passage_present', 'passage_supports_field', 'relationship_faithful', 'strength_fair', 'numbers_match', 'limitations_captured'))
            for pf in (parsed or {}).get('per_finding') or [])
        if verdict == 'approve' and not probs and not numeric and not vote.get('incomplete') and not vote.get('thinking_fallback') and not failed_checks:
            agree += 1
        if parsed:
            vote_concerns = {}
            rationale = str(parsed.get("rationale") or "").strip()
            for pf in parsed.get("per_finding") or []:
                if not isinstance(pf, dict):
                    continue
                for key in (
                    "passage_present",
                    "passage_supports_field",
                    "relationship_faithful",
                    "strength_fair",
                    "numbers_match",
                    "limitations_captured",
                ):
                    if pf.get(key) is False:
                        detail = str(pf.get("concern") or rationale or key).strip()
                        vote_concerns.setdefault(key, []).append(detail)
                om = str(pf.get("omissions") or "").strip()
                if verdict != "approve" and om and om.lower() not in ("none", "none material", "none."):
                    vote_concerns.setdefault("omissions", []).append(om)
                co = str(pf.get("concern") or "").strip()
                if verdict != "approve" and co and co.lower() not in ("none", "none material", "none.") and not vote_concerns:
                    vote_concerns.setdefault("concern", []).append(co)
            if verdict != "approve" and not vote_concerns:
                vote_concerns.setdefault("concern", []).append(rationale or "A completed model reading did not approve; review the source finding.")

            for key, notes in vote_concerns.items():
                failing_keys.setdefault(key, []).extend(notes)

    if any("response was not a JSON object" in g or "truncated" in g.lower() for g in guardrails):
        has_incomplete_vote = True

    opinion = {
        "model": llm.get("model"),
        "agree": agree,
        "total": len(vote_reviews),
        "verdicts": vote_verdicts,
        "thinking_fallbacks": fallbacks,
        "summary": (
            f"{agree} of {len(vote_reviews)} recorded model readings passed the source checks and agreed ({llm.get('model')}) — an opinion, not an approval"
            if llm.get("model") and vote_reviews
            else "Model review recorded"
        ),
    }

    if fallbacks:
        opinion['summary'] += '; uncalibrated non-thinking fallback retained for inspection, not counted as a valid vote'

    concern_items: list[tuple[str, str]] = []
    if failing_keys:
        if len(failing_keys) == 1:
            k, notes = next(iter(failing_keys.items()))
            concern_items.append(("model_concern", f"{k}: {notes[0]}"))
        else:
            for k, notes in sorted(failing_keys.items()):
                concern_items.append((f"model_concern:{k}", notes[0]))
    return opinion, has_incomplete_vote, concern_items


def _map_repair_problems(
    repair_audit: dict | None,
    first_finding: dict | None,
    blockers: dict[str, dict[str, Any]],
) -> None:
    if not isinstance(repair_audit, dict):
        return
    problems = [str(p) for p in (repair_audit.get("problems") or []) if p]
    if not problems:
        return
    for pr in problems:
        mapped_specific = False
        if pr.startswith("Unresolved preparation flag: "):
            raw_flag = pr.split(": ", 1)[1].strip()
            field = raw_flag.split(":", 1)[1] if raw_flag.startswith("not_transcribed:") else raw_flag
            page, quote = _passage_for_field(first_finding, field)
            _add_blocker(
                blockers,
                code=f"repair_unresolved:{field}",
                kind="human",
                detail=f"Repair left unresolved: {raw_flag}",
                field=field,
                page=page,
                quote=quote,
            )
            mapped_specific = True
        elif pr.startswith("Observed time range spans recovery phases") or pr.startswith("Recovery phase conflicts"):
            page, quote = _passage_for_field(first_finding, "sample.phase")
            _add_blocker(blockers, code="phase_span", kind="human", detail=pr, field="sample.phase", page=page, quote=quote)
            mapped_specific = True
        elif "consolidation" in pr or "already represented in a canonical finding" in pr:
            page, quote = _passage_for_field(first_finding, "claim")
            _add_blocker(blockers, code="needs_consolidation", kind="human", detail=pr, field="claim", page=page, quote=quote)
            mapped_specific = True
        elif pr.startswith("Finding identity changed"):
            page, quote = _passage_for_field(first_finding, "claim")
            _add_blocker(blockers, code="identity_changed", kind="structural", detail=pr, field="target", page=page, quote=quote)
            mapped_specific = True
        elif pr.startswith("Evidence strength changed"):
            page, quote = _passage_for_field(first_finding, "claim")
            _add_blocker(blockers, code="strength_tier_b", kind="human", detail=pr, field="strength", page=page, quote=quote)
            mapped_specific = True
        elif pr.startswith("not every passage matched the PDF") or pr.startswith("PDF quote match"):
            page, quote = _passage_for_field(first_finding, "claim")
            _add_blocker(blockers, code="quote_absent", kind="structural", detail=pr, field="source_passages", page=page, quote=quote)
            mapped_specific = True
        elif pr.startswith("numeric source quote"):
            page, quote = _passage_for_field(first_finding, "statistics")
            _add_blocker(blockers, code="numeric_text_layer_damaged", kind="human", detail=pr, field="statistics", page=page, quote=quote)
            mapped_specific = True
        elif pr.startswith("No source-based change after feedback"):
            fb = repair_audit.get("feedback") or []
            detail = "; ".join(str(x) for x in fb) if fb else pr
            page, quote = _passage_for_field(first_finding, "claim")
            _add_blocker(blockers, code="model_concern", kind="human", detail=detail, field="claim", page=page, quote=quote)
            mapped_specific = True
        if not mapped_specific:
            page, quote = _passage_for_field(first_finding, "claim")
            _add_blocker(blockers, code="unclassified", kind="structural", detail=pr,
                         field="claim", page=page, quote=quote)


def classify(
    fm: dict,
    draft_path: Path,
    root: Path,
    *,
    checks: list[Any] | None = None,
    repair_audit: dict | None = None,
    report: dict | None = None,
    screening_blocked: str | None = None,
    draft_sha256: str | None = None,
) -> dict[str, Any]:
    """Classify a draft into `ready_0`, `focused_1`, `multi`, or `hold_infra`."""
    import auto_review as ar

    bucket = _bucket_for(draft_path, root)
    findings = fm.get("findings") or []
    first_finding = findings[0] if findings and isinstance(findings[0], dict) else None
    claim_page, claim_quote = _passage_for_field(first_finding, "claim")

    auto_remaining: list[str] = []
    blockers: dict[str, dict[str, Any]] = {}

    has_prep_flags = any(
        isinstance(f, dict) and any(is_auto_prep_flag(str(fl)) for fl in ((f.get("provenance") or {}).get("flags") or []))
        for f in findings
    )
    if has_prep_flags:
        auto_remaining.append("prep_flags")
    has_low_conf = any(isinstance(f, dict) and (f.get("provenance") or {}).get("confidence") == "low" for f in findings)
    if has_low_conf:
        auto_remaining.append("confidence_low")

    # Build lightweight static checks when caller did not supply them (no PDF parse here)
    if checks is None:
        checks = [
            ar.check_schema_validates(fm, draft_path),
            ar.check_provenance_not_low(fm),
            ar.check_no_contradictions(fm),
            ar.check_no_human_review_flags(fm),
            ar.check_cross_finding_consistency(fm),
            ar.Check("pdf_quote_match", passed=None, blocker=True, details=["PDF check not run"]),
        ]

    # Screening hold and structural draft checks
    if screening_blocked:
        _add_blocker(blockers, code="screening_hold", kind="structural", detail=screening_blocked, page=claim_page, quote=claim_quote)
    if len(findings) != 1:
        _add_blocker(
            blockers,
            code="multi_finding",
            kind="structural",
            detail=f"Draft has {len(findings)} findings; focused queue handles single-finding drafts",
            page=claim_page,
            quote=claim_quote,
        )

    # Mis-routed entries in regions/
    if bucket == "regions":
        eid = str(fm.get("id") or "")
        if any(isinstance(f, dict) and f.get("method") == "behavioral_only" for f in findings):
            _add_blocker(blockers, code="misrouted_bucket", kind="structural", detail="behavioral_only method routed into regions/", field="method", page=claim_page, quote=claim_quote)
        if PREDICTOR_LIKE_ENTITY_RE.match(eid):
            _add_blocker(blockers, code="misrouted_bucket", kind="structural", detail=f"Non-anatomical predictor entity '{eid}' routed into regions/", field="id", page=claim_page, quote=claim_quote)
        if any(isinstance(f, dict) and f.get("target_kind") in ("region", "therapy") for f in findings):
            _add_blocker(blockers, code="misrouted_bucket", kind="structural", detail="Anatomical entry targets another region or therapy", field="target_kind", page=claim_page, quote=claim_quote)

    # Map every reason string emitted by classify_tier()
    _, tier_reasons = ar.classify_tier(fm, checks, draft_path, root=root)
    pdf_check = next((c for c in checks if getattr(c, "name", None) == "pdf_quote_match"), None)

    for reason in tier_reasons:
        if reason.startswith("bucket "):
            _add_blocker(blockers, code="bucket_tier_b", kind="human", detail=reason, page=claim_page, quote=claim_quote)
        elif reason == "schema not clean":
            schema_chk = next((c for c in checks if getattr(c, "name", None) == "schema_valid"), None)
            detail = "; ".join(schema_chk.details[:3]) if schema_chk and schema_chk.details else reason
            _add_blocker(blockers, code="schema_invalid", kind="structural", detail=detail, page=claim_page, quote=claim_quote)
        elif reason == "PDF quote match not run or not passed":
            if pdf_check is not None and pdf_check.passed is False:
                detail = "; ".join(pdf_check.details) if pdf_check.details else reason
                _add_blocker(blockers, code="quote_absent", kind="structural", detail=detail, field="source_passages", page=claim_page, quote=claim_quote)
            else:
                if "quote_check_pending" not in auto_remaining:
                    auto_remaining.append("quote_check_pending")
        elif reason == "not every passage matched the PDF exactly":
            _add_blocker(blockers, code="quote_absent", kind="structural", detail=reason, field="source_passages", page=claim_page, quote=claim_quote)
        elif reason == "new entry id (not appending to an existing entry)":
            _add_blocker(blockers, code="new_region_slug", kind="structural", detail=f"Novel region id '{fm.get('id')}' needs canonical anchoring", field="id", page=claim_page, quote=claim_quote)
        elif reason == "existing finding for the same paper and target needs consolidation":
            _add_blocker(blockers, code="needs_consolidation", kind="human", detail=reason, field="target", page=claim_page, quote=claim_quote)
        elif ": confidence=" in reason:
            if not reason.endswith("='low'") and not reason.endswith("=low"):
                _add_blocker(blockers, code="unclassified", kind="structural", detail=reason, page=claim_page, quote=claim_quote)
        elif reason.endswith(": has substantive provenance.flags"):
            fid = reason.split(":", 1)[0]
            target_f = next((f for f in findings if isinstance(f, dict) and str(f.get("id")) == fid), first_finding)
            for fl in ((target_f or {}).get("provenance") or {}).get("flags") or []:
                s = str(fl)
                if s in ar.WORKFLOW_FLAGS or is_auto_prep_flag(s):
                    continue
                if s in AGENT_AUTHOR_FLAGS:
                    _add_blocker(blockers, code="agent_authored", kind="human", detail=f"Flag: {s}", field="provenance.flags", page=claim_page, quote=claim_quote)
                elif s == "prior_paper_decisions_reconciliation_pending":
                    _add_blocker(blockers, code="prior_paper_reconciliation", kind="human", detail="Prior human decisions for this paper still need reconciliation", field="provenance.flags", page=claim_page, quote=claim_quote)
                elif s == "publication_correction_pending_human_verification":
                    _add_blocker(blockers, code="publication_correction", kind="human", detail="Verify prior source correction against original paper", field="provenance.flags", page=claim_page, quote=claim_quote)
                elif s == "original_mapper_failed_method_evidence_binding":
                    p, q = _passage_for_field(target_f, "method")
                    _add_blocker(blockers, code="repair_unresolved:method", kind="human", detail="Original mapper failed method-evidence binding", field="method", page=p, quote=q)
                else:
                    _add_blocker(blockers, code="unclassified", kind="structural", detail=f"Unrecognized provenance flag: {s}", field="provenance.flags", page=claim_page, quote=claim_quote)
        elif ": strength=" in reason:
            _add_blocker(blockers, code="strength_tier_b", kind="human", detail=reason, field="strength", page=claim_page, quote=claim_quote)
        elif ": evidence_quality=" in reason:
            _add_blocker(blockers, code="evidence_tier_b", kind="human", detail=reason, field="evidence_quality", page=claim_page, quote=claim_quote)
        elif reason.endswith(": has contradictions"):
            _add_blocker(blockers, code="contradictions", kind="human", detail=reason, field="contradictions", page=claim_page, quote=claim_quote)
        else:
            _add_blocker(blockers, code="unclassified", kind="structural", detail=reason, page=claim_page, quote=claim_quote)

    for check in checks:
        if check.passed is False and check.name not in {
            "schema_valid", "pdf_quote_match", "all_findings_confidence_high", "no_low_confidence_findings",
            "no_contradictions", "no_human_review_flags",
        }:
            _add_blocker(blockers, code="unclassified", kind="structural",
                         detail=f"{check.name}: {'; '.join(check.details or [])}")

    # Agent identity folded into single `agent_authored` blocker
    agent_authored = (
        str(fm.get("created_by") or "").startswith("agent:source-repair")
        or any(isinstance(f, dict) and str((f.get("provenance") or {}).get("extracted_by") or "").startswith("agent:source-repair") for f in findings)
    )
    if agent_authored:
        _add_blocker(blockers, code="agent_authored", kind="human", detail="Reconstructed by unversioned agent:source-repair (26 Nov)", field="provenance.extracted_by", page=claim_page, quote=claim_quote)

    from review_identity import lineage
    unknown_authors = [row for row in lineage(fm) if not row['model_tag']]
    if unknown_authors and not agent_authored:
        _add_blocker(blockers, code='agent_authored', kind='human',
                     detail='Unresolved content-author identity: ' + '; '.join(f"{row['role']}: {row['identity']!r}" for row in unknown_authors),
                     field='provenance', page=claim_page, quote=claim_quote)

    # Inspect open reviewer_marks
    for mark in fm.get("reviewer_marks") or []:
        if not isinstance(mark, dict) or str(mark.get("status") or "pending") in ("done", "dismissed"):
            continue
        mid = str(mark.get("id") or "?")
        mby = str(mark.get("by") or "")
        mpage = mark.get("page") if isinstance(mark.get("page"), int) else claim_page
        mquote = str(mark.get("quote") or "") or claim_quote
        mnote = str(mark.get("note") or "").strip()
        if mid == CONVERTER_MARK_ID and mby == CONVERTER_MARK_BY:
            _add_blocker(blockers, code=f"unresolved_mark:{mid}", label=_LABELS["unresolved_mark"], kind="human", detail=mnote or mid, field="reviewer_marks", page=mpage, quote=mquote)
        elif mid == "failed-draft-repair":
            _add_blocker(blockers, code=f"unresolved_mark:{mid}", label=_LABELS["unresolved_mark"], kind="human", detail=f"{mid}: {mnote}" if mnote else mid, field="reviewer_marks", page=mpage, quote=mquote)
        elif mid.startswith(("source-repair", "publication-source-repair")) or mby.startswith("agent:source-repair"):
            _add_blocker(blockers, code="agent_authored", kind="human", detail=f"{mid}: {mnote}" if mnote else mid, field="reviewer_marks", page=mpage, quote=mquote)
        elif mid.startswith("duplicate-canonical"):
            _add_blocker(blockers, code="needs_consolidation", kind="human", detail=f"{mid}: {mnote}" if mnote else mid, field="target", page=mpage, quote=mquote)
        else:
            _add_blocker(blockers, code=f"unresolved_mark:{mid}", label=_LABELS["unresolved_mark"], kind="human", detail=f"{mid}: {mnote}" if mnote else mid, field="reviewer_marks", page=mpage, quote=mquote)

    # Recovery-phase range check on materialized drafts
    if first_finding is not None and not has_prep_flags:
        try:
            p_err = _repair_phase_problem(first_finding)
        except Exception:
            auto_remaining.append("phase_check_failed")
            p_err = None
        if p_err:
            sp, sq = _passage_for_field(first_finding, "sample.phase")
            _add_blocker(blockers, code="phase_span", kind="human", detail=p_err, field="sample.phase", page=sp, quote=sq)

    # Matching sidecar model review report
    report_run = _latest_report_run(report, draft_sha256)
    if report_run is None and any(isinstance(run, dict) and run.get("llm_review") and run.get("mode") != "manual_review" for run in (report or {}).get("runs", [])):
        auto_remaining.append("model_review_stale")
    model_opinion, incomplete_review, concern_items = _extract_model_opinion(report_run)
    llm_run = (report_run or {}).get("llm_review")
    llm_run = llm_run if isinstance(llm_run, dict) else {}
    if llm_run.get("preflight_hold") and not blockers:
        incomplete_review = True  # A hold without a current explicit obligation is not ready.
    for vote in llm_run.get('vote_reviews') or []:
        if not isinstance(vote, dict):
            continue
        for problem in vote.get('numeric_problems') or []:
            if not isinstance(problem, dict):
                continue
            damage = problem.get('code') == 'numeric_text_layer_damaged'
            _add_blocker(blockers, code=problem.get('code') or 'numeric_evidence_invalid',
                         kind='human' if damage else 'infra',
                         label=_LABELS['numeric_text_layer_damaged'] if damage else 'Numeric source check failed; complete the source review',
                         detail=problem.get('detail', ''), field=problem.get('field'),
                         page=problem.get('page'), quote=problem.get('source_quote', ''))
    if incomplete_review:
        auto_remaining.append("review_incomplete")
        _add_blocker(blockers, code="review_incomplete", kind="infra", detail=(model_opinion or {}).get("summary") or "Incomplete model review run", page=claim_page, quote=claim_quote)
    for c_code, c_detail in concern_items:
        _add_blocker(blockers, code=c_code, kind="human", detail=c_detail, page=claim_page, quote=claim_quote)

    # Map repair audit problems when matching this draft state
    _map_repair_problems(repair_audit, first_finding, blockers)

    blocker_list = list(blockers.values())
    human_count = sum(1 for b in blocker_list if b["kind"] == "human")
    has_structural = any(b["kind"] == "structural" for b in blocker_list)

    if auto_remaining:
        state = "hold_infra"
    elif has_structural or human_count >= 2:
        state = "multi"
    elif human_count == 1:
        state = "focused_1"
    else:
        state = "ready_0"

    blocking_auto = auto_remaining
    verified = not blocking_auto and not incomplete_review

    for blocker in blocker_list:
        blocker['fingerprint'] = blocker_fingerprint(blocker, (report_run or {}).get('llm_review'))
    return {
        "state": state,
        "verified": verified,
        "blockers": blocker_list,
        "auto_remaining": auto_remaining,
        "model_opinion": model_opinion,
    }


def _load_matching_repair_audit(root: Path, draft_path: Path, draft_sha: str, fm: dict) -> dict | None:
    repairs_dir = root / "logs/auto_review/repairs" / draft_path.stem
    if not repairs_dir.is_dir():
        return None
    files = sorted(repairs_dir.glob("*.json"))
    if not files:
        return None
    try:
        latest = json.loads(files[-1].read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if latest.get("after_sha256") == draft_sha or latest.get("before_sha256") == draft_sha:
        return latest
    return None


def _load_report(root: Path, bucket: str, draft_path: Path) -> dict | None:
    p = root / "logs/auto_review" / bucket / f"{draft_path.stem}.yaml"
    if not p.is_file():
        return None
    try:
        report = yaml.load(p.read_text(encoding="utf-8"), Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
        if not isinstance(report, dict) or not isinstance(report.get("runs"), list):
            raise ValueError("Invalid review report")
        return report
    except (OSError, ValueError, yaml.YAMLError):
        # A present but unreadable review is unresolved provenance, not no review.
        return {"runs": [{"llm_review": {"unreadable": True}}]}


def classify_draft_file(
    draft_path: Path,
    root: Path,
    *,
    allow_pdf_check: bool = True,
) -> dict[str, Any]:
    """Load and classify a draft Markdown file using matching sidecars and audits."""
    import auto_review as ar
    from aphasia_kb import parse_markdown

    raw_bytes = draft_path.read_bytes()
    draft_sha = hashlib.sha256(raw_bytes).hexdigest()
    fm, _ = parse_markdown(draft_path)
    bucket = _bucket_for(draft_path, root)
    findings = fm.get("findings") or []

    report = _load_report(root, bucket, draft_path)
    from review_lineage import source_hashes
    try:
        matching_hashes = source_hashes(root, draft_path, raw_bytes, fm)
    except (ValueError, TypeError, KeyError, AttributeError, OSError) as exc:
        return dict(state='hold_infra', verified=False, blockers=[],
                    auto_remaining=['source_lineage_invalid'], model_opinion=None,
                    diagnostic='Source lineage unavailable or corrupt; preserve it for repair: '+str(exc))
    repair_audit = _load_matching_repair_audit(root, draft_path, draft_sha, fm)

    checks = [
        ar.check_schema_validates(fm, draft_path),
        ar.check_provenance_not_low(fm),
        ar.check_no_contradictions(fm),
        ar.check_no_human_review_flags(fm),
        ar.check_cross_finding_consistency(fm),
    ]

    # Recheck the current source. Historic checks do not bind current PDF bytes.
    pdf_chk = (ar.check_pdf_quote_match(fm, papers_dir=root / "papers") if allow_pdf_check
               else ar.Check("pdf_quote_match", None, blocker=True, details=["PDF check not run"]))
    checks.append(pdf_chk)
    active_repair = repair_audit
    screening_blocked = ar.screening_block(draft_path)

    return classify(
        fm,
        draft_path,
        root,
        checks=checks,
        repair_audit=active_repair,
        report=report,
        screening_blocked=screening_blocked,
        draft_sha256=matching_hashes,
    )


def blocker_fingerprint(blocker, provenance=None):
    payload = {key:value for key,value in blocker.items() if key != 'fingerprint'}
    payload['review_provenance'] = provenance
    return 'sha256:' + hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str, separators=(',', ':')).encode()).hexdigest()


def acknowledgement_problem(triage, ack):
    """Validate a focused acknowledgement against recomputed, current blockers."""
    if triage.get("state") == "ready_0" and triage.get("verified"):
        if ack is None:
            return None
        if (isinstance(ack, dict) and isinstance(ack.get("code"), str) and 0 < len(ack["code"].strip()) <= 120
                and ack.get("confirmed") is True and isinstance(ack.get("note"), str)
                and ack["note"].strip() and len(ack["note"]) <= 2000):
            return None
        return "Invalid source-check acknowledgement"
    if triage.get("state") != "focused_1" or not triage.get("verified"):
        return "Focused review is no longer ready; reload and review the current draft"
    blockers = triage.get("blockers") or []
    if len(blockers) != 1 or not isinstance(ack, dict):
        return "Confirm the current blocker and explain the source check in the review portal before CLI promotion"
    if (ack.get("code") != blockers[0]["code"] or not blockers[0].get("fingerprint")
            or ack.get("fingerprint") != blockers[0]["fingerprint"] or ack.get("confirmed") is not True
            or not isinstance(ack.get("note"), str) or not ack["note"].strip()
            or len(ack["note"]) > 2000):
        return "Blocker acknowledgement does not match the current source-check obligation"
    return None
