// The knowledge-base evidence port (js/kb-evidence.js) against the Python answers.
//
// export/kb-parity.json is written by scripts/export_webapp.py --fixtures with the real
// aphasia_kb / atlas_mapping code: synthetic overlap tables and what Python
// computes from them. export/stroke-aphasia-kb.json is the matching export. The JavaScript must give the same unit and region
// damage, the same matched findings with the same contributions, the same
// per-target scores and the same therapies. Rows are compared after sorting
// on their keys because pandas' default sort is not stable on ties.
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import {
  unitDamage, regionDamage, locationFindings, interpretDamage, interpretTherapies, isSymptomTarget,
  disconnectionFromFractions, evaluateLesion, labelFor, displayName, evidenceStrength, canonicalAphasiaType,
  locationCoverage, reportSettings, designWeight, cohortGroupCount, measuresReport, lesionSizeNote, locationReport,
} from '../kb-evidence.js';

const kb = JSON.parse(await readFile(new URL('../../export/stroke-aphasia-kb.json', import.meta.url), 'utf8'));
const parity = JSON.parse(await readFile(new URL('../../export/kb-parity.json', import.meta.url), 'utf8'));

const near = (a, b, tol = 1e-9) => (a === null || a === undefined ? b === null || b === undefined : Math.abs(a - b) <= tol);
const by = (...keys) => (a, b) => {
  for (const k of keys) {
    const x = a[k]; const y = b[k];
    if (x === y) continue;
    return x > y ? 1 : -1;
  }
  return 0;
};

test('the exported knowledge base has the shape the port reads', () => {
  assert.equal(kb.schemaVersion, 1);
  assert.equal(kb.findings.length, kb.version.findings);
  assert.ok(Object.keys(kb.mapping.units).length >= 50);
  assert.ok(Object.keys(kb.mapping.regions).length >= 80);
  assert.ok(kb.mapping.disconnectome.units.arcuate_fasciculus);
  assert.deepEqual(kb.version.statuses, ['approved']);
  for (const f of kb.findings) {
    assert.ok(typeof f.source_id === 'string' && f.source_kind && f.target_kind && Array.isArray(f.stages), f.id);
  }
});

