import {aphasiaProgress,chapterReviewProgress} from '../../portal/lib/review-progress.js';
import {chapterProgress} from '../../portal/lib/chapter-progress.js';
export default {async fetch(request,env){
 const url=new URL(request.url),path=url.pathname;
 if(url.hostname==='dysphagia-kb.app' && path==='/'){
  url.pathname='/dysphagia-home';
  return env.ASSETS.fetch(new Request(url,request));
 }
 const review=path.match(/^\/api\/review-progress\/(aphasia|dysphagia|practice)$/);
 if(review){
  const headers={'Cache-Control':'no-store','Access-Control-Allow-Origin':'*'};
  if(request.method!=='GET')return new Response('Method not allowed',{status:405,headers});
  try {const chapter=review[1];const value=chapter==='aphasia'?await aphasiaProgress(env.APHASIA_FILES):await chapterReviewProgress(env[chapter==='dysphagia'?'DYSPHAGIA_DB':'PRACTICE_DB'],env[chapter==='dysphagia'?'DYSPHAGIA_FILES':'PRACTICE_FILES'],chapter);return Response.json(value,{headers});}
  catch{return Response.json({error:'Live review progress is temporarily unavailable.'},{status:503,headers});}
 }
 const match=path.match(/^\/api\/coverage\/(dysphagia|practice)$/);
 if(!match)return env.ASSETS.fetch(request);
 if(request.method!=='GET')return new Response('Method not allowed',{status:405});
 const chapter=match[1];
 try{return Response.json(await chapterProgress(env[chapter==='dysphagia'?'DYSPHAGIA_DB':'PRACTICE_DB'],env[chapter==='dysphagia'?'DYSPHAGIA_FILES':'PRACTICE_FILES'],chapter),{headers:{'Cache-Control':'no-store'}});}
 catch{return Response.json({error:'Current coverage is temporarily unavailable.'},{status:503,headers:{'Cache-Control':'no-store'}});}
}};
