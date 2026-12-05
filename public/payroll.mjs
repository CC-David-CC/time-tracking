const title = 'CC payroll';
const accounts = [
  ['wages','Wages expense',['expense']],
  ['payable','Wages payable',['otherCurrentLiability']],
  ['wallet','CC wallet asset',['otherCurrentAsset','bank']],
  ['advance','Reimbursement expense',['expense']],
  ['fees','Transfer fee expense',['expense']],
];

function node(tag, text) {
  const element = document.createElement(tag);
  if (text != null) element.textContent = text;
  return element;
}

function field(label, control) {
  const wrapper = node('label', label);
  wrapper.className = 'staff-field';
  wrapper.append(control);
  return wrapper;
}

function input(type, limit) {
  const control = node(type === 'textarea' ? 'textarea' : 'input');
  if (type !== 'textarea') control.type = type;
  if (limit) control.maxLength = limit;
  control.required = true;
  return control;
}

function select(rows, label) {
  const control = node('select');
  control.required = true;
  control.add(new Option('Choose an option',''));
  rows.forEach((row, index) => control.add(new Option(label(row),String(index))));
  if (rows.length === 1) control.selectedIndex = 1;
  return control;
}

function card(heading, ...body) {
  const element = node('article');
  element.append(node('h4',heading),...body);
  return element;
}

function hours(seconds) {
  const minutes = Math.floor(seconds / 60);
  const remainder = seconds % 60;
  return Math.floor(minutes / 60) + 'h ' + minutes % 60 + 'm' + (remainder ? ' ' + remainder + 's' : '');
}

function money(value) {
  return new Intl.NumberFormat().format(BigInt(value)) + ' CC';
}

