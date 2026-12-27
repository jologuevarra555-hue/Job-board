"""HTML -> plain text with one line per block or line break. Standard library only."""
import re
from html.parser import HTMLParser

from . import injection

# EGADZ: "F\u200dull Time Receptionist" cannot be found by "full time"
INVISIBLE = re.compile("[\u00ad\u200b-\u200d\u2060\ufeff]")


class _Text(HTMLParser):
    BLOCK = {"br", "p", "li", "div", "h1", "h2", "h3", "h4", "tr", "ul", "ol", "table"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        if tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.skip:
            self.skip -= 1
        if tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    p = _Text()
    p.feed(html or "")
    text = "".join(p.parts).replace("\xa0", " ").replace("​", "")
    lines = [" ".join(l.split()) for l in text.splitlines()]
    mark = injection.hidden_orders(html)         # such a job is withheld when it is saved (injection.clean)
    return "\n".join([*(l for l in lines if l), *([mark] if mark else [])])
