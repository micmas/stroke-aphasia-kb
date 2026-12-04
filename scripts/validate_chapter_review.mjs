import {validateReview} from '../portal/lib/draft-reviews.js';
let input=''; for await (const chunk of process.stdin) input+=chunk;
const {review,finding,binding,approver}=JSON.parse(input);
process.stdout.write(JSON.stringify({error:validateReview(review,finding,binding,approver)}));
