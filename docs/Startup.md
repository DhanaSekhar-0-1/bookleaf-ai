# BookLeaf on this Windows PC

The BookLeaf Startup task runs the monitor at boot under the configured Windows account. The BookLeaf Health shortcut launches BookLeaf.cmd at sign-in. Closing the dashboard leaves the background monitor running. The monitor checks ports every ten seconds and allows a minute between launch attempts. It does not kill an unresponsive process occupying a port.

Run D:\bookleaf_ai\BookLeaf.cmd to open the dashboard. Add --status for a read-only check. Exit code 1 indicates a missing monitor heartbeat, unhealthy service, unreadable database or missing/inactive required workflow. Activation is based on the local n8n database and readiness endpoint. A dash means no retained execution. Inspect n8n executions separately for delivery failures.

## After reboot

Sign in normally. Before manually launching anything, compare the Windows boot time with the BookLeaf Startup task last run, the monitor start in .mail-state\startup\watch.log and the timestamp and PID in .mail-state\startup\dashboard.txt. Confirm READY and a fresh timestamp after another refresh. Confirm all three BookLeaf activation entries in 5678.log after the latest n8n start, and a successful mail poll in 8000.log. A status-only check never creates dashboard evidence. A manually opened dashboard can replace this evidence.

Keep the PC awake and online. The Slack digest is due at 09:00 IST. A restart test does not prove delivery. Workflow IDs are machine-specific in scripts\bookleaf_watch.py. Keep credentials, service logs and delivery state private.

The dashboard and --status check only Lead intake, Gmail intake and replies, and Daily Slack reminders by workflow ID. Other n8n workflows stay independent.

## Author portal

Wake-BookLeaf.cmd starts the dashboard, warms Mistral and opens http://localhost:8000/author once the actual form is available. At sign-in the normal BookLeaf.cmd dashboard also opens it once. The background boot task does not launch a browser. The dashboard and --status check the form independently of API health. Ctrl+click URLs in Windows Terminal or copy them from classic CMD. --status never launches Chrome.
