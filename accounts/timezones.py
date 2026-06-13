from functools import lru_cache
from zoneinfo import available_timezones


DEFAULT_TIME_ZONE = "Europe/Zurich"


@lru_cache(maxsize=1)
def time_zone_choices():
    return tuple(
        sorted(
            zone
            for zone in available_timezones()
            if not zone.startswith(("posix/", "right/"))
            and zone not in {"Factory", "localtime"}
        )
    )
