const hosted=import.meta.env?.PROD;
const values=new Map(),blobs=new Map();
let owner;
const localRecords={async get(key){return structuredClone(values.get(key)??null);},async set(key,value){values.set(key,structuredClone(value));}};
const localFiles={async write(path,data){blobs.set(path,data instanceof Blob?data:new Blob([data]));},
  async read(path){if(!blobs.has(path))throw Object.assign(Error('File not found'),{code:'not_found'});return blobs.get(path);},
  async delete(path){blobs.delete(path);}};
export const records=()=>hosted?localRecords:globalThis.puter.kv;
export const files=()=>hosted?localFiles:globalThis.puter.fs;
export const workspaceUser=()=>hosted?Promise.resolve(owner):globalThis.puter.auth.getUser();
export function setup(identity,doc,images){
  owner={username:identity.displayName,uuid:identity.owner};
  if(!doc)return;
  const data=doc.backup;
  for(const key of ['settings','clients','projects','invoices'])values.set('hourly:'+key+':v1',structuredClone(data[key]));
  values.set('hourly:timer:v1',structuredClone(doc.timer || null));
  values.set('hourly:months:v1',Object.keys(data.entries));
  for(const [month,entries] of Object.entries(data.entries))blobs.set('hourly-data/entries-'+month+'.json',new Blob([JSON.stringify(entries)]));
  for(const [path,image] of images)blobs.set(path,image);
}
