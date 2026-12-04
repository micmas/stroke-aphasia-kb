import {workProgress} from '../../lib/work-progress.js';
export const onRequest=({request,env,data})=>workProgress(request,env.PDFS,data.reviewer);
