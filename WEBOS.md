# Time Tracking on WebOS

The source is src/time-tracking in HeyPuter/everything at 4942b165249ac1bec4109063cee242824877309e. The original dependency lock, MIT license and third-party notices accompany the checkout. Run npm ci, npm test -- --maxWorkers=2 --testTimeout=30000 and npm run build.

The .timesheet project holds the upstream Hourly backup, timer state, every month of editable entries and referenced business or invoice logo bytes. The importer checks month keys, entry dates, durations, unique identifiers and client/project relationships. webos/index.mjs uses the Desktop mount contract. webos/editor.js uses the viewer's mountFramedJsonProject so the upstream cache and timer can only belong to the open file. webos/native.js uses projectAttachments for logos. Project time reporting and invoice preparation stay in this silo. Shared timesheets, notifications and invoice sending are separate candidates. Shifts, Legal Case Management and Invoicing overlap parts of this workflow.

The native document loads the viewer’s project-frame-storage.js before its modules. The host mountFramedJsonProject gives that document private in-memory Web Storage and disables native IndexedDB.

## Physical phone replay

1. Open Office → Time Tracking and create a test client and a project. Open Timesheet, log 90 minutes on the project with a task description and check the period total.
2. Save as Review.timesheet in My files. Sign in afresh and reopen the file. Check the client, project, task and duration. Edit the entry to two hours, save and reopen.
3. Try Save as at an occupied filename while an edit is pending, confirm both copies survive and save at the correct path.
4. In Anon create a test client, save and reopen the temporary project, then check that a fresh guest session has its own Files.
