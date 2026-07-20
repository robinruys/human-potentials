"""Create the minimal GNU MO catalogue Django needs to accept Somali.

UI strings live in operations/ui_translations.py; this catalogue only makes
the language discoverable by Django's LocaleMiddleware on Windows systems
where GNU msgfmt is usually unavailable.
"""

import struct
from pathlib import Path


header = (
    "Project-Id-Version: Human Potentials\n"
    "Language: so\n"
    "Content-Type: text/plain; charset=UTF-8\n"
    "Plural-Forms: nplurals=2; plural=(n != 1);\n"
).encode("utf-8")

# GNU MO: header, one original-string table row, one translation table row,
# then NUL-terminated msgid "" and its metadata translation.
original_offset = 44
translation_offset = original_offset + 1
payload = b"".join(
    [
        struct.pack("<7I", 0x950412DE, 0, 1, 28, 36, 0, 0),
        struct.pack("<2I", 0, original_offset),
        struct.pack("<2I", len(header), translation_offset),
        b"\0",
        header,
        b"\0",
    ]
)

target = Path(__file__).resolve().parents[1] / "operations" / "locale" / "so" / "LC_MESSAGES" / "django.mo"
target.parent.mkdir(parents=True, exist_ok=True)
target.write_bytes(payload)
print(target)
