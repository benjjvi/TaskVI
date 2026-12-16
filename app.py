import json
import os
import secrets
import sqlite3
import ssl
import threading
import time
from time import time as current_time
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import certifi
import jwt
import notifications
from flask import Flask, abort, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__)
folder = Path(os.environ.get("TASKVI_DATA", app.instance_path))
folder.mkdir(exist_ok=True, mode=0o700)
key = folder / "secret"
if not key.exists():
    key.write_bytes(secrets.token_bytes(32))
app.config.update(SECRET_KEY=key.read_bytes(), SESSION_COOKIE_SAMESITE="Lax",
                  MAX_CONTENT_LENGTH=16384, DATABASE=folder / "task.db")


def db():
    if "db" not in g:
        g.db = sqlite3.connect(app.config["DATABASE"])
        g.db.execute("PRAGMA foreign_keys=ON")
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close(error):
    if "db" in g:
        g.db.close()


def init():
    with app.app_context():
        db().executescript("""
        CREATE TABLE IF NOT EXISTS users(
          id INTEGER PRIMARY KEY CHECK(id IN (1,2)), name TEXT, login TEXT UNIQUE, hash TEXT);
        CREATE TABLE IF NOT EXISTS tasks(
          id INTEGER PRIMARY KEY, title TEXT NOT NULL, lat REAL NOT NULL, lon REAL NOT NULL,
          assignee INTEGER NOT NULL REFERENCES users(id), done_by INTEGER REFERENCES users(id));
        CREATE TABLE IF NOT EXISTS home(
          id INTEGER PRIMARY KEY CHECK(id=1), label TEXT, lat REAL, lon REAL, invite TEXT);
        """)
        with db():
            db().execute("BEGIN IMMEDIATE")
            user_columns = {row["name"] for row in db().execute("PRAGMA table_info(users)")}
            if "version" not in user_columns:
                db().execute("ALTER TABLE users ADD COLUMN version INTEGER NOT NULL DEFAULT 0")
            columns = {row["name"] for row in db().execute("PRAGMA table_info(tasks)")}
            if "deadline" not in columns:
                db().execute("ALTER TABLE tasks ADD COLUMN deadline INTEGER")
                db().execute("ALTER TABLE tasks ADD COLUMN expires INTEGER NOT NULL DEFAULT 0")
                db().execute("ALTER TABLE tasks ADD COLUMN submitted_at INTEGER")
            if "confirmed_at" not in columns:
                db().execute("ALTER TABLE tasks ADD COLUMN confirmed_at TEXT")
            if "description" not in columns:
                db().execute("ALTER TABLE tasks ADD COLUMN description TEXT NOT NULL DEFAULT ''")

        notifications.init_push(db())


init()
lock = threading.Lock()
last = 0


@lru_cache(maxsize=128)
def search(query):
    global last
    params = urlencode(dict(q=query, format="jsonv2", limit=4))
    req = Request("https://nominatim.openstreetmap.org/search?" + params,
                  headers={"User-Agent": "TaskVI/1.0 (local couples map)"})
    with lock:
        time.sleep(max(0, last + 1.1 - time.monotonic()))
        last = time.monotonic()
        with urlopen(req, timeout=8, context=ssl.create_default_context(cafile=certifi.where())) as r:
            return [(p["display_name"][:220], float(p["lat"]), float(p["lon"])) for p in json.load(r)]


@app.before_request
def protect():
    if request.endpoint in ("static", "worker", "favicon", "check_reminders"):
        return
    if "uid" in session:
        g.user = db().execute("SELECT * FROM users WHERE id=?", (session["uid"],)).fetchone()
        if not g.user or g.user["version"] != session.get("version", 0):
            session.clear()
            if request.endpoint in ("tasks", "push_device"):
                abort(401)
            return redirect("/")
    session.setdefault("csrf", secrets.token_hex(24))
    if request.method == "POST" and request.form.get("csrf") != session["csrf"]:
        abort(400, "Please reload the page and try again.")


@app.after_request
def headers(response):
    response.headers.update({"Cache-Control": "no-store", "Referrer-Policy": "strict-origin",
                             "X-Frame-Options": "DENY"})
    return response


@app.get("/sw.js")
def worker():
    return app.send_static_file("sw.js")


@app.get("/favicon.ico")
def favicon():
    return app.send_static_file("favicon.ico")


