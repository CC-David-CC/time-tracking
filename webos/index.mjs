import {createAppProjectStore,mountBinaryStudio} from './binary-studio.mjs';
import manifest from './app.json' with {type:'json'};

const projectStore=createAppProjectStore({resource:manifest.id,name:manifest.name,maxBytes:128*1024*1024});

function element(tag, text) {
  const node=document.createElement(tag);
  if (text !== undefined) node.textContent=text;
  return node;
}

function button(text, action) {
  const control=element('button',text);
  control.type='button';
  control.onclick=action;
  return control;
}

function money(value, currency) {
  const amount=BigInt(value);
  const abs=amount<0n ? -amount : amount;
  return currency+' '+(amount<0n ? '−' : '')+abs/100n+'.'+String(abs%100n).padStart(2,'0');
}

function entryTable(entries) {
  const table=element('table');
  const header=element('tr');
  for (const title of ['Work day','Worked seconds','Billable seconds','Approved amount','Change']) {
    const cell=element('th',title);
    cell.scope='col';
    header.append(cell);
  }
  table.append(element('thead'),element('tbody'));
  table.tHead.append(header);
  for (const entry of entries) {
    const row=element('tr');
    for (const value of [entry.workDay,entry.workedSeconds,entry.billableSeconds,
      money(entry.amountCents,entry.currency),money(entry.deltaCents,entry.currency)]) {
      row.append(element('td',value));
    }
    table.tBodies[0].append(row);
  }
  return table;
}

function installWorkReview(view, context, signal) {
  const launch=button('Review work',open);
  view.element.querySelector('.binary-studio-tools').append(launch);
  async function request(operation,fields={}) {
    if (signal.aborted || !context.valid()) throw new DOMException('The Files session ended','AbortError');
    const result=await context.files.request(operation,{resource:manifest.id,...fields});
    if (signal.aborted) throw new DOMException('The Files session ended','AbortError');
    return result;
  }
  function open() {
    if (view.element.querySelector('.time-work-review')) return;
    const dialog=element('dialog');
    dialog.className='time-work-review';
    dialog.setAttribute('aria-label','Review work');
    dialog.style.cssText='max-width:90vw;max-height:85dvh;overflow:auto';
    const heading=element('h2','Review work');
    const business=element('select');
    const label=element('label','Business ');
    label.append(business);
    const summary=element('p');
    summary.setAttribute('role','status');
    const details=element('div');
    let quoted=null;
    let busy=false;

    const close=button('Close',()=>dialog.close());
    const preview=button('Preview accepted work',()=>run(async()=>{
      const binding=view.inspect();
      if (binding.dirty || !(binding.path || binding.project) || !binding.acceptedRevision) {
        throw Error('Save or reopen the accepted timesheet to review it.');
      }
      const selector=binding.project ? {project:binding.project} : {path:binding.path};
      const fields={business:business.value,...selector,revision:binding.acceptedRevision};
      const result=await request('review-work',fields);
      render(result);
      quoted=result.entries.length && !result.approvedAt ? fields : null;
    }));
    const approve=button('Approve accepted work',()=>run(async()=>{
      const binding=view.inspect();
      const fields=quoted;
      if (!fields || binding.dirty || (binding.path??null)!==(fields.path??null) ||
          (binding.project??null)!==(fields.project??null) || binding.acceptedRevision!==fields.revision) {
        throw Error('Preview the current accepted revision before approving.');
      }
      const result=await request('approve-work',fields);
      quoted=null;
      render(result);
    }));
    const controls=element('p');
    controls.append(preview,approve,close);
    dialog.append(heading,label,summary,details,controls);

    function render(result) {
      details.replaceChildren(entryTable(result.entries));
      summary.textContent=result.approvedAt
        ? 'Approved revision '+result.revision
        : result.entries.length ? 'Accepted revision '+result.revision : 'No changes to approved work.';
    }
    function controlsUpdated() {
      business.disabled=busy || !business.options.length;
      preview.disabled=business.disabled;
      approve.disabled=busy || !quoted;
    }
    async function run(action) {
      if (busy || !dialog.open) return;
      busy=true;
      controlsUpdated();
      try { await action(); }
      catch (error) {
        if (dialog.open && error.name!=='AbortError') {
          quoted=null;
          details.replaceChildren();
          summary.textContent=error.status===409 ? 'The timesheet revision or its approval origin changed.' : error.message;
        }
      } finally { busy=false; controlsUpdated(); }
    }
    business.onchange=()=>{
      quoted=null;
      details.replaceChildren();
      summary.textContent='';
      controlsUpdated();
    };
    const end=()=>dialog.close();
    dialog.onclose=()=>{
      signal.removeEventListener('abort',end);
      dialog.remove();
      if (!signal.aborted) launch.focus();
    };
    signal.addEventListener('abort',end,{once:true});
    view.element.append(dialog);
    dialog.showModal();
    void run(async()=>{
      const {businesses}=await request('team-list');
      business.append(...businesses.filter(b=>b.role==='manager').map(b=>new Option(b.name,b.id)));
      if (!business.options.length) summary.textContent='A manager of the business can approve its accepted work.';
    });
  }
}

export function mount(host) {
  const view=mountBinaryStudio(host, {
    name:manifest.name,extension:manifest.extension,openExtensions:[manifest.extension],
    browserSession:true,scopedStorage:true,projectStore,
  });
  if (host.session().public.kind!=='registered') return view;
  const controller=new AbortController();
  const dispose=view.dispose;
  view.dispose=()=>{controller.abort(); dispose();};
  view.ready.then(async()=>{
    const context=await host.storage.workspaceFileContext();
    if (!context.valid() || controller.signal.aborted) return;
    const {installPayroll}=await import('./native/payroll.mjs');
    installPayroll(view,context,controller.signal);
    const {installTeamProjects}=await import('./team-projects.mjs');
    await installTeamProjects(view,context,controller.signal,manifest);
    if (!controller.signal.aborted) installWorkReview(view,context,controller.signal);
  }).catch(error=>{
    if (!controller.signal.aborted && ![403,404].includes(error.status)) console.warn('Time Tracking team controls unavailable.',error.message);
  });
  return view;
}