for (const [name, fixture] of Object.entries(parity.cases)) {
  test(`unit and region damage match Python: ${name}`, () => {
    const units = unitDamage(fixture.input, kb.mapping);
    const expectedUnits = fixture.unitDamage.slice().sort(by('unit', 'side'));
    units.sort(by('unit', 'side'));
    assert.equal(units.length, expectedUnits.length);
    for (let i = 0; i < units.length; i += 1) {
      const got = units[i]; const want = expectedUnits[i];
      assert.equal(got.unit, want.unit); assert.equal(got.side, want.side);
      assert.equal(got.measured, want.measured, `${want.unit} ${want.side} measured`);
      assert.equal(got.overlap_voxels, want.overlap_voxels, `${want.unit} ${want.side} overlap`);
      assert.ok(near(got.lesion_pct, want.lesion_pct), `${want.unit} ${want.side} lesion_pct ${got.lesion_pct} vs ${want.lesion_pct}`);
      assert.ok(near(got.region_pct, want.region_pct), `${want.unit} ${want.side} region_pct ${got.region_pct} vs ${want.region_pct}`);
    }
    const damage = regionDamage(unitDamage(fixture.input, kb.mapping), kb.mapping).sort(by('region'));
    const expected = fixture.regionDamage.slice().sort(by('region'));
    assert.equal(damage.length, expected.length);
    for (let i = 0; i < damage.length; i += 1) {
      const got = damage[i]; const want = expected[i];
      assert.equal(got.region, want.region);
      assert.equal(got.measured, want.measured, `${want.region} measured`);
      assert.ok(near(got.lesion_pct, want.lesion_pct), `${want.region} lesion_pct ${got.lesion_pct} vs ${want.lesion_pct}`);
      assert.ok(near(got.region_pct, want.region_pct), `${want.region} region_pct ${got.region_pct} vs ${want.region_pct}`);
      assert.deepEqual(got.units_hit.slice().sort(), want.units_hit.slice().sort(), `${want.region} units_hit`);
      assert.equal(got.review, want.review);
    }
  });

  test(`matched findings, target scores and therapies match Python: ${name}`, () => {
    const damage = regionDamage(unitDamage(fixture.input, kb.mapping), kb.mapping);
    const pick = (r) => ({ region: r.region, source_id: r.source_id, finding_id: r.finding_id, predicts: r.predicts, contribution: r.contribution, design_w: r.design_w ?? 1, cohort_group: r.cohort_group ?? null });
    const rows = locationFindings(kb, damage, { minOverlap: 5, minRegion: 25 }).map(pick).sort(by('region', 'source_id', 'finding_id', 'predicts'));
    const expectedRows = fixture.locationFindings.map(pick).sort(by('region', 'source_id', 'finding_id', 'predicts'));
    assert.equal(rows.length, expectedRows.length, 'finding rows');
    for (let i = 0; i < rows.length; i += 1) {
      const { contribution, design_w, ...key } = rows[i];
      const { contribution: want, design_w: wantW, ...wantKey } = expectedRows[i];
      assert.deepEqual(key, wantKey);
      assert.ok(near(design_w, wantW, 1e-9), `${key.region}/${key.finding_id} design_w ${design_w} vs ${wantW}`);
      assert.ok(near(contribution, want, 1e-9), `${key.region}/${key.finding_id} ${contribution} vs ${want}`);
    }
    if (expectedRows.some((r) => r.design_w < 1)) assert.ok(rows.some((r) => r.design_w < 1), 'the v2.7 design penalty reaches some lesion-mapping findings');
    const imaging = interpretDamage(kb, damage, { minOverlap: 5, minRegion: 25 }).sort(by('target', 'target_kind'));
    const expectedImaging = fixture.interpretDamage.slice().sort(by('target', 'target_kind'));
    assert.equal(imaging.length, expectedImaging.length, 'targets');
    for (let i = 0; i < imaging.length; i += 1) {
      assert.equal(imaging[i].target, expectedImaging[i].target);
      assert.ok(near(imaging[i].score, expectedImaging[i].score, 1e-9), `${imaging[i].target} score`);
      assert.equal(imaging[i].n_findings, expectedImaging[i].n_findings);
      assert.deepEqual(imaging[i].citations, expectedImaging[i].citations);
      assert.deepEqual(imaging[i].contributing_regions, expectedImaging[i].contributing_regions);
      assert.equal(imaging[i].direction, expectedImaging[i].direction);
    }
    const ranked = interpretDamage(kb, damage, { minOverlap: 5, minRegion: 25 });
    const impairments = ranked.filter((r) => isSymptomTarget(kb, r.target, r.target_kind)).map((r) => r.target).slice(0, 10);
    // Python's head(10) after an unstable sort: the same score profile, and any
    // impairment chosen by one side only sits on the score tie at the cut.
    const scoreOf = new Map(ranked.map((r) => [r.target, Math.abs(r.score)]));
    const profile = (ids) => ids.map((id) => scoreOf.get(id)).sort((a, b) => b - a);
    assert.deepEqual(profile(impairments), profile(fixture.symptomImpairments));
    const boundary = profile(impairments).at(-1);
    for (const id of [...impairments, ...fixture.symptomImpairments]) {
      const inBoth = impairments.includes(id) && fixture.symptomImpairments.includes(id);
      assert.ok(inBoth || Math.abs(scoreOf.get(id) - boundary) < 1e-9, `${id} differs away from the tie at the cut`);
    }
    const therapies = interpretTherapies(kb, fixture.symptomImpairments, { maxResults: 5 })
      .map((t) => ({ therapy_id: t.therapy_id, score: t.score, lesion_matched: t.lesion_matched, citations: t.citations }))
      .sort(by('therapy_id'));
    const expectedTherapies = fixture.therapies
      .map((t) => ({ therapy_id: t.therapy_id, score: t.score, lesion_matched: t.lesion_matched, citations: t.citations }))
      .sort(by('therapy_id'));
    // Python's head(5) after an unstable sort on tied scores can pick different
    // therapies among equals; compare the score profile and every row that both
    // sides list.
    assert.deepEqual(therapies.map((t) => t.score).sort(), expectedTherapies.map((t) => t.score).sort());
    for (const want of expectedTherapies) {
      const got = therapies.find((t) => t.therapy_id === want.therapy_id);
      if (!got) continue;
      assert.deepEqual(got, want);
    }
  });
}

