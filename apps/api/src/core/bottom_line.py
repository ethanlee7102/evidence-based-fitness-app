"""Split an answer into its "Bottom line" summary and the details that follow.

The writer is asked to open with `**Bottom line:**` and 2-3 sentences in one paragraph,
then a blank line, then the details. The split tolerates small format drift: no bold, other
casing, a heading label, extra whitespace, Windows line endings, and a summary that ends at
a single newline before a heading or list instead of a blank line. An answer without the
label, or whose "summary" runs past MAX_BOTTOM_LINE_CHARS, has no bottom line: callers show
the whole answer. `split_bottom_line` (whole answer) and `BottomLineStreamSplitter` (while
streaming) apply the same rules and always agree.
"""

import re
from dataclasses import dataclass

# A label at the very start: "**Bottom line:**", "**Bottom line**:", "Bottom line:",
# "**BOTTOM LINE:**", "## Bottom line:" (colon forms), or "## Bottom line" / "**Bottom line**"
# alone on their line. Prose that merely starts with the words ("Bottom lines of evidence…",
# "Bottom line is…", "**Bottom line** is that…") is not a label.
_LABEL = re.compile(
    r"\A\s*(?:"
    r"(?:\#{1,6}\s*)?\**\s*bottom\s+line\s*\**\s*:\s*\**"  # with a colon
    r"|(?:\#{1,6}|\*\*)[ \t]*\**[ \t]*bottom\s+line[ \t]*\**[ \t]*(?=\n)"  # alone on its line
    r")\s*",
    re.IGNORECASE,
)
# Where the summary paragraph ends: a blank line (any non-newline whitespace on it), or a
# newline followed by the start of a markdown block (heading, list item, quote).
_PARAGRAPH_END = re.compile(
    r"\n[^\S\n]*\n|\n(?=[^\S\n]*(?:\#{1,6}\s|[-*+]\s|>|\d+[.)]\s))"
)
# A "summary" longer than this is not one (the writer ignored the format): no split.
MAX_BOTTOM_LINE_CHARS = 1200
# The longest label form is ~22 chars: a stream start this long (ignoring whitespace) that
# doesn't match the label has none.
_LABEL_DECISION_CHARS = 32


@dataclass
class SplitAnswer:
    bottom_line: str | None  # None: no bottom line, show the whole answer
    details: str


def _normalize(text: str) -> str:
    return text.replace("\r", "")


def split_bottom_line(answer: str) -> SplitAnswer:
    text = _normalize(answer)
    m = _LABEL.match(text)
    if not m:
        return SplitAnswer(None, text.strip())
    rest = text[m.end():]
    end = _PARAGRAPH_END.search(rest)
    head, tail = (rest[:end.start()], rest[end.end():]) if end else (rest, "")
    head = head.strip()
    if not head or len(head) > MAX_BOTTOM_LINE_CHARS:
        return SplitAnswer(None, text.strip())
    return SplitAnswer(head, tail.strip())


class BottomLineStreamSplitter:
    """Split a streamed answer as it arrives, consistently with `split_bottom_line`.

    `feed(text)` and `finish()` return events: ("bottom_line", paragraph) once, when the
    bottom-line paragraph is complete, and ("data", text) for everything else (the details,
    or the whole answer when it has no bottom line). The start of the stream is held back
    until the label is confirmed or ruled out, and the bottom line until its paragraph ends.
    `flush()` releases anything held back as plain data (on an error mid-stream).
    """

    def __init__(self) -> None:
        self._buffer = ""
        self._state = "start"  # start -> bottom_line -> details | start -> details

    def feed(self, text: str) -> list[tuple[str, str]]:
        text = _normalize(text)
        if self._state == "details":
            return [("data", text)] if text else []
        self._buffer += text
        m = _LABEL.match(self._buffer)
        if self._state == "start":
            if m and m.end() < len(self._buffer):  # label confirmed: text follows it
                self._state = "bottom_line"
            elif not m and len(self._buffer.lstrip()) >= _LABEL_DECISION_CHARS:
                return self.flush()
            else:
                return []
        rest = self._buffer[m.end():]
        end = _PARAGRAPH_END.search(rest)
        if not end:
            if len(rest.strip()) > MAX_BOTTOM_LINE_CHARS:
                return self.flush()  # too long to be a summary
            return []
        head = rest[:end.start()].strip()
        if not head:  # cannot happen: _LABEL consumed the whitespace before the summary
            return []
        if len(head) > MAX_BOTTOM_LINE_CHARS:
            return self.flush()
        tail = rest[end.end():].lstrip()
        self._state, self._buffer = "details", ""
        return [("bottom_line", head)] + ([("data", tail)] if tail else [])

    def finish(self) -> list[tuple[str, str]]:
        if self._state == "details" or not self._buffer:
            return []
        split = split_bottom_line(self._buffer)
        self._state, self._buffer = "details", ""
        events = []
        if split.bottom_line:
            events.append(("bottom_line", split.bottom_line))
        if split.details:
            events.append(("data", split.details))
        return events

    def flush(self) -> list[tuple[str, str]]:
        text, self._buffer, self._state = self._buffer, "", "details"
        return [("data", text)] if text else []