GITHUB_ISSUER = "https://token.actions.githubusercontent.com"
github_keys = jwt.PyJWKClient(GITHUB_ISSUER + "/.well-known/jwks", timeout=8)


@app.post("/jobs/reminders")
def check_reminders():
    # Disabled unless the host opts in. This route only accepts a signed job
    # identity, never a browser session or caller-provided notification data.
    repo = app.config.get("REMINDER_REPO")
    if not repo:
        abort(404)
    auth = request.authorization
    if not auth or auth.type != "bearer" or not auth.token:
        abort(401)
    try:
        key = github_keys.get_signing_key_from_jwt(auth.token)
        claims = jwt.decode(auth.token, key.key, algorithms=["RS256"],
                            issuer=GITHUB_ISSUER, audience=f"https://{request.host}/jobs/reminders",
                            options={"require": ["exp", "iat"]})
    except jwt.PyJWKClientConnectionError:
        abort(503)
    except jwt.PyJWTError:
        abort(401)
    if (claims.get("repository") != repo
            or claims.get("workflow_ref") != f"{repo}/.github/workflows/reminders.yml@refs/heads/main"
            or claims.get("ref") != "refs/heads/main"
            or claims.get("event_name") not in ("schedule", "workflow_dispatch")):
        abort(403)
    notifications.schedule_reminders(db())
    notifications.deliver(db())
    return "", 204


@app.post("/push/<action>")
def push_device(action):
    uid = session.get("uid")
    if not uid:
        abort(401)
    try:
        subscription = notifications.validate_subscription(json.loads(request.form["subscription"]))
    except (ValueError, KeyError, TypeError, AttributeError):
        abort(400)
    endpoint = subscription["endpoint"]
    device = db().execute("SELECT * FROM devices WHERE endpoint=? AND uid=?", (endpoint, uid)).fetchone()
    if action == "status":
        if device:
            session["device"] = device["id"]
        return {"enabled": bool(device)}
    if action == "subscribe":
        with db():
            db().execute("BEGIN IMMEDIATE")
            previous = session.get("device")
            db().execute("DELETE FROM devices WHERE endpoint=? OR (id=? AND uid=?)",
                         (endpoint, previous, uid))
            subject = "https://" + (app.config["SERVER_NAME"] or request.host.split(":")[0])
            cursor = db().execute("INSERT INTO devices(uid,endpoint,subscription,subject) VALUES(?,?,?,?)",
                                  (uid, endpoint, json.dumps(subscription), subject))
            session["device"] = cursor.lastrowid
        return {"enabled": True}
    if action == "unsubscribe":
        with db():
            db().execute("DELETE FROM devices WHERE uid=? AND endpoint=?", (uid, endpoint))
        session.pop("device", None)
        return {"enabled": False}
    if action != "test" or not device:
        abort(404)
    private = db().execute("SELECT private_key FROM push_settings").fetchone()[0]
    data = json.dumps(dict(title="Task VI", body="Notifications are working on this device.",
                           path="/account", tag="test"))
    status = notifications.send(device, data, private, 120)
    if status in (404, 410):
        with db():
            db().execute("DELETE FROM devices WHERE id=?", (device["id"],))
        return {"enabled": False, "sent": False}
    return {"enabled": True, "sent": 200 <= status < 300}