test('disconnection from ENIGMA streamline fractions matches Python', () => {
  const fixture = parity.disconnectome.arcuate_cut;
  const fractions = Object.fromEntries(Object.entries(fixture.fractions).map(([k, v]) => [k, v === null ? NaN : v]));
  const got = disconnectionFromFractions(fractions, kb.mapping).sort(by('region'));
  const want = fixture.regionDisconnection.slice().sort(by('region'));
  assert.deepEqual(got.map((r) => r.region), want.map((r) => r.region));
  for (let i = 0; i < got.length; i += 1) {
    assert.ok(near(got[i].region_pct, want[i].region_pct, 1e-9), `${got[i].region} ${got[i].region_pct} vs ${want[i].region_pct}`);
    assert.deepEqual(got[i].units_hit, want[i].units_hit);
    assert.equal(got[i].side, want[i].side);
  }
  const rows = locationFindings(kb, got, { minOverlap: 101, minRegion: 50 })
    .map((r) => [r.region, r.source_id, r.finding_id, r.predicts].join('|')).sort();
  const expectedRows = fixture.findings.map((r) => [r.region, r.source_id, r.finding_id, r.predicts].join('|')).sort();
  assert.deepEqual(rows, expectedRows);
  // The extreme capsule is reachable only through the disconnectome.
  assert.ok(got.some((r) => r.region === 'left_extreme_capsule' && r.region_pct === 55.00000000000001));
});

test('symptom filter, names and display bins follow the Python rules', () => {
  assert.equal(isSymptomTarget(kb, 'brocas_aphasia', 'impairment'), false);
  assert.equal(isSymptomTarget(kb, 'aphasia', 'impairment'), false);
  assert.equal(isSymptomTarget(kb, 'apraxia_of_speech', 'impairment'), true);
  assert.equal(isSymptomTarget(kb, 'apraxia_of_speech', 'therapy'), false);
  assert.equal(canonicalAphasiaType(kb, "Broca's aphasia"), 'brocas_aphasia');
  assert.equal(canonicalAphasiaType(kb, 'TranscorticalMotor'), 'transcortical_motor_aphasia');
  assert.equal(canonicalAphasiaType(kb, 'apraxia'), null);
  assert.equal(displayName(kb, 'left_ifg_pars_opercularis__Fridriksson2018'), 'Left IFG pars opercularis');
  assert.equal(labelFor(kb, 'no_such_entry'), 'no_such_entry');
  assert.deepEqual(evidenceStrength(kb, 0), [0, 'no net evidence']);
  assert.deepEqual(evidenceStrength(kb, -2), [2, 'moderate']);
  assert.deepEqual(evidenceStrength(kb, 12), [4, 'very strong / replicated']);
  const coverage = locationCoverage(kb, [], []);
  assert.ok(coverage.findings >= 0 && coverage.unmappable >= 0 && coverage.undamaged <= coverage.findings);
});

