"""Run periodically from PythonAnywhere Tasks using the web app virtualenv."""
from app import app, db
from notifications import schedule_reminders, deliver


def run_once():
    with app.app_context():
        schedule_reminders(db())
        deliver(db())


if __name__ == "__main__":
    run_once()
