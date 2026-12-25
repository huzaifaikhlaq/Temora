"""Django management command entry point delegating to billing.seeders.plans."""

from billing.seeders.plans import *  # noqa: F401,F403
from billing.seeders.plans import Command  # noqa: F401
