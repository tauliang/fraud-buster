"""Validate every shared process before it starts listening or working."""
import os
import sys
from fiscal_sentry.operations.startup import load_settings
load_settings(os.environ)
os.execvp(sys.argv[1],sys.argv[1:])
