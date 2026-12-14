"""Encrypt the Copernicus secret with the installation's Django key."""
from cryptography.fernet import InvalidToken
from django.conf import settings
from django.views.decorators.debug import sensitive_variables

from apps.base.models import SatelliteCredentials
from apps.base.secrets import installation_cipher


def _cipher():
    return installation_cipher(settings.SECRET_KEY, b'abies/copernicus-credentials/v1')


@sensitive_variables()
def encrypt_secret(secret):
    return _cipher().encrypt(secret.encode()).decode('ascii')


@sensitive_variables()
def decrypt_secret(row):
    if row and row.encrypted_secret:
        try:
            return _cipher().decrypt(row.encrypted_secret.encode('ascii')).decode()
        except (InvalidToken, UnicodeError):
            return None
    return None


@sensitive_variables()
def load_credentials():
    row = SatelliteCredentials.objects.filter(pk=1).first()
    secret = decrypt_secret(row)
    return (row.client_id, secret) if secret and row.client_id else None
