from django.conf import settings
from django.utils import translation


class UserLanguageMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        language = settings.LANGUAGE_CODE
        supported_languages = {code for code, _label in settings.LANGUAGES}
        if (
            request.user.is_authenticated
            and request.user.language in supported_languages
        ):
            language = request.user.language
        translation.activate(language)
        request.LANGUAGE_CODE = translation.get_language()
        try:
            return self.get_response(request)
        finally:
            translation.deactivate()
