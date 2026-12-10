// Separate append-only discovery overlay: never writes reviewer decisions.
export async function monthlyRecords(bucket){return await (await bucket.get('monthly/records.json'))?.json() || [];}
export async function monthlyManifest(bucket, manifest){
 const rows=await monthlyRecords(bucket);
 return {...manifest,chunks:rows.length?['records-monthly.json',...manifest.chunks]:manifest.chunks};
}
