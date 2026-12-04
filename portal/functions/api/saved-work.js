import {savedWork} from '../../lib/saved-work.js';
export const onRequest=({request,env,data})=>savedWork(request,env.PDFS,data.reviewer);