test('design weighting, cohort groups and the measures section follow the v2.7 Python', () => {
  const rules = kb.rules;
  assert.equal(designWeight(rules, { lm_source: null }), 1, 'not a lesion-mapping finding');
  assert.equal(designWeight(rules, { lm_source: 'inferred', lm_volume_correction: 'covariate', lm_correction: 'fdr' }), 1);
  assert.ok(near(designWeight(rules, { lm_source: 'filled', lm_volume_correction: 'none', lm_correction: 'fdr' }), 0.8));
  assert.ok(near(designWeight(rules, { lm_source: 'stated', lm_volume_correction: 'not_reported', lm_correction: 'uncorrected' }), 0.64));
  assert.ok(near(designWeight(rules, { lm_source: 'stated', lm_volume_correction: 'direct', lm_correction: 'not_reported' }), 0.8));
  assert.equal(cohortGroupCount([{ citation: '@A', cohort_group: 'ARC' }, { citation: '@B', cohort_group: 'ARC' }, { citation: '@C', cohort_group: '@C' }, { citation: null }]), 2);
  // Every exported finding carries the group its Python table has.
  for (const f of kb.findings) assert.equal(typeof f.cohort_group, 'string', `${f.source_id}/${f.id} cohort_group`);
  // The primary criterion counts groups: a symptom backed by two papers of one cohort is not primary.
  const fixture = parity.cases.left_perisylvian;
  const damage = regionDamage(unitDamage(fixture.input, kb.mapping), kb.mapping);
  const report = locationReport(kb, locationFindings(kb, damage, { minOverlap: 5, minRegion: 25 }), damage);
  for (const s of report.summaries) {
    assert.ok(s.groups <= s.citations.length, `${s.target}: groups never exceed citation keys`);
    assert.equal(s.primary, s.groups >= 2 && s.anatomies >= 2, `${s.target} primary by groups`);
  }
  // Measures: lesion volume against the Python measures_section fixture.
  const want = parity.measures.lesion_volume;
  const [measure] = measuresReport(kb, { lesion_volume: 42.5 });
  if (want.findings.length) {
  assert.equal(measure.id, 'lesion_volume');
  assert.equal(measure.value, 42.5);
  assert.equal(measure.units, 'ml (cc)');
  assert.equal(measure.distinct, want.distinct);
  assert.deepEqual(measure.directionCounts, want.directionCounts);
  assert.equal(measure.polarity, 'higher values go with worse language or recovery');
  const ids = measure.outcomes.flatMap((g) => g.findings.map((f) => `${f.citation}/${f.finding_id}`)).sort();
  const wantIds = [...new Set(want.findings.map((f) => `${f.citation}/${f.finding_id}`))].sort();
  for (const id of ids) assert.ok(wantIds.includes(id), id);
  } else assert.equal(measure, undefined, 'No measure evidence without approved findings');
  assert.deepEqual(measuresReport(kb, {}), []);
  assert.deepEqual(measuresReport(kb, { no_such_measure: 1 }), []);
  assert.deepEqual(lesionSizeNote(12.34, [{ region: 'a' }, { region: 'a' }, { region: 'b' }]), { volumeMl: 12.34, regions: 2 });
  assert.equal(lesionSizeNote(null, []), null);
});

