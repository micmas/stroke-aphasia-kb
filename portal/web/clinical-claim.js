// Candidate labels are navigation aids. They cannot serve as approved claims.
export function claimRequirements(finding) {
  if (finding.source_kind !== 'proposal') return null;
  const holds = (finding.clinical_holds || []).filter(x => x.id !== 'statement_scope');
  const target = String(finding.target || '').toLowerCase();
  const statement = String(finding.claim || '').toLowerCase();
  const exposure = String(finding.source_id || '').toLowerCase();
  if (!target.trim() || target === 'outcome requires source review') holds.push({id:'candidate_structure',note:'Identify an actual clinical endpoint. Sample counts and study descriptions are context, not findings.'});
  if ((exposure.match(/\b(?:versus|vs)\b/g) || []).length > 1) holds.push({id:'comparison_separation',note:'Split the separately analysed comparisons and source-check each result before approval.'});
  if (/^(?:(?:mean|median|average)\s+)?age(?:\s|$)|sex distribution|percentage of males|proportion of males/.test(target)) holds.push({id:'study_characteristics',note:'This endpoint describes sample characteristics. Retain it as context; age or sex as a predictor of a swallowing outcome is a different result.'});
  const groups = [
    [/reaction time|transit time|kinematic|hyoid/, /\bpas\b|\bap scores?\b|penetration|aspiration/, /residue|clearance/, /\bfois\b|oral intake|tube depend/, /self.rat|quality of life|\beat.?10\b/],
    [/\bpas\b/, /\bpr\b/, /\bmss\b|murray secretion/, /\bwst\b/, /\bvfss\s+scores?\b/],
    [/lip closure/, /tongue control/, /oral residue/, /initiation of (?:the )?pharyngeal swallow/, /laryngeal elevation/, /tongue base retraction/, /oral (?:phase|transit) time/, /pharyngeal (?:phase|transit) time/],
  ];
  if (groups.some(patterns => patterns.filter(p => p.test(target)).length > 1)
      || /\b(?:vfss\s*(?:and|\/|,)\s*wst|wst\s*(?:and|\/|,)\s*vfss)\b/.test(target)
      || (target.includes('swallowing function') && target.includes('feeding and daily function'))) {
    holds.push({id:'outcome_separation',note:'This candidate combines outcomes. Split and source-check the separately analysed results, or have the extraction corrected to identify an explicitly analysed composite, before approval.'});
  }
  if (/random sequence generation|allocation concealment|selective reporting|blinding of outcome assessment/.test(target)) {
    holds.push({id:'methodological_endpoint',note:'This candidate describes methods or risk of bias. Reclassify it as study context rather than a standalone clinical result.'});
  }
  const statementProblems = [];
  if (groups[1].filter(p => p.test(statement) && !p.test(exposure)).length > 1
      || (statement.match(/\b(?:versus|vs)\b/g) || []).length > 1
      || (/\b(?:whereas|while|as well as)\b/.test(statement) && (statement.match(/\b(?:compared to|compared with|between)\b/g) || []).length > 1)) {
    statementProblems.push('The result sentence combines outcomes or comparisons. Correct it to the single source-supported result represented by this candidate.');
  }
  return { claim: finding.claim || '', label: finding.proposal_label || `${finding.source_id} → ${finding.target}`,
    origin: finding.proposal_origin || 'unverified', exposure: finding.source_id || '', target: finding.target || '', holds, statementProblems };
}

export function clinicalClaimProblems(bound, review) {
  const problems = [];
  for (const [id, requirement] of Object.entries(bound?.clinical_claim_requirements || {})) {
    if (requirement.origin === 'prior_study') {
      problems.push(`${id}: This is a cited-study result. Extract and review the original study before approval as primary evidence; you can save it for more review.`);
      continue;
    }
    const holds = (requirement.holds || []).filter(x=>x.id !== 'statement_scope');
    if (holds.length) {
      problems.push(...holds.map(x => `${id}: ${x.note}`));
      continue;
    }
    const text = review.findings?.[id]?.edits?.claim ?? requirement.claim;
    const edited = claimRequirements({source_kind:'proposal',source_id:requirement.exposure || '',target:requirement.target || '',claim:text,proposal_origin:requirement.origin});
    if (edited.statementProblems.length) { problems.push(...edited.statementProblems.map(x=>`${id}: ${x}`)); continue; }
    if (typeof text !== 'string' || text.trim().split(/\s+/).length < 6 || /→|->/.test(text)
        || text.trim() === requirement.label.trim()) {
      problems.push(`${id}: Replace the candidate labels with a source-supported result sentence. Include the population, measured outcome, actual result, comparison and timing, or state what could not be established.`);
    }
  }
  return problems;
}
