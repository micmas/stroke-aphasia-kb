import {chapterProgress} from '../../portal/lib/chapter-progress.js';
export default {async fetch(request,env){
 const path=new URL(request.url).pathname;
 const match=path.match(/^\/api\/coverage\/(dysphagia|practice)$/);
 if(!match)return env.ASSETS.fetch(request);
 if(request.method!=='GET')return new Response('Method not allowed',{status:405});
 const chapter=match[1];
 try{return Response.json(await chapterProgress(env[chapter==='dysphagia'?'DYSPHAGIA_DB':'PRACTICE_DB'],env[chapter==='dysphagia'?'DYSPHAGIA_FILES':'PRACTICE_FILES'],chapter),{headers:{'Cache-Control':'no-store'}});}
 catch{return Response.json({error:'Current coverage is temporarily unavailable.'},{status:503,headers:{'Cache-Control':'no-store'}});}
}};
