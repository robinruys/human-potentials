from django.conf import settings
from django.core.checks import Error, Tags, Warning, register


@register(Tags.security, deploy=True)
def production_security_configuration(app_configs, **kwargs):
    if settings.DEBUG:
        return []
    findings = []
    if not settings.FIELD_ENCRYPTION_KEY:
        findings.append(
            Error(
                "HP_FIELD_ENCRYPTION_KEY ontbreekt; 2FA-geheimen mogen niet alleen van DJANGO_SECRET_KEY afhangen.",
                id="operations.E001",
            )
        )
    if not settings.ENFORCE_2FA:
        findings.append(Error("2FA is uitgeschakeld in productie.", id="operations.E002"))
    if settings.DATABASES["default"]["ENGINE"].endswith("sqlite3"):
        findings.append(
            Warning(
                "SQLite is bedoeld voor lokaal gebruik; configureer beheerde PostgreSQL voor productie.",
                id="operations.W001",
            )
        )
    default_storage = settings.STORAGES.get("default", {}).get("BACKEND", "")
    if default_storage.endswith("FileSystemStorage"):
        findings.append(
            Warning(
                "Lokale documentopslag is niet geschikt voor een schaalbare multi-instance productieomgeving.",
                id="operations.W002",
            )
        )
    return findings
