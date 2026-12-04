# Time Tracking for WebOS

Track time by client and project, review timesheets, and export time reports. Open **Management → People & Projects → Time Tracking** to create a client and project and log time against them.

Create work locations from **Projects**, then assign a location to each project. Timers use the assigned location’s calendar and record separate entries on either side of midnight. Reports filter by location and retain each client's billing currency. Regional CSV exports include the recorded location and time zone.

Signed in, use **Save** and **Open** in Time Tracking. **Download** generates an editable `.timesheet` backup and **Open from My files** opens a named timesheet. **Team projects** supports scoped working copies. A business manager can review and approve the exact accepted revision and connect its work to an Invoicing customer. Anon projects are temporary within the guest session.

With Node 24.22.3, run `npm ci`, `npm test -- --maxWorkers=2`, and `npm run build`. The JavaScript editor is packaged in `dist/` for the WebOS Desktop document host. [Integration and review notes](WEBOS.md)

[Original HeyPuter source revision](https://github.com/HeyPuter/everything/tree/4942b165249ac1bec4109063cee242824877309e/src/time-tracking) · [MIT license](LICENSE) · [Third-party notices](public/legal)
