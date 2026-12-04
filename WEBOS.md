# Time Tracking on WebOS

The source is src/time-tracking in HeyPuter/everything at 4942b165249ac1bec4109063cee242824877309e. The original dependency lock, MIT license and third-party notices accompany the checkout. Run npm ci, npm test -- --maxWorkers=2 --testTimeout=30000 and npm run build.

The .timesheet project holds the upstream Hourly backup, timer state, every month of editable entries and referenced business or invoice logo bytes. The PostgreSQL preview validates these records and generates the editable form from the accepted revision. webos/index.mjs uses the Desktop mount contract. webos/editor.js uses the viewer's mountFramedJsonProject so the cache and timer belong to the open file. webos/native.js uses projectAttachments for logos. Team projects shares a saved timesheet with scoped read and edit grants. The manager's **Review work** control records an approval and its pending billing events in one transaction. [Storage and approval workflow](server/POSTGRES.md)

Time reporting and manual local invoice preparation stay in this silo. Shifts and Legal Case Management use different date and approval workflows. Invoicing receives approved work through the manager's billing route. Notifications and sending invoices are separate service candidates.

The native document loads the viewer’s project-frame-storage.js before its modules. The host mountFramedJsonProject gives that document private in-memory Web Storage and disables native IndexedDB.

Account retirement keeps the exact editions for approved time, corrections, issued local invoices, receipts and recorded voids. Cleanup removes private drafts, unreferenced logo bytes and unused billing setup. Active members with an explicit project read grant can reopen the archived timesheet. An approval or billing route alone leaves the private timesheet closed. Billing events retain their existing delivery status through cleanup.

## Physical phone replay

1. Open Management → People & Projects → Time Tracking and create a test client and a project. Open Timesheet, log 90 minutes on the project with a task description and check the period total.
2. Save a practice timesheet. Sign in again, open it directly in Time Tracking, and check the client, project, task and duration. Edit the entry to two hours, save and reopen.
3. Open the same timesheet in a second signed-in window, then save a change from the first. Use **Save as** in the stale window to preserve a separate draft.
4. In Anon create a test client, save and reopen the temporary project, then check that a fresh guest session has its own Files.
