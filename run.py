"""Start Task VI on one private IPv4 interface."""
import argparse
from collections import defaultdict, deque
from ipaddress import IPv4Interface, IPv4Network, ip_address
import secrets
import socket
from threading import Lock, Thread
from time import monotonic

import psutil
from flask import abort, redirect, request, session
from waitress import create_server

from app import app, db, folder

PRIVATE = [IPv4Network(cidr) for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]


def interfaces():
    stats = psutil.net_if_stats()
    for name, addresses in psutil.net_if_addrs().items():
        if name not in stats or not stats[name].isup or name.startswith(("utun", "tun", "tap")):
            continue
        for addr in addresses:
            if addr.family == socket.AF_INET and addr.netmask:
                interface = IPv4Interface(f"{addr.address}/{addr.netmask}")
                if any(interface.network.subnet_of(block) for block in PRIVATE):
                    yield interface


def configure(interface):
    host = str(interface.ip)
    app.config.update(TRUSTED_HOSTS=[host], SESSION_COOKIE_NAME="taskvi_lan",
                      SETUP_TOKEN=secrets.token_urlsafe(24))
    attempts = defaultdict(deque)
    lock = Lock()

    @app.before_request
    def local_only():
        if ip_address(request.remote_addr) not in interface.network:
            abort(403)
        if request.method == "POST":
            with lock:
                now = monotonic()
                history = attempts[request.remote_addr]
                while history and history[0] <= now - 60:
                    history.popleft()
                if len(history) >= 15:
                    abort(429, "Too many requests. Try again in a minute.")
                history.append(now)

    @app.get("/start/<code>")
    def start(code):
        if not secrets.compare_digest(code.encode(), app.config["SETUP_TOKEN"].encode()):
            abort(404)
        if db().execute("SELECT 1 FROM home").fetchone() is None:
            session["setup"] = code
        return redirect("/")


def reminder_loop():
    from send_reminders import run_once
    from time import sleep
    while True:
        try:
            run_once()
        except Exception:
            app.logger.exception("Reminder check failed")
        sleep(300)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", help="Choose a private IP assigned to this computer")
    parser.add_argument("--port", type=int)
    parser.add_argument("--https", action="store_true", help="Serve the installable app over local HTTPS")
    args = parser.parse_args()
    if args.port is None:
        args.port = 5443 if args.https else 5051
    available = list(interfaces())
    if args.host:
        available = [i for i in available if str(i.ip) == args.host]
    if not available:
        parser.error("No matching private IPv4 address. Connect to Wi-Fi or Ethernet.")
    if len(available) > 1:
        parser.error("Choose a network with --host followed by one of " +
                     ", ".join(str(i.ip) for i in available))
    if not 1 <= args.port <= 65535:
        parser.error("Choose a port between 1 and 65535.")
    interface = available[0]
    configure(interface)
    with app.app_context():
        fresh = db().execute("SELECT 1 FROM home").fetchone() is None
    host = str(interface.ip)
    scheme = "https" if args.https else "http"
    try:
        if args.https:
            from cheroot.ssl.builtin import BuiltinSSLAdapter
            from cheroot.wsgi import Server
            from local_tls import credentials

            app.config.update(SESSION_COOKIE_SECURE=True, SESSION_COOKIE_NAME="__Host-taskvi")
            server = Server((host, args.port), app)
            server.ssl_adapter = BuiltinSSLAdapter(*credentials(folder, interface.ip))
            server.prepare()
        else:
            server = create_server(app, host=host, port=args.port,
                                   max_request_body_size=16384, connection_limit=64)
    except OSError as error:
        parser.error(f"Cannot listen on {host}:{args.port} ({error}). Check --host or --port.")
    url = f"{scheme}://{host}:{args.port}/"
    if fresh:
        url += "start/" + app.config["SETUP_TOKEN"]
    print("Task VI · Local HTTPS" if args.https else "Task VI · Trusted Wi-Fi only · HTTP is unencrypted")
    print("First phone — private setup link" if fresh else "Open on either phone to sign in")
    print(url, "\n\nPress Ctrl+C to stop.\n", flush=True)
    if args.https:
        Thread(target=reminder_loop, daemon=True).start()
        try:
            server.serve()
        finally:
            server.stop()
    else:
        server.run()


if __name__ == "__main__":
    main()
