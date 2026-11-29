import { isCivilDate } from './time.js';

function indexRows(rows) {
  if (!Array.isArray(rows)) throw new Error('Invalid timesheet collection.');
  const result = new Map();
  for (const row of rows) {
    if (typeof row?.id !== 'string' || !row.id || result.has(row.id)) {
      throw new Error('Missing or duplicate timesheet record identifier.');
    }
    result.set(row.id, row);
  }
  return result;
}

export function validateTimesheetRecords({ backup, timer }) {
  if (backup?.app !== 'hourly' || backup.version !== 1 || !backup.settings || !backup.entries
    || typeof backup.entries !== 'object' || Array.isArray(backup.entries)) {
    throw new Error('Invalid timesheet backup.');
  }
  const clients = indexRows(backup.clients);
  const projects = indexRows(backup.projects);
  if (backup.projects.some((project) => !clients.has(project.clientId))) throw new Error('Invalid time project.');
  if (timer && (!projects.has(timer.projectId) || !Number.isFinite(timer.startedAt)
    || timer.startedAt <= 0 || typeof timer.task !== 'string' || typeof timer.notes !== 'string'
    || typeof timer.billable !== 'boolean')) throw new Error('Invalid running timer.');

  const all = [];
  for (const [month, list] of Object.entries(backup.entries)) {
    if (!/^\d{4}-(0[1-9]|1[0-2])$/.test(month) || !Array.isArray(list)) throw new Error('Invalid timesheet month.');
    for (const entry of list) {
      if (!isCivilDate(entry?.date) || !entry.date.startsWith(month + '-') || !projects.has(entry.projectId)
        || !Number.isSafeInteger(entry.seconds) || entry.seconds < 0
        || (entry.startedAt != null && !Number.isFinite(entry.startedAt))
        || (entry.endedAt != null && !Number.isFinite(entry.endedAt))) {
        throw new Error('Invalid timesheet entry date, project or duration.');
      }
      all.push(entry);
    }
  }

  const entries = indexRows(all);
  const invoiceNumbers = new Set();
  const billed = new Set();
  for (const invoice of indexRows(backup.invoices).values()) {
    if (!clients.has(invoice.clientId) || !isCivilDate(invoice.issueDate)
      || (invoice.dueDate != null && !isCivilDate(invoice.dueDate))
      || !Number.isSafeInteger(invoice.number) || invoice.number < 1 || invoiceNumbers.has(invoice.number)
      || !Number.isFinite(invoice.total) || invoice.total < 0 || !Array.isArray(invoice.entries)) {
      throw new Error('Invalid invoice in timesheet project.');
    }
    invoiceNumbers.add(invoice.number);
    for (const ref of invoice.entries) {
      const entry = entries.get(ref?.id);
      if (!entry?.invoicedAt || entry.date !== ref.date || billed.has(entry.id)) {
        throw new Error('An invoice refers to an unavailable or unlocked time entry.');
      }
      billed.add(entry.id);
    }
    for (const payment of indexRows(invoice.payments ?? []).values()) {
      if (!isCivilDate(payment.date) || !Number.isFinite(payment.amount) || payment.amount <= 0) {
        throw new Error('Invalid local invoice payment.');
      }
    }
  }
}
