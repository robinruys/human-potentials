import re
from html import escape, unescape

from django.conf import settings
from django.shortcuts import redirect
from django.template.loader import render_to_string
from django.urls import Resolver404, resolve
from django.utils import translation

from .ui_translations import translate_ui


TEXT_NODE = re.compile(r">([^<>]+)<")
TRANSLATABLE_ATTRIBUTE = re.compile(r'(?P<name>placeholder|aria-label|title|alt)="(?P<value>[^"]+)"')
META_DESCRIPTION = re.compile(r'(<meta name="description" content=")([^"]*)(")')


class UITranslationMiddleware:
    """Translate static UI copy while leaving user-entered data untouched."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        portal_prefixes = ("/beheer/", "/intercedent/", "/werkgever/", "/werknemer/", "/portaal/", "/planning/")
        is_portal_page = request.path.startswith(portal_prefixes)
        request_role = getattr(getattr(request, "user", None), "role", None)
        employee_portal = request.path.startswith("/werknemer/") or (
            is_portal_page and request_role == "employee"
        )
        if (
            settings.LANGUAGE_COOKIE_NAME not in request.COOKIES
            and getattr(request, "user", None)
            and request.user.is_authenticated
            and request.user.preferred_language in {code for code, _ in settings.LANGUAGES}
        ):
            translation.activate(request.user.preferred_language)
            request.LANGUAGE_CODE = request.user.preferred_language

        # Internal and employer screens deliberately use one operational
        # language. Activate Dutch before template rendering as well, so dates,
        # form errors and choice labels cannot inherit an employee language
        # cookie from a shared browser.
        if is_portal_page and not employee_portal:
            translation.activate(settings.LANGUAGE_CODE)
            request.LANGUAGE_CODE = settings.LANGUAGE_CODE

        response = self.get_response(request)
        content_type = response.headers.get("Content-Type", "")
        if response.streaming or not content_type.startswith("text/html") or request.path.startswith("/django-admin/"):
            return response

        language = (translation.get_language() or settings.LANGUAGE_CODE).split("-")[0]
        # Operational and compliance terminology remains Dutch for internal and
        # employer roles. The multilingual portal is deliberately limited to
        # employees, while the public site and account flow remain multilingual.
        if is_portal_page and not employee_portal:
            language = settings.LANGUAGE_CODE
        direction = "rtl" if language in {"ar", "fa"} else "ltr"
        html = response.content.decode(response.charset)

        def html_language(match):
            tag = match.group(0)
            if re.search(r'\blang="[^"]*"', tag):
                tag = re.sub(r'\blang="[^"]*"', f'lang="{language}"', tag)
            else:
                tag = tag[:-1] + f' lang="{language}">'
            if re.search(r'\bdir="[^"]*"', tag):
                tag = re.sub(r'\bdir="[^"]*"', f'dir="{direction}"', tag)
            else:
                tag = tag[:-1] + f' dir="{direction}">'
            return tag

        html = re.sub(r"<html\b[^>]*>", html_language, html, count=1, flags=re.IGNORECASE)

        if language != "nl":
            def translate_node(match):
                original = match.group(1)
                stripped = original.strip()
                if not stripped:
                    return match.group(0)
                translated = translate_ui(stripped, language)
                if translated == stripped:
                    return match.group(0)
                start = original[: len(original) - len(original.lstrip())]
                end = original[len(original.rstrip()):]
                return f">{start}{translated}{end}<"

            def translate_attribute(match):
                value = match.group("value")
                return f'{match.group("name")}="{translate_ui(value, language)}"'

            html = TEXT_NODE.sub(translate_node, html)
            html = TRANSLATABLE_ATTRIBUTE.sub(translate_attribute, html)
            if '<body class="public-site">' in html:
                html = META_DESCRIPTION.sub(
                    lambda match: match[1] + escape(translate_ui(unescape(match[2]), language)) + match[3], html,
                )

        stylesheet = f'{settings.STATIC_URL}css/i18n.css'
        if "css/i18n.css" not in html:
            html = html.replace("</head>", f'<link rel="stylesheet" href="{stylesheet}"></head>', 1)
        allow_floating_switch = not is_portal_page or employee_portal
        if "data-language-switch" not in html and allow_floating_switch:
            switch = render_to_string(
                "shared/language_switch.html",
                {"language_switch_floating": True},
                request=request,
            )
            html = html.replace("</body>", f"{switch}</body>", 1)

        response.content = html.encode(response.charset)
        if "Content-Length" in response.headers:
            response.headers["Content-Length"] = str(len(response.content))
        return response


class TwoFactorRequiredMiddleware:
    exempt_names = {
        "home",
        "public_employers",
        "public_workers",
        "public_apply",
        "public_about",
        "public_contact",
        "login",
        "logout",
        "two_factor_setup",
        "two_factor_verify",
        "accept_invitation",
        "health",
        "set_language",
    }

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if settings.ENFORCE_2FA and request.user.is_authenticated:
            # URL resolution normally happens after middleware is entered, so
            # request.resolver_match is not reliable here. Resolve explicitly
            # to keep the 2FA setup and verification pages out of redirect loops.
            try:
                view_name = resolve(request.path_info).url_name
            except Resolver404:
                view_name = None
            if view_name not in self.exempt_names and not request.session.get("two_factor_verified"):
                device = getattr(request.user, "two_factor_device", None)
                if device and device.confirmed:
                    return redirect("login")
                return redirect("two_factor_setup")
        return self.get_response(request)


class PortalSecurityHeadersMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
            "script-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'self'; "
            "frame-ancestors 'none'; form-action 'self'",
        )
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
        if getattr(request, "user", None) and request.user.is_authenticated:
            response.headers["Cache-Control"] = "private, no-store"
        return response