test('evaluateLesion assembles the three sections from a damage table', () => {
  const fixture = parity.cases.left_perisylvian;
  const damage = regionDamage(unitDamage(fixture.input, kb.mapping), kb.mapping);
  const fractions = Object.fromEntries(Object.entries(parity.disconnectome.arcuate_cut.fractions).map(([k, v]) => [k, v === null ? NaN : v]));
  const result = evaluateLesion(kb, { damage, disconnection: disconnectionFromFractions(fractions, kb.mapping), lesionVolumeMl: 30 });
  assert.equal(result.settings.minOverlapPct, 5);
  assert.equal(result.measures.length, parity.measures.lesion_volume.findings.length ? 1 : 0);
  assert.equal(result.lesionSize.volumeMl, 30);
  assert.equal(result.lesionSize.regions, new Set(result.rows.map((r) => r.region)).size);
  assert.equal(evaluateLesion(kb, { damage }).lesionSize, null);
  // Approved findings need not match this example map (or describe symptom
  // targets). Compare with the Python matches, not the size of the whole KB.
  const expectedTargets = [...new Set(fixture.locationFindings
    .filter((r) => isSymptomTarget(kb, r.predicts, r.predicts_kind))
    .map((r) => r.predicts))].sort();
  assert.deepEqual(result.location.summaries.map((s) => s.target).sort(), expectedTargets);
  for (const s of result.location.summaries) assert.ok(isSymptomTarget(kb, s.target, s.kind), s.target);
  assert.ok(result.location.summaries.every((s, i, all) => i === 0 || Math.abs(all[i - 1].score) >= Math.abs(s.score)));
  assert.equal(result.location.regions.length > 0, expectedTargets.length > 0);
  for (const region of result.location.regions) assert.ok(region.outcomes.length > 0);
  const expectedTractTargets = [...new Set(parity.disconnectome.arcuate_cut.findings
    .filter((r) => {
      const f = kb.findings.find((item) => item.source_id === r.source_id && item.id === r.finding_id);
      return isSymptomTarget(kb, r.predicts, f?.source_kind === 'impairment' ? 'impairment' : f?.target_kind);
    })
    .map((r) => r.predicts))].sort();
  assert.equal(result.whiteMatter.tracts.length > 0, expectedTractTargets.length > 0);
  assert.deepEqual(result.therapy.map((t) => t.therapy_id).sort(),
    interpretTherapies(kb, result.impairments, { maxResults: result.settings.topN })
      .map((t) => t.therapy_id).sort());
  const empty = evaluateLesion(kb, { damage: regionDamage(unitDamage({}, kb.mapping), kb.mapping) });
  assert.deepEqual(empty.location.summaries, []);
  assert.deepEqual(empty.therapy, []);
});

test('evaluateLesion links matching location, tract, measure and therapy evidence', () => {
  // Fixed synthetic evidence exercises populated sections even when the current
  // approved literature is empty or has no match for the atlas parity examples.
  const finding = (source_id, source_kind) => ({
    id: 'f1', source_id, source_kind, target: 'test_symptom', target_kind: 'impairment',
    direction: 'likely', citation: '@Test', confidence: 'high', stages: ['chronic'],
  });
  const sample = {
    mapping: {},
    rules: { directionSign: { likely: 1 }, therapyEvidenceStages: { test_therapy: ['chronic'] } },
    entries: { test_therapy: { id: 'test_therapy', bucket: 'therapies', targets_impairments: ['test_symptom'] } },
    findings: [finding('test_cortex', 'region'), finding('test_tract', 'region'),
      finding('lesion_volume', 'predictor'), finding('test_therapy', 'therapy')],
  };
  const damage = [{ region: 'test_cortex', region_pct: 60, lesion_pct: 20, measured: true }];
  const disconnection = [{ region: 'test_tract', region_pct: 80, lesion_pct: 0, measured: true }];
  const result = evaluateLesion(sample, { damage, disconnection, lesionVolumeMl: 30, stage: 'acute' });
  assert.deepEqual(result.location.summaries.map((s) => s.target), ['test_symptom']);
  assert.equal(result.location.regions[0].region, 'test_cortex');
  assert.ok(result.location.regions[0].outcomes.length > 0);
  assert.equal(result.whiteMatter.tracts[0].region, 'test_tract');
  assert.deepEqual(result.whiteMatter.tracts[0].shared.map((s) => s.target), ['test_symptom']);
  assert.equal(result.measures[0].value, 30);
  assert.equal(result.therapy[0].therapy_id, 'test_therapy');
  assert.deepEqual(result.therapy[0].lesion_names, ['Test symptom']);
  assert.ok(result.therapy[0].stageMismatch);
  assert.equal(evaluateLesion(sample, { damage, stage: 'chronic' }).therapy[0].stageMismatch, null);
  // Findings remain in the KB, but an unrelated map must yield no location or therapy match.
  const unrelated = evaluateLesion(sample, { damage: [{ ...damage[0], region: 'other_cortex' }] });
  assert.deepEqual(unrelated.location.summaries, []);
  assert.deepEqual(unrelated.therapy, []);
});

test('reportSettings applies overrides to the exported defaults', () => {
  const settings = reportSettings(kb, { topN: 3 });
  assert.equal(settings.topN, 3);
  assert.equal(settings.minDisconnectedPct, 50);
});
