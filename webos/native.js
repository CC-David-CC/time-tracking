import '../src/styles/index.css';
import {store,isLogoPath} from '../src/lib/store.js';
import {validateTimesheetRecords} from '../src/lib/project.js';
import {setup,files} from '../src/lib/workspace.js';
import {mountShell} from '../src/ui/shell.js';
import {applyTheme} from '../src/ui/theme.js';
function logoPaths(b){return [...new Set([b.settings.businessLogo,...b.invoices.map(i=>i.business?.logo)].filter(Boolean))];}
function validate(doc){
  validateTimesheetRecords(doc);
  const b=doc.backup;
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
      await store.settleTimerStop();
      const backup=structuredClone(await store.exportAll()),attachments=[];
      for(const path of logoPaths(backup)){const blob=await files().read(path);attachments.push({path,size:blob.size,type:blob.type});}
      return {backup,timer:structuredClone(store.timer),attachments,files:await codec.pack(attachments,p=>files().read(p))};
    }
  };
};
