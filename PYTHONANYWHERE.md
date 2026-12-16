# Task VI on PythonAnywhere

1. Upload the release files to ~/TaskVI on PythonAnywhere, preserving the static and templates folders. Open a Bash console and run the following commands. Choose the same Python version in the Web tab and virtual environment.

```bash
cd ~/TaskVI
mkvirtualenv --python=/usr/bin/python3.13 taskvi
pip install -r requirements-pa.txt
```

2. The default public address is USERNAME.pythonanywhere.com. For an EU account or custom domain, edit the host default in taskvi_wsgi.py to match your public hostname without a scheme or path.
3. For a fresh pair, run `python taskvi_wsgi.py` in the activated environment and keep the printed setup link private. To migrate an existing pair, first change any test passwords, then upload a consistent SQLite backup of instance/task.db into ~/TaskVI/instance/task.db before running the command. Leave the local secret, keys and certificates on your Mac. The hosted app generates a new secret. Preserve the hosted instance folder across deployments.
4. In Web → Add a new web app, choose Manual configuration, the matching Python version and the taskvi virtualenv. Set the source and working directories to /home/USERNAME/TaskVI. Replace the Web tab's WSGI configuration file contents with the following lines.

```python
import sys
from pathlib import Path
sys.path.insert(0, str(Path.home() / "TaskVI"))
from taskvi_wsgi import application
```

5. PythonAnywhere serves HTTPS for its own subdomains. For a custom domain, configure a managed certificate under Security first. Enable Force HTTPS and reload the web app. Flask serves the static files and root service worker. Keep the project and instance directories private.
6. Open the URL printed in step 3. Install the PWA from your hosted HTTPS address on each phone. For later sign-ins use the site root.

PythonAnywhere manages the server process. Reload from the Web tab after code changes. The console command only prints the URL. Initial city search uses nominatim.openstreetmap.org and requires outbound access from your hosting plan.

## Phone notifications

Upload the updated Python files (including notifications.py and send_reminders.py), templates, static folder and requirements-pa.txt. Keep the existing instance directory. Run the following in a Bash console and reload the app from the Web tab.

```bash
cd ~/TaskVI
workon taskvi
pip install -r requirements-pa.txt
python send_reminders.py
```

The app stores its Web Push signing keys, device registrations and delivery queue in the same private SQLite database as your tasks. Keep this database across updates. By default the VAPID contact is the HTTPS site origin. To supply a contact address, set TASKVI_VAPID_SUBJECT to a mailto URI in both the web app and scheduled task environments.

For the free benjjvi.pythonanywhere.com deployment, GitHub Actions checks for due reminders and retries hourly at minute 23. In the hosted WSGI file, after importing the application, set `application.config["REMINDER_REPO"] = "benjjvi/TaskVI"` and reload. The endpoint is disabled by default. It verifies a short-lived GitHub identity token for this site's URL and accepts only the reminders workflow on main. No database credentials or push keys go to GitHub. To verify it, use **Actions → Task VI reminders → Run workflow** on main and check for HTTP 204. GitHub can pause schedules after 60 days of repository inactivity. Re-enable the workflow in Actions if needed.

Alternatively, if your plan supports **Tasks**, add an hourly scheduled task using this command, replacing USERNAME with the account name in both paths. Only one scheduler is needed.

```bash
/home/USERNAME/.virtualenvs/taskvi/bin/python /home/USERNAME/TaskVI/send_reminders.py
```

Use the same TASKVI_DATA directory for the scheduler and website if you changed the default. PythonAnywhere offers hourly tasks on paid accounts. On plans with daily scheduling, reminders go out on the first scheduled check after they become due. The host needs outbound HTTPS access to web.push.apple.com and fcm.googleapis.com.

Task assignment, review and confirmation trigger immediate delivery attempts. Confirmation sends both partners the completed and open totals and current relationship points. The scheduled job retries temporary delivery failures for up to 24 hours and checks for inactivity. A new pair or existing pair upgrading starts with a random 48–96 hour delay. Each new task or reminder resets that delay.

Open the installed app on each phone, sign in, then use **Account → Notifications → Enable notifications**. Allow the system prompt and tap **Send a test notification**. Use the Home Screen app on iOS 16.4 or later and the Chrome-installed app on Android. Notification previews can include task titles and names. Signing out disconnects the device. Enable notifications again after signing back in.
