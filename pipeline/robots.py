"""Reads robots.txt the way the standard says (RFC 9309), which Python's own reader does not:
 * the longest matching rule wins, wherever it stands in the file, and Allow wins a tie. Python takes the first match, so
   "Disallow: /" followed by "Allow: /careers" looked like "nothing may be read" (ATB, 2026-12-22);
 * "*" in a rule stands for any characters and "$" for the end of the address. Python ignores both, so it also missed
   some rules that do forbid a page;
 * a group that names our robot replaces the "*" group; groups naming the same robot are read as one.
A rule that forbids a page is always followed. Nothing here fetches anything."""
import re
from urllib.parse import quote, unquote, urlsplit


def _norm(path: str) -> str:
    """The same spelling for the same address: %7E and ~, or a raw and an encoded French letter."""
    parts = re.split(r"(%2[Ff]|%3[Ff]|%2[Aa]|%24)", path)       # an encoded / ? * $ is not the character itself
    return "".join(p.upper() if i % 2 else quote(unquote(p), safe="/?&=*$:@!'()+,;~-._#[]|") for i, p in enumerate(parts))


class Robots:
    def __init__(self, text: str = ""):
        self.groups = {}                       # robot name in lower case -> [(allowed, pattern)]
        self.delays = {}
        names, in_rules = [], False
        for line in text.lstrip("\ufeff").splitlines():
            key, sep, value = line.split("#", 1)[0].partition(":")
            key, value = key.strip().lower(), value.strip()
            if not sep:
                continue
            if key == "user-agent":
                if in_rules:
                    names, in_rules = [], False
                names.append(value.lower())
                self.groups.setdefault(value.lower(), [])
            elif key in ("allow", "disallow"):
                in_rules = True
                if value:                      # an empty Disallow forbids nothing
                    for n in names:
                        self.groups[n].append((key == "allow", _norm(value if value[0] in "/*" else "/" + value)))
            elif key == "crawl-delay":
                in_rules = True
                for n in names:
                    try:
                        self.delays[n] = float(value)
                    except ValueError:
                        pass

    def _name(self, agent: str) -> str:
        return agent.lower() if agent.lower() in self.groups else "*"

    def can_fetch(self, agent: str, url: str) -> bool:
        s = urlsplit(url)
        path = _norm((s.path or "/") + (f"?{s.query}" if s.query else ""))
        if path == "/robots.txt":
            return True
        best = (-1, True)                      # (length of the rule, allowed): no matching rule means allowed
        for allowed, rule in self.groups.get(self._name(agent), []):
            end = rule.endswith("$")
            body = rule[:-1] if end else rule
            pattern = ".*".join(re.escape(p) for p in re.split(r"\*+", body)) + ("$" if end else "")
            if re.match(pattern, path, re.S):
                best = max(best, (len(rule), allowed))
        return best[1]

    def crawl_delay(self, agent: str):
        return self.delays.get(self._name(agent))
