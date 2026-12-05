"""Tempora's packaged Windows entry point."""

import argparse
from contextlib import contextmanager
import ctypes
import errno
import hashlib
import hmac
from http.client import HTTPConnection, HTTPException
import json
import logging
from logging.handlers import RotatingFileHandler
import msvcrt
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import sys
from tempfile import NamedTemporaryFile
from threading import Event, Thread
import time
import webbrowser

from flask import abort, request
from waitress import create_server, wasyncore

from app import DIST, app
from backup import BACKUP_LIMIT
from database import DB_FILE, SCHEMA_FILE, db
from routes.focus_routes import checkpoint_focus
from version import VERSION


PORT = 47821
LOOPBACK = "127.0.0.1"
LOGGER = logging.getLogger("tempora")


def absolute_path(value):
    path = Path(value)
    if not path.is_absolute():
        raise ValueError("Tempora data overrides require an absolute path.")
    return path.resolve()


def data_locations():
    root = absolute_path(os.environ.get("TEMPORA_DATA_DIR") or Path(os.environ["LOCALAPPDATA"]) / "Tempora")
    database = absolute_path(os.environ.get("TEMPORA_DB_PATH") or root / "calendar.sqlite3")
    if database == Path(DB_FILE).resolve():
        raise ValueError("Use Backup and restore to transfer a development calendar to Tempora.")
    return root, database


@contextmanager
def instance_lock(path):
    # Keep the lock filename across launches. Windows releases the byte lock on process exit.
    with path.open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as error:
            if error.errno not in (errno.EACCES, errno.EAGAIN):
                raise
            yield False
            return
        yield True


def proof(secret, challenge):
    return hmac.new(bytes.fromhex(secret), challenge.encode("ascii"), hashlib.sha256).hexdigest()


def read_instance(path):
    try:
        with path.open("rb") as record:
            data = json.loads(record.read(2048))
        port, secret = data["port"], data["secret"]
        if type(port) is int and 0 < port <= 65535 and isinstance(secret, str) and len(bytes.fromhex(secret)) == 32:
            return port, secret
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def verified_workspace(record):
    instance = read_instance(record)
    if not instance:
        return None
    port, secret = instance
    challenge = secrets.token_hex(16)
    connection = HTTPConnection(LOOPBACK, port, timeout=0.5)
    try:
        connection.request("GET", "/runtime/ready", headers={"X-Tempora-Challenge": challenge})
        response = connection.getresponse()
        if response.status == 200 and hmac.compare_digest(response.read(65), proof(secret, challenge).encode("ascii")):
            return f"http://{LOOPBACK}:{port}/app"
    except (OSError, HTTPException):
        pass
    finally:
        connection.close()
    return None


@contextmanager
def launch_slot(lock, record):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        with instance_lock(lock) as owner:
            if owner:
                yield None
                return
        url = verified_workspace(record)
        if url:
            yield url
            return
        # The owner may be exiting or recovering. Try the lock again before reusing its record.
        time.sleep(0.1)
    raise RuntimeError("Tempora did not become ready. Close any running Tempora instance, then launch it again.")


def write_instance(path, port, secret):
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8", delete=False) as handle:
            temporary = Path(handle.name)
            json.dump({"port": port, "secret": secret}, handle)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def open_workspace(url, open_browser):
    if open_browser:
        try:
            if webbrowser.open(url):
                return
        except (OSError, webbrowser.Error):
            pass
        raise RuntimeError("Set a default browser in Windows Settings, then launch Tempora again.")


