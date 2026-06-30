import email.utils
import html
import re


def header_list_to_dict(headers):
    result = {}

    for h in headers or []:
        name = h.get("name", "")
        value = h.get("value", "")

        if name:
            result[name] = value
            result[name.lower()] = value

    return result


def parse_sender(value):
    if not value:
        return None, None

    name, addr = email.utils.parseaddr(value)
    return name or None, addr or None


def clean_snippet(snippet):
    if not snippet:
        return ""

    s = html.unescape(snippet)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:500]
