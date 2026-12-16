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