export function installPayroll(studio,context,signal) {
  const launch = node('button',title);
  launch.type = 'button';
  launch.addEventListener('click',open,{signal});
  studio.element.querySelector('.binary-studio-tools').append(launch);

  function open() {
    if (!context.valid() || signal.aborted || studio.element.querySelector('dialog[open]')) return;
    const dialog = node('dialog'), header = node('header'), top = node('div');
    const status = node('p'), body = node('section'), close = node('button','Close');
    dialog.className = 'binary-studio-staff';
    dialog.setAttribute('aria-label',title);
    status.setAttribute('role','status');
    close.type = 'button';
    const end = () => dialog.close();
    close.onclick = end;
    top.append(node('h2',title),close);
    header.append(top,status);
    dialog.append(header,body);
    studio.element.append(dialog);
    dialog.showModal();
    signal.addEventListener('abort',end,{once:true});
    dialog.addEventListener('close',() => {
      signal.removeEventListener('abort',end);
      dialog.remove();
      if (!signal.aborted) launch.focus();
    },{once:true});

    const targets = new Map();
    function current() {
      if (!dialog.open || signal.aborted || !context.valid()) throw new DOMException('Payroll closed.','AbortError');
    }
    async function call(command, values = {}) {
      current();
      const result = await context.files.request('payroll-' + command,{resource:'time-tracking',...values});
      current();
      return result;
    }
    function signed(command, values) {
      const key = JSON.stringify([command,values]);
      if (!targets.has(key)) targets.set(key,crypto.randomUUID());
      return call(command,{...values,target:targets.get(key)});
    }
    async function run(task) {
      if (body.inert || !dialog.open) return;
      body.inert = true;
      status.textContent = '';
      try { status.textContent = (await task()) ?? ''; }
      catch (error) {
        if (dialog.open && error.name !== 'AbortError') status.textContent = error.message;
      } finally { body.inert = false; }
    }
    function button(label, fn) {
      const control = node('button',label);
      control.type = 'button';
      control.onclick = () => run(fn);
      return control;
    }
    function form(name, controls, fn) {
      const element = node('form'), submit = node('button',name);
      submit.type = 'submit';
      element.append(...controls,submit);
      element.onsubmit = event => { event.preventDefault(); void run(fn); };
      return element;
    }
    function back() {
      return button('All pay runs',directory);
    }
    async function projects(resource) {
      const result = [];
      let after = null;
      do {
        const page = await context.files.request('project-list',{resource,after});
        current();
        result.push(...page.projects);
        after = page.next;
      } while (after);
      return result;
    }

    async function directory() {
      const data = await call('list');
      body.replaceChildren();
      const unconfigured = data.businesses.filter(row => row.owner && !row.configured);
      if (unconfigured.length) {
        const company = select(unconfigured,row => row.name);
        body.append(form('Connect payroll book',[field('Business to connect',company)],() => chooseBooks(unconfigured[company.value])));
      }
      const configured = data.businesses.filter(row => row.supervisor && row.configured);
      if (configured.length) {
        const company = select(configured,row => row.name);
        body.append(form('New pay run',[field('Payroll business',company)],() => period(configured[company.value])));
      }
      if (!data.runs.length) body.append(node('p','No approved pay runs are available.'));
      for (const item of data.runs) body.append(card(item.title,
        node('p',item.business + ' · ' + item.start + ' – ' + item.end),
        button('Open pay run',() => details(item.id))));
    }

    async function chooseBooks(team) {
      const [timesheets, ledgers] = await Promise.all([projects('time-tracking'),projects('accounting')]);
      body.replaceChildren(back(),node('h3',team.name));
      if (!timesheets.length || !ledgers.length) {
        body.append(node('p','Save a Time Tracking project and an Accounting project with an XCC book.'));
        return;
      }
      const source = select(timesheets,row => row.title), destination = select(ledgers,row => row.title);
      body.append(form('Choose payroll projects',[field('Saved Time Tracking project',source),field('Saved Accounting project',destination)],
        () => chooseLedger(team,timesheets[source.value],ledgers[destination.value])));
    }

    async function chooseLedger(team,timesheet,accounting) {
      const books = await call('book-options',{business:team.id,bookProject:accounting.id,bookRevision:accounting.acceptedRevision});
      body.replaceChildren(back(),button('Back to payroll projects',() => chooseBooks(team)),node('h3',team.name));
      if (!books.length) {
        body.append(node('p','Choose a saved Accounting project with an XCC location.'));
        return;
      }
      const choice = select(books,book => book.name), detailsBox = node('div');
      function options() {
        detailsBox.replaceChildren();
        const book = books[choice.value];
        if (!book) return;
        const fields = accounts.map(([key,label,types]) => {
          const items = book.accounts.filter(account => types.includes(account.type));
          return {key,label,items,control:select(items,item => item.name)};
        });
        detailsBox.append(form('Save payroll connection',fields.map(item => field(item.label,item.control)),async () => {
          if (fields.some(item => !item.items[item.control.value])) throw Error('Choose each account from the XCC book.');
          await call('connect',{business:team.id,timeProject:timesheet.id,timeRevision:timesheet.acceptedRevision,
            bookProject:accounting.id,bookRevision:accounting.acceptedRevision,book:book.id,
            accounts:Object.fromEntries(fields.map(item => [item.key,item.items[item.control.value].id]))});
          await directory();
          return 'Payroll book connected.';
        }));
      }
      choice.onchange = options;
      body.append(field('XCC Accounting book',choice),detailsBox);
      options();
    }

    function period(team) {
      const name = input('text',120), start = input('date'), endDate = input('date'), terms = input('textarea',2000);
      body.replaceChildren(back(),node('h3',team.name),
        form('Find approved Shifts attendance',[field('Pay run title',name),field('Period start',start),field('Period end',endDate),
          field('Agreed wage terms',terms)],() =>
          attendance({business:team.id,title:name.value,start:start.value,end:endDate.value,terms:terms.value})));
    }

    async function attendance(data) {
      const {business,start,end} = data;
      const rows = await call('options',{business,start,end});
      body.replaceChildren(back(),node('h3',data.title));
      if (!rows.length) {
        body.append(node('p','No unclaimed approved Shifts attendance in this period.'));
        return;
      }
      const workers = new Map();
      for (const row of rows) {
        const person = workers.get(row.worker) ?? {id:row.worker,name:row.worker_name,rows:[]};
        person.rows.push(row);
        workers.set(row.worker,person);
      }
      const controls = [];
      for (const person of workers.values()) {
        person.rate = input('number');
        person.rate.required = false;
        person.rate.min = 1;
        person.rate.max = 1000000000;
        const shifts = person.rows.map(row => {
          row.control = input('checkbox');
          row.control.required = false;
          row.control.checked = true;
          return field(row.work_day + ' · ' + row.site_name + ' · ' + hours(row.seconds),row.control);
        });
        controls.push(card(person.name,...shifts,field('Hourly rate in CC for ' + person.name,person.rate)));
      }
      body.append(form('Review wages',controls,async () => {
        const reports = [], rates = {};
        for (const person of workers.values()) {
          const chosen = person.rows.filter(row => row.control.checked);
          if (!chosen.length) continue;
          reports.push(...chosen.map(row => row.report));
          rates[person.id] = person.rate.value;
        }
        const selection = {business,start,end,reports,rates};
        const result = await call('preview',selection);
        body.replaceChildren(back(),node('h3',data.title),node('p',data.terms),
          ...result.wages.map(wage => card(wage.name,node('p',hours(wage.seconds) + ' · ' + money(wage.rate) + '/hour'),
            node('p','Approved wage amount ' + money(wage.principal)))),
          button('Approve wages',async () => {
            const approved = await signed('approve',{...data,...selection,digest:result.digest});
            await details(approved.id);
            return 'Wages approved. Accounting will receive the accrual journals.';
          }));
      }));
    }

    async function reviewPayment(data,wage) {
      const quote = await call('quote',{wage:wage.id});
      body.replaceChildren(button('Back to pay run',() => details(data.id)),node('h3','Review wage payment'),
        node('p','Recipient · ' + (quote.recipientName ?? wage.name)),node('p','Wages ' + money(quote.amount)),
        node('p','Ledger fee ' + money(quote.fee)),node('p','Employer total debit ' + money(quote.totalDebit)));
      if (quote.reason) body.append(node('p',quote.reason));
      else body.append(button('Confirm wage payment',async () => {
        await signed('pay',{wage:wage.id,fee:quote.fee,mandate:quote.mandate});
        await details(data.id);
        return 'Worker credited in Ledger. Accounting will receive the payment and fee lines.';
      }));
    }

    function expenseCard(data, wage, expense) {
      const content = card('Expense reimbursement',node('p',money(expense.principal) + ' principal · ' + money(expense.fee) + ' Ledger fee'),
        node('p',expense.currency + ' ' + (BigInt(expense.faceMinor) / 100n).toString() + '.' +
          (BigInt(expense.faceMinor) % 100n).toString().padStart(2,'0') + ' approved advance'),
        node('p','Ledger ' + expense.reference));
      if (expense.linked) content.append(node('p',expense.posted ? 'Reconciled in Accounting' : 'Accounting journal pending'));
      else if (data.clerk) content.append(button('Record reimbursement and fee',async () => {
        await signed('link-expense',{wage:wage.id,reference:expense.reference});
        await details(data.id);
        return 'Reimbursement linked to the pay run.';
      }));
      return content;
    }

    async function details(id) {
      const data = await call('open',{run:id});
      body.replaceChildren(back(),button('Refresh pay run',() => details(id)),node('h3',data.title),
        node('p',data.start + ' – ' + data.end + ' · Approved by ' + data.supervisor),node('p',data.terms));
      for (const wage of data.wages) {
        const content = card(wage.name,node('p',hours(wage.seconds) + ' · ' + money(wage.rate) + '/hour'),
          node('p','Wages ' + money(wage.principal)));
        const attendance = node('details');
        attendance.append(node('summary','Approved Shifts attendance'));
        for (const row of wage.attendance) attendance.append(node('p',row.site_name + ' · ' + row.work_day + ' · ' + hours(row.seconds) +
          ' · ' + row.break_minutes + ' min unpaid break · ' + row.token));
        content.append(attendance);
        if (wage.paidAt) content.append(node('p','Paid · Ledger ' + wage.reference),
          node('p','Employer transfer fee ' + money(wage.fee)),
          node('p',wage.paymentPosted ? 'Payment posted in Accounting' : 'Payment journal pending'));
        else if (data.canPay && wage.accrualPosted) content.append(button('Review wage payment',() => reviewPayment(data,wage)));
        else content.append(node('p',wage.accrualPosted ? 'Wages payable' : 'Approved wages awaiting Accounting journal'));
        for (const balance of wage.expenses) content.append(expenseCard(data,wage,balance));
        body.append(content);
      }
    }

    run(directory);
  }
}
