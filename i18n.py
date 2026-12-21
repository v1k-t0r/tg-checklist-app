"""The server's own words: the message Share sends and a copied list's name.

The app speaks English, or Russian to users whose Telegram is in Russian (the
language_code in their init data). index.html has the page's strings.
"""

LANGUAGES = ("en", "ru")


def language(code):
    """"ru" for a Russian language_code ("ru", "ru-RU"), else "en"."""
    if isinstance(code, str) and code.split("-")[0].lower() == "ru":
        return "ru"
    return "en"


def ru_plural(n, one, few, many):
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def money(cents, lang):
    amount = f"{cents / 100:.2f}"  # Montenegro's bills are in euros
    return f"{amount.replace('.', ',')} €" if lang == "ru" else f"€{amount}"


def items(n, lang):
    if lang == "ru":
        return f"{n} {ru_plural(n, 'пункт', 'пункта', 'пунктов')}"
    return f"{n} item" if n == 1 else f"{n} items"


TEXT = {
    "en": {
        "untitled": "Checklist",
        "no_items": "No items yet",
        "done": "{} done",
        "spent": "{} spent",
        "open": "Open list",
        "copy": "{} (copy)",
    },
    "ru": {
        "untitled": "Список",
        "no_items": "Пока пусто",
        "done": "выполнено {}",
        "spent": "потрачено {}",
        "open": "Открыть список",
        "copy": "{} (копия)",
    },
}
