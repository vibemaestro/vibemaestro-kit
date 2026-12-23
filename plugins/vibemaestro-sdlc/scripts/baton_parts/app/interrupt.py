"""The stop signal of a run, and the mark of a used signature."""
import signal


class Interrupted(Exception):
    """SIGTERM or SIGHUP (a tool timeout, a closed terminal): handled like Ctrl-C, which a background job never receives."""


def _on_term(_signum, _frame):
    raise Interrupted()


def sigmask(how, sigs=()):
    """signal.pthread_sigmask with SIG_BLOCK (how "block") or SIG_SETMASK ("set"), or None where there is none (Windows, which
    has neither the call nor the constants): no other process sends a stop signal there, and Ctrl-C raises where it lands.
    shortcut: nothing is held on Windows, so a Ctrl-C there can land inside a write the mask guards elsewhere; upgrade with a
    console control handler if a Windows interrupt ever leaves a write half done."""
    if not hasattr(signal, "pthread_sigmask"):
        return None
    return signal.pthread_sigmask(signal.SIG_BLOCK if how == "block" else signal.SIG_SETMASK, sigs)


RUN = {"consumed": False}                               # set once `run` has used its signature
