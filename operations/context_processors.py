from django.conf import settings
from django.utils import translation


def portal_context(request):
    language = (translation.get_language() or settings.LANGUAGE_CODE).split("-")[0]
    return {
        "brand_name": "Human Potentials",
        "current_role": getattr(request.user, "role", None) if request.user.is_authenticated else None,
        "available_languages": settings.LANGUAGES,
        "current_language": language,
        "rtl_language": language in {"ar", "fa"},
    }
