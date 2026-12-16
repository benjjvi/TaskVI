"""PythonAnywhere WSGI entry point. Run directly to print the private setup URL."""
import hashlib
import hmac
import os
from pathlib import Path
import secrets
import sys

# Change these defaults if you use a custom domain, EU account or other folder.
project = Path(os.environ.get("TASKVI_PROJECT", Path.home() / "TaskVI"))
host = os.environ.get("TASKVI_HOST", f"{Path.home().name}.pythonanywhere.com").lower()
sys.path.insert(0, str(project))

from flask import abort, redirect, session
from app import app as application, db

# Derive the same setup code across reloads and WSGI workers.
setup_code = hmac.new(application.secret_key, b"Task VI hosted setup", hashlib.sha256).hexdigest()
application.config.update(
    DEBUG=False,
    TRUSTED_HOSTS=[host],
    SERVER_NAME=host,
    PREFERRED_URL_SCHEME="https",
    SESSION_COOKIE_NAME="__Host-taskvi",
    SESSION_COOKIE_SECURE=True,
    SESSION_COOKIE_HTTPONLY=True,
    SETUP_TOKEN=setup_code,
)


@application.get("/start/<code>")
def start_hosted_setup(code):
    if not secrets.compare_digest(code.encode(), setup_code.encode()):
        abort(404)
    if db().execute("SELECT 1 FROM home").fetchone() is None:
        session["setup"] = setup_code
    return redirect("/")


if __name__ == "__main__":
    with application.app_context():
        url = f"https://{host}/"
        if db().execute("SELECT 1 FROM home").fetchone() is None:
            url += "start/" + setup_code
        print(url)
