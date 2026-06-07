from django.contrib.auth.backends import ModelBackend

from .crypto import blind_index
from .models import User


class EmailBackend(ModelBackend):
    def authenticate(self, request, username=None, password=None, email=None, **kwargs):
        identifier = email or username
        if not identifier or password is None:
            return None
        try:
            user = User.objects.get(email_hash=blind_index(identifier))
        except User.DoesNotExist:
            User().set_password(password)
            return None
        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None
