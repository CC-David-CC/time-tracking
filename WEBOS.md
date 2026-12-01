# Time Tracking on WebOS

The source is src/time-tracking in HeyPuter/everything at 4942b165249ac1bec4109063cee242824877309e. The original dependency lock, MIT license and third-party notices accompany the checkout. Run npm ci, npm test -- --maxWorkers=2 --testTimeout=30000 and npm run build.

The .timesheet project holds the upstream Hourly backup, timer state, every month of editable entries and referenced business or invoice logo bytes. The PostgreSQL preview validates these records and generates the editable form from the accepted revision. webos/index.mjs uses the Desktop mount contract. webos/editor.js uses the viewer's mountFramedJsonProject so the cache and timer belong to the open file. webos/native.js uses projectAttachments for logos. Team projects shares a saved timesheet with scoped read and edit grants. The manager's **Review work** control records an approval and its pending billing events in one transaction. [Storage and approval workflow](server/POSTGRES.md)

Time reporting and manual local invoice preparation stay in this silo. Shifts and Legal Case Management use different date and approval workflows. Invoicing remains the planned destination for the pending business events. Notifications and sending invoices are separate service candidates.

The native document loads the viewer’s project-frame-storage.js before its modules. The host mountFramedJsonProject gives that document private in-memory Web Storage and disables native IndexedDB.

## Physical phone replay

1. Open Office → Time Tracking and create a test client and a project. Open Timesheet, log 90 minutes on the project with a task description and check the period total.
2. Save as Review.timesheet in My files. Sign in afresh and reopen the file. Check the client, project, task and duration. Edit the entry to two hours, save and reopen.
3. Try Save as at an occupied filename while an edit is pending, confirm both copies survive and save at the correct path.
4. In Anon create a test client, save and reopen the temporary project, then check that a fresh guest session has its own Files.
