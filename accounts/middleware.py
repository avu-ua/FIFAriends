from django.conf import settings
from django.utils import timezone, translation

from .timezones import DEFAULT_TIME_ZONE, time_zone_choices


class UserLanguageMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        language = settings.LANGUAGE_CODE
        time_zone = DEFAULT_TIME_ZONE
        if request.user.is_authenticated:
            language = request.user.language
            if request.user.time_zone in time_zone_choices():
                time_zone = request.user.time_zone
        translation.activate(language)
        timezone.activate(time_zone)
        request.LANGUAGE_CODE = translation.get_language()
        try:
            return self.get_response(request)
        finally:
            translation.deactivate()
            timezone.deactivate()
