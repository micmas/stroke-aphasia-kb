import {test} from 'node:test';
import assert from 'node:assert/strict';
import {monthlyManifest} from './monthly-records.js';
import {prioritiseInstrumentalStudies} from '../web/dysphagia-priority.js';
test('new monthly discoveries precede baseline chunks and instrumental backlog',async()=>{
 const records=[{id:'new',discovered_at:'2027-01-01'}],bucket={get:async()=>({json:async()=>records})};
 const manifest={chunks:['records-000.json'],summary:{search_date:'2026-11-26'}};
 assert.deepEqual((await monthlyManifest(bucket,manifest)).chunks,['records-monthly.json','records-000.json']);
 assert.equal(manifest.chunks.length,1);
 assert.deepEqual(prioritiseInstrumentalStudies([{id:'old',title:'VFSS'},...records]).map(r=>r.id),['new','old']);
});
