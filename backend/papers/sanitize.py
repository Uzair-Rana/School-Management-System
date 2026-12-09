"""Keep only simple formatting in paper text (the Admin's browser renders it): no scripts, no attributes."""
from html import escape
from html.parser import HTMLParser

ALLOWED = {"b", "strong", "i", "em", "u", "sup", "sub", "br", "p", "div", "ul", "ol", "li", "span"}
VOID = {"br"}


class _Cleaner(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "iframe", "object"):
            self.skip += 1
        elif tag in ALLOWED and not self.skip:
            self.out.append(f"<{tag}>")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "iframe", "object"):
            self.skip = max(0, self.skip - 1)
        elif tag in ALLOWED and tag not in VOID and not self.skip:
            self.out.append(f"</{tag}>")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(escape(data, quote=False))


def clean_html(value):
    p = _Cleaner()
    p.feed(str(value or ""))
    p.close()
    return "".join(p.out)[:20000]