@app.route("/tasks", methods=["GET", "POST"])
@app.post("/tasks/<int:task_id>")
def tasks(task_id=None):
    uid = session.get("uid")
    if uid not in (1, 2) or db().execute("SELECT count(*) FROM users").fetchone()[0] != 2:
        abort(403)
    if request.method == "POST":
        with db():
            if task_id is None:
                title = request.form.get("title", "").strip()
                description = request.form.get("description", "").strip()
                if len(description) > 500:
                    abort(400)
                lat = request.form.get("lat", type=float)
                lon = request.form.get("lon", type=float)
                if not (1 <= len(title) <= 140 and lat is not None and -85 <= lat <= 85
                        and lon is not None and -180 <= lon <= 180):
                    abort(400)
                timing = request.form.get("timing", "forever")
                if timing not in ("forever", "late", "expire"):
                    abort(400)
                deadline = None
                if timing != "forever":
                    deadline = request.form.get("deadline", type=int)
                    if deadline is None or not current_time() < deadline <= 253402300799:
                        abort(400, "Choose a future deadline.")
                created = db().execute("""
                    INSERT INTO tasks(title,lat,lon,assignee,description,deadline,expires)
                    VALUES(?,?,?,?,?,?,?)
                """, (title, lat, lon, 3 - uid, description, deadline, timing == "expire"))
                notifications.reset_reminder(db())
                notifications.enqueue(db(), [3 - uid], g.user["name"] + " set you a task", title,
                                      f"/#task-{created.lastrowid}", f"task-{created.lastrowid}")
            else:
                done = request.form.get("done")
                if done not in ("0", "1"):
                    abort(400)
                db().execute("BEGIN IMMEDIATE")
                task = db().execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
                now = int(current_time())
                if not task or (task["assignee"] == uid and task["done_by"] not in (None, uid)):
                    abort(409)
                if task["expires"] and now >= task["deadline"]:
                    if task["done_by"] is None or done == "0":
                        abort(409, "This deadline has passed.")
                # Preserve the first report when the sender confirms it later.
                submitted = (task["submitted_at"] or now) if done == "1" else None
                confirmed = None
                if done == "1" and uid != task["assignee"]:
                    confirmed = task["confirmed_at"] if task["done_by"] == uid else time.strftime(
                        "%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))
                db().execute("""
                    UPDATE tasks SET done_by=?, submitted_at=?, confirmed_at=? WHERE id=?
                """, (uid if done == "1" else None, submitted, confirmed, task_id))
                topic = f"task-{task_id}"
                if done == "0":
                    db().execute("DELETE FROM deliveries WHERE topic=?", (topic,))
                elif task["done_by"] != uid:
                    if uid == task["assignee"]:
                        notifications.enqueue(db(), [3 - uid], g.user["name"] + " finished a task",
                                              "Review " + task["title"], "/#" + topic, topic)
                    else:
                        snapshot = task_list(uid)
                        completed = sum(item["status"] == "confirmed" for item in snapshot)
                        active = sum(item["status"] in ("open", "reported") for item in snapshot)
                        points = completed - sum(item["penalty"] for item in snapshot)
                        label = "point" if abs(points) == 1 else "points"
                        notifications.enqueue(db(), [1, 2], "Confirmed · " + task["title"],
                                              f"{completed} done · {active} open · {points} relationship {label}",
                                              "/#stats", topic)
        # Commit first so delivery failures never roll back the task.
        notifications.deliver(db())
    return task_list(uid)


def task_list(uid):
    rows = db().execute("""
        SELECT t.id, t.title, t.description, t.confirmed_at, t.assignee AS partner_id, t.lat, t.lon, a.name AS assignee, s.name AS sender,
               t.assignee = ? AS incoming, t.deadline, t.expires, t.submitted_at,
               CASE WHEN t.done_by IS NULL THEN 'open'
                    WHEN t.done_by = t.assignee THEN 'reported'
                    ELSE 'confirmed' END AS status
        FROM tasks t JOIN users a ON a.id=t.assignee
        JOIN users s ON s.id != t.assignee
        ORDER BY t.done_by IS NOT NULL, t.id DESC
    """, (uid,))
    now = int(current_time())
    results = []
    for row in rows:
        task = dict(row)
        deadline = task["deadline"]
        task["locked"] = bool(task["expires"] and now >= deadline)
        submitted = task.pop("submitted_at")
        task["penalty"] = deadline is not None and (submitted or now) >= deadline
        if task["locked"] and task["status"] == "open":
            task["status"] = "expired"
        results.append(task)
    return results


@app.route("/account", methods=["GET", "POST"])
def account():
    if "uid" not in session:
        return redirect("/")
    user = g.user

    def page(error=None):
        return render_template("index.html", mode="account", user=user, error=error,
                               saved=session.pop("account_saved", False),
                               push_key=db().execute("SELECT public_key FROM push_settings").fetchone()[0])

    if request.method == "GET":
        return page()
    name = request.form.get("name", "").strip()
    login = request.form.get("login", "").strip().casefold()
    current = request.form.get("current", "")
    password = request.form.get("new_password", "")
    if not (1 <= len(name) <= 60 and 1 <= len(login) <= 150):
        return page("Enter your name and a username.")
    if "@" in login:
        return page("Choose a username without @.")
    if password != request.form.get("confirm", ""):
        return page("The new passwords must match.")
    if password and not 8 <= len(password) <= 256:
        return page("Use 8–256 characters for the new password.")
    if not check_password_hash(user["hash"], current):
        return page("Your current password was incorrect.")
    digest = user["hash"]
    if password:
        digest = generate_password_hash(password, method="pbkdf2:sha256:1000000")
    version = user["version"] + int(bool(password) or login != user["login"])
    try:
        with db():
            updated = db().execute("""
                UPDATE users SET name=?, login=?, hash=?, version=?
                WHERE id=? AND version=?
            """, (name, login, digest, version, user["id"], user["version"]))
            if not updated.rowcount:
                session.clear()
                return redirect("/")
            if version != user["version"]:
                db().execute("DELETE FROM devices WHERE uid=? AND id!=?",
                             (user["id"], session.get("device", -1)))
    except sqlite3.IntegrityError:
        return page("That username is taken.")
    session.update(version=version, account_saved=True)
    return redirect("/account")


@app.post("/logout")
def logout():
    with db():
        db().execute("DELETE FROM devices WHERE uid=? AND id=?",
                     (session.get("uid"), session.get("device")))
    session.clear()
    return redirect("/")


@app.route("/", methods=["GET", "POST"])
@app.route("/join/<token>", methods=["GET", "POST"])
def index(token=None):
    home = db().execute("SELECT * FROM home").fetchone()
    setup_token = app.config.get("SETUP_TOKEN")
    if not home and setup_token and session.get("setup") != setup_token:
        abort(403, "Open the private setup link printed in the server terminal.")
    users = db().execute("SELECT * FROM users ORDER BY id").fetchall()
    form = request.form

    def show(mode, error=None, **values):
        return render_template("index.html", mode=mode, error=error, home=home,
                               users=users, **values)

    if token and (not home or token != home["invite"]):
        return show("expired"), 410
    if session.get("uid") in [u["id"] for u in users]:
        if home["invite"]:
            return show("waiting", link=url_for("index", token=home["invite"], _external=True,
                                               _scheme="https" if app.config["SESSION_COOKIE_SECURE"] else request.scheme))
        return show("map")

    login = form.get("login", "").strip().casefold()
    password = form.get("password", "")
    if home and not token:
        if request.method == "GET":
            return show("login")
        user = next((u for u in users if u["login"] == login), None)
        if not user or not check_password_hash(user["hash"], password):
            return show("login", "Check your username and password.")
        uid = user["id"]
    else:
        if not token:
            if request.method == "GET":
                return show("location")
            if "query" in form:
                query = form["query"].strip()
                if not 2 <= len(query) <= 120:
                    return show("location", "Enter a city or postcode.")
                try:
                    options = search(query)
                except (OSError, ValueError, KeyError):
                    return show("location", "Location search is unavailable. Please try again.")
                if not options:
                    return show("location", "No matches. Try adding a country.")
                session["options"] = options
                return show("choose", options=options)
            if "choice" in form:
                choice = form.get("choice", type=int)
                options = session.pop("options", [])
                if choice is None or not 0 <= choice < len(options):
                    return redirect("/")
                session["place"] = options[choice]
                return show("setup")
            if "place" not in session:
                return redirect("/")
        elif request.method == "GET":
            return show("join")
        mode = "join" if token else "setup"
        name = form.get("name", "").strip()
        if not (1 <= len(name) <= 60 and 1 <= len(login) <= 150 and 8 <= len(password) <= 256):
            return show(mode, "Enter your name, username, and a password of 8–256 characters.")
        if "@" in login:
            return show(mode, "Choose a username without @.")
        digest = generate_password_hash(password, method="pbkdf2:sha256:1000000")
        uid = 2 if token else 1
        try:
            with db():
                if token:
                    if not db().execute("UPDATE home SET invite=NULL WHERE invite=?", (token,)).rowcount:
                        return show("expired"), 410
                else:
                    db().execute("INSERT INTO home VALUES(1,?,?,?,?)",
                                 (*session["place"], secrets.token_urlsafe(32)))
                db().execute("INSERT INTO users(id,name,login,hash) VALUES(?,?,?,?)", (uid, name, login, digest))
                if token:
                    notifications.reset_reminder(db())
        except sqlite3.IntegrityError:
            if not token:
                return redirect("/")
            return show(mode, "That username is taken.")
    session.clear()
    session["uid"] = uid
    session["version"] = user["version"] if home and not token else 0
    if "@" in login:
        return redirect("/account")
    return redirect("/")


if __name__ == "__main__":
    app.run(port=5050)
