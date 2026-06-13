from datetime import timedelta

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .crypto import blind_index, code_digest, decrypt, encrypt


class UserManager(BaseUserManager):
    use_in_migrations = True

    def get_by_natural_key(self, email):
        return self.get(email_hash=blind_index(email))

    def create_user(self, email, nickname, password=None, **extra_fields):
        if not email:
            raise ValueError("An email address is required.")
        if not nickname:
            raise ValueError("A nickname is required.")
        user = self.model(**extra_fields)
        user.email = email
        user.nickname = nickname
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, nickname, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)
        extra_fields.setdefault("is_admin", True)
        if not extra_fields["is_staff"] or not extra_fields["is_superuser"]:
            raise ValueError("A superuser must have staff and superuser status.")
        if not extra_fields["is_admin"]:
            raise ValueError("A superuser must have FIFAkumpels administrator status.")
        return self.create_user(email, nickname, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    class Language(models.TextChoices):
        ENGLISH = "en", _("English")
        UKRAINIAN = "uk", _("Ukrainian")
        RUSSIAN = "ru", _("Russian")

    encrypted_email = models.TextField()
    email_hash = models.CharField(max_length=64, unique=True, db_index=True)
    encrypted_nickname = models.TextField()
    is_active = models.BooleanField(default=False)
    is_staff = models.BooleanField(default=False)
    is_admin = models.BooleanField(default=False)
    language = models.CharField(
        max_length=2,
        choices=Language.choices,
        default=Language.ENGLISH,
    )
    time_zone = models.CharField(max_length=64, default="Europe/Zurich")
    bet_reminders_enabled = models.BooleanField(default=True)
    date_joined = models.DateTimeField(default=timezone.now)

    objects = UserManager()

    USERNAME_FIELD = "email_hash"
    REQUIRED_FIELDS = []

    @property
    def email(self):
        return decrypt(self.encrypted_email)

    @email.setter
    def email(self, value):
        value = self.__class__.objects.normalize_email(value).strip()
        self.encrypted_email = encrypt(value)
        self.email_hash = blind_index(value)

    @property
    def nickname(self):
        return decrypt(self.encrypted_nickname)

    @nickname.setter
    def nickname(self, value):
        self.encrypted_nickname = encrypt(value.strip())

    def __str__(self):
        return self.nickname or "User"


class RegistrationCode(models.Model):
    class Purpose(models.TextChoices):
        ADMIN = "admin", "Administrator verification"
        STANDARD = "standard", "Friend approval"

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="registration_code")
    digest = models.CharField(max_length=64)
    purpose = models.CharField(max_length=10, choices=Purpose.choices)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    @classmethod
    def issue(cls, user, code, purpose):
        lifetime = timedelta(minutes=15) if purpose == cls.Purpose.ADMIN else timedelta(hours=48)
        cls.objects.filter(user=user).delete()
        return cls.objects.create(
            user=user,
            digest=code_digest(code),
            purpose=purpose,
            expires_at=timezone.now() + lifetime,
        )

    def is_valid(self, code):
        return (
            self.used_at is None
            and self.expires_at > timezone.now()
            and self.digest == code_digest(code)
        )

    def consume(self):
        self.used_at = timezone.now()
        self.save(update_fields=["used_at"])
