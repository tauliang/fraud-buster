"""Validate the explicit local profile before running any long-lived process."""
import os
import sys
from fiscal_sentry.operations.local import load_local_settings
settings,_=load_local_settings(dict(os.environ))
if sys.argv[1:]==['worker']:
    from fiscal_sentry.operations.worker import main
    main(settings=settings)
else:
    os.execvp(sys.argv[1],sys.argv[1:])
