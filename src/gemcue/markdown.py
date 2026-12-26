from html.parser import HTMLParser
import re

INLINE = {"strong": "**", "b": "**", "em": "*", "i": "*", "del": "~~", "s": "~~"}


class _MD(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.lists, self.href = [], [], []
        self.pre = self.quote = 0
        self.row = self.cell = None
        self.rows = 0

    def put(self, s):
        (self.cell if self.cell is not None else self.out).append(s)

    def block(self):
        if self.cell is None and self.out and not self.out[-1].endswith(("\n\n", "\0")):
            self.out.append("\n\n" if not self.lists else "\n" + "  " * len(self.lists))

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in INLINE:
            self.put(INLINE[tag])
        elif re.fullmatch(r"h[1-6]", tag):
            self.block()
            self.put("#" * int(tag[1]) + " ")
        elif tag == "p":
            self.block()
        elif tag == "br":
            self.put("<br>" if self.cell is not None else "\n")
        elif tag == "hr":
            self.block()
            self.put("---")
        elif tag == "blockquote":
            self.block()
            self.put("\1")
        elif tag in ("ul", "ol"):
            if not self.lists:
                self.block()
            self.lists.append([tag, int(a.get("start") or 1)])
        elif tag == "li" and self.lists:
            kind = self.lists[-1]
            mark = "- " if kind[0] == "ul" else f"{kind[1]}. "
            kind[1] += 1
            if self.out and not self.out[-1].endswith("\n\n"):
                self.put("\n")
            indent = sum(2 if k == "ul" else 3 for k, _ in self.lists[:-1])
            self.put(" " * indent + mark + "\0")
        elif tag == "pre":
            self.block()
            self.pre = 1
            self.put("```\2\n")
        elif tag == "code":
            if self.pre:
                lang = re.search(r"language-([\w+#-]+)", a.get("class") or "")
                self.out[-1] = "```" + (lang[1] if lang else "") + "\n"
            else:
                self.put("`")
        elif tag == "a":
            self.href.append(a.get("href") or "")
            self.put("[")
        elif tag == "img":
            self.put(f"![{a.get('alt') or ''}]({a.get('src') or ''})")
        elif tag == "table":
            self.block()
            self.rows = 0
        elif tag == "tr":
            self.row = []
        elif tag in ("td", "th"):
            self.cell = []

    def handle_endtag(self, tag):
        if tag in INLINE:
            self.put(INLINE[tag])
        elif tag == "code" and not self.pre:
            self.put("`")
        elif tag == "pre":
            if not self.out[-1].endswith("\n"):
                self.put("\n")
            self.put("```")
            self.pre = 0
        elif tag == "a" and self.href:
            self.put(f"]({self.href.pop()})")
        elif tag == "blockquote":
            self.put("\3")
        elif tag in ("ul", "ol") and self.lists:
            self.lists.pop()
        elif tag in ("td", "th") and self.cell is not None:
            self.row.append("".join(self.cell).strip().replace("|", "\\|").replace("\n", "<br>"))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            self.put(("\n" if self.rows else "") + "| " + " | ".join(self.row) + " |")
            if not self.rows:
                self.put("\n|" + " --- |" * len(self.row))
            self.rows += 1
            self.row = None

    def handle_data(self, d):
        if self.pre or d.strip() or (d and "\n" not in d):
            self.put(d)


def from_html(html: str) -> str:
    p = _MD()
    p.feed(html)
    p.close()
    s = "".join(p.out).replace("\0", "").replace("\2", "")
    s = re.sub("\x01" + r"\s*(.*?)\s*" + "\x03", lambda m: "\n".join("> " + x if x else ">" for x in m[1].split("\n")), s, flags=re.S)
    return re.sub(r"\n{3,}", "\n\n", s).strip()
