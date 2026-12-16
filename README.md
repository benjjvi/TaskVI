# Task VI

A local Flask app for one pair. Requires Python 3.9+ and internet access for location search and map tiles.

## Run on macOS or Linux

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
```

Open http://127.0.0.1:5050, select a location, create your account and copy the invitation. Open it in a private window or another browser to try the second account. The waiting screen checks for your partner every eight seconds. Both people can sign in at the root address after setup.

## Run on phones

After installing the requirements, run this from the project folder.

```sh
.venv/bin/python run.py
```

Keep the terminal open. Connect both phones to the same trusted home Wi-Fi as the computer and open the printed link. Allow incoming connections if the firewall asks. On a fresh installation, keep the first link private until setup finishes. Restarting invalidates unfinished setup links. Share the separate partner link from the invitation screen. Existing accounts sign in directly. Use Ctrl+C to stop.

Waitress listens on one private IPv4 address, port 5051. Use --host with your computer's Wi-Fi IP if several networks are available, or --port 5052 if the port is busy. Guest Wi-Fi may block connections between devices. If the computer changes IP, restart and copy the new link.

Only clients on the selected subnet can connect. The app validates hostnames and limits each address to 15 form submissions per minute. HTTP is unencrypted, so use unique test passwords. Avoid public networks, port forwarding and internet exposure. Stop any other server using the same data before first setup.

## Data and testing

The first visitor to complete setup claims the installation. Anyone with the unused invitation can claim the second account. It stays valid until redeemed. Sign in with a case-insensitive username. Keep the instance directory private. It holds the SQLite database and session signing key. Set TASKVI_DATA to a fresh directory to try another pair without overwriting existing data.

Search terms go to OpenStreetMap Nominatim. Map views request OpenFreeMap Positron via MapLibre GL JS 5.6.2 (see static/maplibre-LICENSE.txt), with OpenStreetMap tiles as fallback. Leaflet 1.9.4 is bundled under its license in static/LICENSE.

Run `.venv/bin/python -m unittest` for the two-client flow using temporary storage and a simulated search.

## Assigned tasks

Choose New task to assign a task to your partner. Search for named places and streets from the map areas loaded during this visit, ranked by distance from home. You can also pick a spot manually. The fallback raster map supports manual placement.

Mark done sends the task for confirmation. The sender can confirm directly or after the recipient reports completion. Confirmation removes the waypoint and moves the task into Completed, where the sender can reopen it. Both phones check for changes every five seconds while the page is visible.

## Install Task VI on phones

Run `.venv/bin/python run.py --https` from the project directory. This uses port 5443 and the same database as the HTTP server. Keep the computer awake and the server running. A stable private IP makes the installed address reusable.

1. Transfer only the public TaskVI.cer file printed by the launcher to each phone, using a trusted transfer such as AirDrop or USB. Keep server.key on the computer. The signing key is discarded when the certificate is created.
2. On iPhone, open the certificate and install the profile in Settings → General → VPN & Device Management. Enable full trust for Task VI Home in Settings → General → About → Certificate Trust Settings. On Android, search Settings for Install a certificate and select CA certificate. Menu names vary by device.
3. Open the printed HTTPS address on the same network and verify it loads without a certificate warning. Sign in using your existing credentials.
4. In Chrome on Android, use Install Task VI in Account or the task menu when Chrome offers installation. Chrome’s menu also offers Add to Home screen. In Safari on iPhone, use Share → Add to Home Screen → Open as Web App → Add.
5. The installed app needs a connection to the server for tasks and stats. The offline page and app icons are cached locally. Private account pages and task responses stay out of the offline cache.

The launcher prints the certificate expiry date. For renewal, stop the HTTPS server, rename its tls-IP directory inside instance, then restart with --https. Transfer and trust the replacement public certificate and remove the previous trust profile on each phone. Changing the server IP also requires trusting the new certificate and reinstalling the app from its new address.

## Phone notifications

With the updated dependencies installed, launch with `.venv/bin/python run.py --https`. Each partner can enable push alerts and send a test from Account → Notifications inside their installed app. The HTTPS launcher checks reminders every five minutes while running. For hosted deployment, follow the [PythonAnywhere notification setup](PYTHONANYWHERE.md#phone-notifications).
