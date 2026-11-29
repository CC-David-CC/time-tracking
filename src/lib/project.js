import { isCivilDate } from './time.js';

export function workLocation({ id, name, zone }) {
  if (typeof id !== 'string' || !id || typeof name !== 'string' || !name.trim() || name.trim().length > 80) {
    throw new Error('Enter a work location name of up to 80 characters.');
  }
  if (typeof zone !== 'string' || !/^(?:UTC|[a-z_]+(?:\/[a-z0-9_+.-]+)+)$/i.test(zone)) {
    throw new Error('Enter an IANA time zone such as America/Los_Angeles or Asia/Tokyo.');
  }
  try { new Intl.DateTimeFormat(undefined, { timeZone: zone }); }
  catch { throw new Error('That time zone is not recognized.'); }
  return { id, name: name.trim(), zone };
}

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
  const locations = indexRows(backup.settings.locations ?? []);
  const locationNames = new Set();
  for (const value of locations.values()) {
    const { name } = workLocation(value);
    if (locationNames.has(name.toLowerCase())) throw new Error('Duplicate work location name.');
    locationNames.add(name.toLowerCase());
  }
  const validLocation = (item) => item.locationId == null
    ? item.timeZone == null
    : locations.has(item.locationId) && (item.timeZone == null || locations.get(item.locationId).zone === item.timeZone);
  if (backup.projects.some((project) => !clients.has(project.clientId))) throw new Error('Invalid time project.');
  if (backup.projects.some((project) => !validLocation(project))) throw new Error('Invalid project work location.');
  if (timer && (!projects.has(timer.projectId) || !Number.isFinite(timer.startedAt)
    || timer.startedAt <= 0 || typeof timer.task !== 'string' || typeof timer.notes !== 'string'
    || typeof timer.billable !== 'boolean' || !validLocation(timer))) throw new Error('Invalid running timer.');

  const all = [];
  for (const [month, list] of Object.entries(backup.entries)) {
    if (!/^\d{4}-(0[1-9]|1[0-2])$/.test(month) || !Array.isArray(list)) throw new Error('Invalid timesheet month.');
    for (const entry of list) {
      if (!isCivilDate(entry?.date) || !entry.date.startsWith(month + '-') || !projects.has(entry.projectId)
        || !Number.isSafeInteger(entry.seconds) || entry.seconds < 0 || !validLocation(entry)
        || (entry.timerOffsetSeconds != null && (!Number.isSafeInteger(entry.timerOffsetSeconds) || entry.timerOffsetSeconds < 0))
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
