"""Constants for the Lean Utility Meter integration."""

from enum import Enum

DOMAIN = "lean_utility_meter"


class Inherit(Enum):
    """Marks a presentation override that was not given, unlike an explicit None.

    Our own marker on purpose: Home Assistant's equivalent changes name between
    the releases we support.
    """

    INHERIT = 0


INHERIT = Inherit.INHERIT
