"""Writes errors to ember.log in the data folder, so a user can send it in
when something breaks. Kept under about 1 MB."""
import logging
import logging.handlers
import os
import sys
import threading

import storage
from version import VERSION

LOG = os.path.join(storage.DATA, "ember.log")
log = logging.getLogger("ember")


def setup():
    try:
        os.makedirs(storage.DATA, exist_ok=True)
        h = logging.handlers.RotatingFileHandler(LOG, maxBytes=512 * 1024, backupCount=1,
                                                 encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        log.addHandler(h)
        log.setLevel(logging.INFO)
        log.info("Ember %s started on %s", VERSION, sys.platform)
    except Exception:
        return

    def hook(t, v, tb):
        log.error("Crash", exc_info=(t, v, tb))
        sys.__excepthook__(t, v, tb)
    sys.excepthook = hook
    threading.excepthook = lambda a: log.error(
        "Error in background work", exc_info=(a.exc_type, a.exc_value, a.exc_traceback))


def tk_errors(root):
    """Errors inside button clicks and timers go to the log too."""
    def report(t, v, tb):
        log.error("Error in the window", exc_info=(t, v, tb))
    root.report_callback_exception = report
