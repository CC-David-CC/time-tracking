import '../src/styles/index.css';
import {store,isLogoPath} from '../src/lib/store.js';
import {setup,files} from '../src/lib/workspace.js';
import {mountShell} from '../src/ui/shell.js';
import {applyTheme} from '../src/ui/theme.js';
function logoPaths(b){return [...new Set([b.settings.businessLogo,...b.invoices.map(i=>i.business?.logo)].filter(Boolean))];}
function ids(rows){if(!Array.isArray(rows)||rows.some(r=>!r || typeof r.id!=='string'||!r.id))throw Error('Invalid timesheet records.');
  const set=new Set(rows.map(r=>r.id));if(set.size!==rows.length)throw Error('Duplicate timesheet record.');return set;}
function validate(doc){
  const b=doc.backup;
  if(b?.app!=='hourly'||b.version!==1||!b.settings||!b.entries||Array.isArray(b.entries))throw Error('Invalid timesheet backup.');
  const clients=ids(b.clients),projects=ids(b.projects);ids(b.invoices);
  if(b.projects.some(p=>!clients.has(p.clientId)) || doc.timer && !projects.has(doc.timer.projectId))throw Error('Invalid time project.');
  const all=[];
  for(const [month,list] of Object.entries(b.entries)){
    if(!/^\d{4}-(0[1-9]|1[0-2])$/.test(month) || !Array.isArray(list) || list.some(e=>!e?.date?.startsWith(month+'-')||!projects.has(e.projectId)||!Number.isFinite(e.seconds)||e.seconds<0))throw Error('Invalid timesheet entry.');
    all.push(...list);
  }
  ids(all);
  const paths=logoPaths(b);
  if(paths.some(p=>!isLogoPath(p))||!Array.isArray(doc.attachments)||doc.attachments.length!==paths.length||paths.some(p=>!doc.attachments.some(r=>r.path===p)))throw Error('Invalid timesheet logo.');
}
window.prepareWebOSProject=async(doc,identity,codec)=>{
  if(doc)validate(doc);
  setup(identity,doc,doc?codec.unpack(doc.attachments,doc.files):new Map());
  await store.init();
  return {
    activate(change){applyTheme(store.settings.theme||'system');history.replaceState(null,'',location.pathname+'#/projects');
      mountShell(document.querySelector('#app'));store.addEventListener('change',change);store.addEventListener('timer',change);},
    async snapshot(){
      const backup=structuredClone(await store.exportAll()),attachments=[];
      for(const path of logoPaths(backup)){const blob=await files().read(path);attachments.push({path,size:blob.size,type:blob.type});}
      return {backup,timer:structuredClone(store.timer),attachments,files:await codec.pack(attachments,p=>files().read(p))};
    }
  };
};
