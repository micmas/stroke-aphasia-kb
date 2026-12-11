"""Normalise recorded extraction/review identities without guessing unknown formats."""
import re


def model_tag(value: str | None) -> str | None:
    value = str(value or '').strip().lower()
    for prefix in ('agent:', 'model:'):
        if value.startswith(prefix):
            value = value[len(prefix):]
            break
    for prefix in ('ollama-extract-cli/', 'ollama-refocus-cli/'):
        if value.startswith(prefix):
            value = value[len(prefix):]
            break
    # A tag needs an explicit version; an unversioned tool/agent label cannot
    # establish independence. Ollama namespace/model:tag names are supported.
    return value if re.fullmatch(r'[a-z0-9][a-z0-9._/-]*:[a-z0-9][a-z0-9._-]*', value) else None


def independent(extractor: str | None, reviewer: str) -> bool:
    left, right = model_tag(extractor), model_tag(reviewer)
    return bool(left and right and left != right)


def recorded_extractor(fm: dict) -> str | None:
    """Use explicit finding provenance for the known non-model converter."""
    creator = fm.get('created_by')
    if creator != 'agent:relationship-converter':
        return creator
    findings = fm.get('findings') or []
    tags = {model_tag((f.get('provenance') or {}).get('extracted_by')) for f in findings}
    if len(tags) == 1 and None not in tags:
        return 'model:' + next(iter(tags))
    return None


def lineage(fm: dict) -> list[dict]:
    """All recorded content authors; converter is mechanical, not an author.

    Unknown authors remain unresolved. No alias/model attestation is inferred.
    A missing extractor on any finding fails closed for converted drafts.
    """
    rows = []
    def add(role, value):
        rows.append({'role': role, 'identity': value, 'model_tag': model_tag(value)})
    creator = fm.get('created_by')
    if creator != 'agent:relationship-converter':
        add('created_by', creator)
    def content(node, scope):
        prov = node.get('provenance') or {}
        for role in ('extracted_by', 'source_repaired_by', 'reconstructed_by',
                     'mapped_by', 'original_mapper', 'original_extractor'):
            if role in prov:
                add(scope + '.' + role, prov[role])
        for i, item in enumerate(node.get('edits') or []):
            author = item.get('by')
            # Human edits do not resolve unknown machine authors elsewhere.
            if not str(author or '').startswith('human:'):
                add(scope + f'.edits[{i}].by', author)
    content(fm, 'entry')
    for i, finding in enumerate(fm.get('findings') or []):
        scope = f'findings[{i}]'
        content(finding, scope)
        if creator == 'agent:relationship-converter' and not (finding.get('provenance') or {}).get('extracted_by'):
            add(scope + '.extracted_by', None)
    history = fm.get('relationship_review') or {}
    for role in ('original_attempt', 'source_check'):
        record = history.get(role) or {}
        binding = record.get('binding') or {}
        if binding.get('model'):
            add('relationship_review.' + role + '.mapper', binding['model'])
        correction = record.get('publication_correction') or {}
        if correction:
            add('relationship_review.' + role + '.reconstruction', correction.get('by'))
    if not rows:
        add('created_by', None)
    return rows


def independence(fm: dict, reviewer: str) -> tuple[bool, list[str]]:
    tag = model_tag(reviewer)
    reasons = []
    if not tag:
        reasons.append('Reviewer has no explicit model tag')
    for row in lineage(fm):
        if not row['model_tag'] or row['model_tag'] == tag:
            reasons.append(f"Reviewer is not independent of {row['role']}: {row['identity']!r}")
    return not reasons, reasons