def serve(listener, record, root, database, open_browser):
    port = listener.getsockname()[1]
    origin = f"http://{LOOPBACK}:{port}"
    secret = secrets.token_hex(32)
    stopping = Event()
    app.config.update(RELEASE_ORIGIN=origin, DEBUG=False)

    @app.get("/runtime/ready")
    def ready():
        challenge = request.headers.get("X-Tempora-Challenge", "")
        if stopping.is_set() or len(challenge) != 32 or any(char not in "0123456789abcdef" for char in challenge):
            abort(404)
        return proof(secret, challenge)

    @app.before_request
    def prohibit_new_work_during_shutdown():
        if stopping.is_set() and request.endpoint != "ready":
            abort(503, "Tempora is shutting down.")

    @app.get("/runtime")
    def runtime():
        return {
            "version": VERSION,
            "data_directory": str(root),
            "database_directory": str(database.parent),
        }

    @app.post("/runtime/exit")
    def exit_tempora():
        if request.headers.get("Origin") != origin or request.headers.get("X-Tempora-Action") != "exit":
            abort(403)

        stopping.set()
        return {"state": "exiting"}

    channels = {}
    server = create_server(
        app, map=channels, sockets=[listener], threads=4, max_request_header_size=16 * 1024,
        max_request_body_size=BACKUP_LIMIT, connection_limit=48, channel_timeout=30,
        expose_tracebacks=False, ident="Tempora",
    )
    browser_errors = []

    def handoff():
        try:
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                url = verified_workspace(record)
                if url:
                    open_workspace(url, open_browser)
                    return
                time.sleep(0.1)
            raise RuntimeError("The local server did not become ready. Launch Tempora again.")
        except RuntimeError as error:
            browser_errors.append(error)

    def save_running_timer():
        while not stopping.wait(30):
            try:
                checkpoint_focus()
            except sqlite3.Error:
                LOGGER.warning("Could not save the focus timer checkpoint")

    opener = Thread(target=handoff, daemon=True)
    timer = Thread(target=save_running_timer, daemon=True)
    try:
        write_instance(record, port, secret)
        started = time.monotonic()
        opener.start()
        timer.start()
        LOGGER.info("Tempora %s started", VERSION)
        drain_until = None
        while channels:
            wasyncore.loop(timeout=0.2, count=1, map=channels)
            if stopping.is_set():
                if drain_until is None:
                    server.accepting = False
                    drain_until = time.monotonic() + 15
                # Waitress tracks queued/in-flight requests and unsent response bytes per connection.
                if time.monotonic() >= drain_until or not any(
                    channel.requests or channel.total_outbufs_len for channel in tuple(server.active_channels.values())
                ):
                    break
                continue
            if browser_errors:
                raise browser_errors[0]
            if opener.is_alive() and time.monotonic() - started > 20:
                raise RuntimeError("The default browser took too long to open. Check Windows browser settings.")
        if not stopping.is_set():
            raise RuntimeError("The local server stopped. Reopen Tempora and check the log if the problem recurs.")
    finally:
        stopping.set()
        for channel in tuple(server.active_channels.values()):
            channel.handle_close()
        server.close()
        wasyncore.close_all(channels, ignore_all=True)
        dispatcher = server.task_dispatcher
        dispatcher.shutdown(timeout=0)
        # Hold the instance lock until every in-flight database operation has exited.
        with dispatcher.lock:
            dispatcher.thread_exit_cv.wait_for(lambda: not dispatcher.threads)
        if timer.ident is not None:
            timer.join()
        try:
            checkpoint_focus(pause=True)
        except sqlite3.Error:
            LOGGER.warning("Could not save the focus timer before exit")
        record.unlink(missing_ok=True)
        LOGGER.info("Tempora stopped")


def launch(args):
    root, database = data_locations()
    root.mkdir(parents=True, exist_ok=True)
    log_dir = root / "logs"
    log_dir.mkdir(exist_ok=True)
    database.parent.mkdir(parents=True, exist_ok=True)
    lock = database.with_name(f"{database.name}.tempora-lock")
    record = database.with_name(f"{database.name}.tempora-instance")
    with launch_slot(lock, record) as existing:
        if existing:
            open_workspace(existing, not args.no_browser)
            return

        record.unlink(missing_ok=True)
        handler = RotatingFileHandler(log_dir / "tempora.log", maxBytes=256 * 1024, backupCount=2, encoding="utf-8")
        # Exception messages from dependencies can contain submitted values. Keep diagnostic types only.
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        LOGGER.addHandler(handler)
        LOGGER.setLevel(logging.INFO)
        logging.getLogger("waitress").disabled = True
        app.logger.disabled = True
        try:
            frozen = getattr(sys, "frozen", False)
            dist = Path(sys._MEIPASS) / "frontend" if frozen else DIST
            if not (dist / "index.html").is_file() or not (dist / "assets").is_dir() or not Path(SCHEMA_FILE).is_file():
                raise RuntimeError("Tempora's files are incomplete. Extract the entire release ZIP into a new folder.")
            app.config["FRONTEND_DIST"] = dist
            os.environ["TEMPORA_DB_PATH"] = str(database)
            if Path(db.db_path).resolve() != database:
                raise RuntimeError("The database location could not be verified.")
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                try:
                    listener.bind((LOOPBACK, args.port))
                except OSError:
                    raise RuntimeError(
                        f"Local port {args.port} is unavailable. Close the program using it or contact support."
                    ) from None
                try:
                    db.init_db()
                    checkpoint_focus()
                except (OSError, sqlite3.Error, RuntimeError) as error:
                    detail = str(error) if str(error).startswith("Unsupported Tempora database schema") else (
                        "Check free disk space and write permissions. Keep the calendar and recovery copies before retrying."
                    )
                    raise RuntimeError(f"Tempora could not open or upgrade the calendar. {detail}") from None
                serve(listener, record, root, database, not args.no_browser)
        except Exception as error:
            LOGGER.error("Tempora failed to start or stopped unexpectedly (%s)", type(error).__name__)
            raise
        finally:
            LOGGER.removeHandler(handler)
            handler.close()


def main():
    parser = argparse.ArgumentParser(description="Start Tempora")
    parser.add_argument("--version", action="version", version=VERSION)
    parser.add_argument("--no-browser", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--port", type=int, default=PORT, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("port must be between 0 and 65535")
    try:
        launch(args)
    except KeyboardInterrupt:
        return 0
    except Exception as error:
        message = str(error) if type(error) in (RuntimeError, ValueError) else (
            "Tempora could not start. Check data folder permissions, available disk space and the Tempora log."
        )
        if getattr(sys, "frozen", False) and not args.no_browser:
            ctypes.windll.user32.MessageBoxW(None, message, "Tempora", 0x10)
        elif sys.stderr is not None:
            print(message, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
