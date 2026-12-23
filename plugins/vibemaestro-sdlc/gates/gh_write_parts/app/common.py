"""The output line every part prints."""
import sys


def say(msg, out=None):
    (out or sys.stdout).write(msg + "\n")
    (out or sys.stdout).flush()
