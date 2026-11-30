// Called only after the chapter's Access identity has been verified.
export async function reviewAids(request,bucket){
 const path=new URL(request.url).pathname;
 if(!['GET','HEAD'].includes(request.method))return new Response('Method not allowed',{status:405});
 if(path==='/api/review-aids'){
  const index=await bucket.get('review-aids/index.json');
  return Response.json(index?await index.json():{papers:[],updated_at:null},{headers:{'Cache-Control':'no-store'}});
 }
 if(!/^\/review-aids\/[a-zA-Z0-9_-]+\/DYS_[a-f0-9]{16}\/(?:[a-z-]+\.(?:html|json)|assets\/[a-f0-9]{64}\.(?:pdf|png|jpg|jpeg|webp))$/.test(path))return new Response('Not found',{status:404});
 const compressed=/\.(html|json)$/.test(path),key=path.slice(1)+(compressed?'.gz':'');
 const object=await bucket.get(key);if(!object)return new Response('Not found',{status:404});
 const type=path.endsWith('.html')?'text/html; charset=utf-8':path.endsWith('.json')?'application/json':path.endsWith('.pdf')?'application/pdf':path.endsWith('.png')?'image/png':path.endsWith('.webp')?'image/webp':'image/jpeg';
 const body=compressed?object.body.pipeThrough(new DecompressionStream('gzip')):object.body;
 return new Response(request.method==='HEAD'?null:body,{headers:{'Content-Type':type,'Cache-Control':'private, no-store','X-Robots-Tag':'noindex, nofollow','X-Content-Type-Options':'nosniff',...(path.endsWith('.html')?{'Content-Security-Policy':"default-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:; frame-src 'self'; base-uri 'none'; form-action 'none'; sandbox allow-same-origin allow-popups allow-popups-to-escape-sandbox"}:{})}});
}
