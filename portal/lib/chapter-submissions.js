// Durable outbox: a private save survives GitHub downtime; retries share one identity.
import {gh, INBOX, APPLIED, COMMIT_IDENTITY} from './github.js';
export async function deliverSubmission(env, row){
 if(!env.GITHUB_TOKEN||!env.GITHUB_REPO)throw new Error('GitHub submission is not configured');
 const name=`chapter_review_${row.id}.json`, branch=env.GITHUB_BRANCH||'main';
 const record=JSON.parse(row.record);
 for(const dir of [INBOX,APPLIED]){
  const existing=await gh(env,`contents/${dir}/${name}?ref=${encodeURIComponent(branch)}`);
  if(existing.ok)return {file:`${dir}/${name}`,commit:(await existing.json()).sha};
  if(existing.status!==404)throw new Error('Could not check the submission receipt');
 }
 const res=await gh(env,`contents/${INBOX}/${name}`,{method:'PUT',body:JSON.stringify({
  message:`Portal chapter review: ${record.id}`,branch,
  content:btoa(unescape(encodeURIComponent(JSON.stringify(record,null,1)+'\n'))),
  author:COMMIT_IDENTITY,committer:COMMIT_IDENTITY})});
 if(!res.ok)throw new Error('GitHub submission will be retried');
 const result=await res.json();return {file:`${INBOX}/${name}`,commit:result.commit.sha};
}
export async function flushSubmissions(env, id=null){
 const query=id?'SELECT * FROM chapter_review_outbox WHERE id=? AND receipt IS NULL':'SELECT * FROM chapter_review_outbox WHERE receipt IS NULL ORDER BY created_at LIMIT 20';
 const stmt=env.SCREENING.prepare(query), rows=await (id?stmt.bind(id):stmt).all();
 for(const row of rows.results){
  try{const receipt=await deliverSubmission(env,row);
   await env.SCREENING.prepare('UPDATE chapter_review_outbox SET receipt=?,last_error=NULL WHERE id=?').bind(JSON.stringify(receipt),row.id).run();
  }catch{await env.SCREENING.prepare('UPDATE chapter_review_outbox SET last_error=? WHERE id=?').bind('Saved securely; GitHub delivery pending. Automatic retry is enabled.',row.id).run();}
 }
}
