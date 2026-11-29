/**
 * Edit the running timer in place: project, task, billable, start time.
 * Fixes the classic "started the timer wrong or late" without making the
 * user discard elapsed time or stop-and-edit.
 */

import { el } from './dom.js';
import { openModal } from './modal.js';
import { toast } from './toast.js';
import { field, fieldError, nativeError, projectSelect, switchField } from './fields.js';
import { store } from '../lib/store.js';
import { isoOf, msAt, timeValueOf } from '../lib/time.js';

export function openTimerEdit() {
  const t = store.timer;
  if (!t) return;

  const started = new Date(t.startedAt);
  const { timeZone } = store.entryContext(t);
  const originalTime = timeValueOf(t.startedAt, timeZone);
  const project = projectSelect(store, t.projectId, { allowEmpty: false });
  const task = el('input.input', {
    type: 'text', value: t.task, placeholder: 'e.g. Design review',
    autocomplete: 'off', maxLength: 120,
  });
  const startInput = el('input.input', {
    type: 'time',
    value: originalTime,
    required: true,
  });
  const startErr = fieldError(startInput);
  // An empty or half-typed time never reaches the handler below: the
  // browser stops the submit first, so it needs its own wording here.
  nativeError(startInput, startErr, 'Enter the time the timer started');
  const billable = switchField('Billable', t.billable);
  const save = el('button.btn.btn-primary.btn-block', { type: 'submit' }, 'Save changes');

  const form = el('form.form', {
    onsubmit: async (e) => {
      e.preventDefault();
      startErr.hide();
      // Unchanged time keeps the exact original start (seconds included);
      // a moved time starts clean on the minute.
      let startedAt = t.startedAt;
      if (startInput.value !== originalTime) {
        startedAt = msAt(isoOf(started, timeZone), startInput.value, 0, timeZone);
      }
      if (startedAt == null) {
        startErr.show('That time does not exist on the timer’s work date.');
        return;
      }
      if (startedAt > Date.now()) {
        startErr.show('The start time cannot be in the future');
        startInput.focus();
        return;
      }
      save.disabled = true;
      try {
        await store.retagTimer({
          projectId: project.value,
          task: task.value,
          billable: billable.input.checked,
          startedAt,
        });
      } catch (err) {
        console.error(err);
        save.disabled = false;
        toast('Could not save, check your connection', { icon: 'wifiOff' });
        return;
      }
      modal.close();
      toast('Timer updated');
    },
  },
    field('Project', project),
    field('Task', task),
    el('div', {},
      field('Started at', startInput, { hint: timeZone || 'Browser time zone' }),
      startErr
    ),
    billable,
    save
  );

  const modal = openModal({ title: 'Edit timer', content: form });
}
