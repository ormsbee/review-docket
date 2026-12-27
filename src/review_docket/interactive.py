"""Interactives: small pages to click through that Claude writes for a guide, when you ask for one about some lines or a step.

Everything else in a guide is data in a fixed form, which the app draws itself, because this app's pages can type into your
terminals and Claude reads code written by strangers (see guide.py). An interactive cannot be that: it is Claude's own HTML and
script. So it never runs in a page of this app. It is served as a document that may run script and do nothing else, and is shown
in a frame that says so again:

- It has no origin of its own, so the app's pages, cookies, and sockets are another site's to it. It can make no request, open no
  window, submit no form, and take no page anywhere. See HEADERS, and the frame in guide.js.
- A browser has two ways out that no such rule covers. Calls between browsers are taken away in static/interactive.js, before
  what Claude wrote runs, and links to other places are left out of it here. A script can still make a link that has the browser
  connect to a server ahead of time. That could tell someone that you opened it. It has nothing else to tell: what is in it is
  what Claude read of the pull request, and there are none for sensitive ones.
- All that comes out of it is messages to the page around it: how tall it is, that it is still there, and what went wrong in
  its script. The page takes those as a stranger's words: a number within limits, and text.
- In the desktop window it has a process of its own, so that a script that never ends stops nothing but itself. See
  desktop.keep_frames_apart.

A guide's Claude can only read, so the numbers in an interactive are worked out from the code, and the page says so. For real ones
the session goes on in its terminal, where Claude asks before it runs anything. What it writes there is taken into the guide.

One is written in `interactive/` in the folder its session works in, and kept in `interactives/` beside the guide, each named for
the question that asked for it.
"""

from __future__ import annotations

import os
import re
import time
from collections.abc import Iterator
from html import escape
from pathlib import Path

HERE = Path(__file__).parent
MOST_BYTES = 400_000
WRITTEN, KEPT = "interactive", "interactives"
MEASURED = ".measured.html"
QUESTION = re.compile(r"[0-9a-f]{12}")
SETTLED = 1.0                    # seconds since a file was last written, before it is taken to be whole

HEADERS = {
    "Content-Security-Policy": (
        "sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; "
        "base-uri 'none'; form-action 'none'; frame-ancestors 'self'"
    ),
    "Referrer-Policy": "no-referrer",
    "X-DNS-Prefetch-Control": "off",
}
# These say where to connect to, or how to read the page: nothing that one needs, and the first is not kept to the policy.
_NOT_ITS_OWN = re.compile(r"<(?:link|meta|base)\b[^>]*>|\bshadowrootmode\b", re.IGNORECASE)

# ------------------------------------------------------ what Claude is told

RULES = """\
Rules for an interactive:
- It is for one thing. Take a small example, of five to ten parts, and have all of it on show at once. The reader picks a part,
  or changes something, and sees at once what follows from it everywhere else, with a sentence or two that say what and why.
- Do as the code does, with the code's own names. Where the code works something out, have the script work it out in the same
  way from the example, so that it is right whatever the reader picks. Never write such results in by hand.
- {honest}
- The file is a fragment: a <style> if it needs one, the markup, and then one <script> in plain JavaScript. It has no <html>,
  <head>, or <body>. The app puts it in a page with styles of its own.
- It can load nothing and reach nothing: no libraries, fonts, pictures, links, requests, or storage. All it needs is in the file.
- It is at most about 900 pixels wide, and can be as narrow as 400. It is as tall as what is in it, so never size anything by
  the height of the window, and let nothing scroll but a wide table, sideways.
- Take every color from these variables, which go from light to dark with the app: --ink for text, --ink-2 and --ink-3 for
  quieter text, --surface, --rule for borders, --iris for what is picked, --green, --amber, and --red, and --iris-wash,
  --green-wash, --amber-wash, and --red-wash behind them. --mono is the font for code. Text is 14 pixels, and never under 12.
  Buttons, fields, tables, and <code> are styled already, and so is a button with aria-pressed="true".
- Whatever can be clicked is a <button> or a field, so that it works from the keyboard. Nothing shows only on hover.
- Nothing moves until the reader starts it, and nothing runs without end. Put text in with textContent.
- Write plain American English in short sentences, with no emoji. The reader sees none of your material, so give no numbers of
  threads or comments and no hashes of commits.
"""
WORKED_OUT = """You have run nothing. Give no size, time, or count as if it had been measured. Say in it that the example is made up, and what
  you left out."""

ASK = """\
The reader of the guide is at step {n}, "{title}", and asks for an interactive about {what}: a small page to click through, which
the app shows right there.
{lines}
What it is to show:

{question}

Read more of the code first if you need to.{moved}
{outside}
Write it to {file}, and write nothing else.

{rules}
If it would show no more than a few sentences do, do not write it. Answer in words, and say so.

Once it is written, reply with this:
- At most 60 words in one or two short paragraphs, for right over it: what it shows, and what to try in it. Put names of functions
  and files in backticks. Use no headings, lists, or bold.
- One line that begins "Interactive: " and then has a title for it, of at most eight words.
- Last, one line that begins "From: " and says what it rests on, separated by semicolons, each in one of these forms:
  commit <hash>; thread <number>; conversation <number>; description; comment <path>:<line>; code <path>:<line>; inference.
"""

CHANGE = """\
The reader of the guide has the interactive "{title}", which you wrote, and asks for a change to it:

{words}
{behind}
It is in {file} as they have it. Read that first, and more of the code if you need to.{moved}
{outside}
Change that file. Where the change is small, edit it and leave the rest as it is. Write nothing else.

{rules}
Once it is changed, reply as you do when you have written one: at most 60 words for right over it, which say what it shows and what
to try in it now, the line that begins "Interactive: " with its title, and last the line that begins "From: ".
"""
BEHIND = """
The code it is about has changed since you wrote it. Bring it up to date with the code as it is now, as well.
"""
AS_IT_IS_NOW = "Bring it up to date with the code as it is now."

MEASURE = """\
This is about the guide to {ref}. In it I asked you for the interactive "{title}", to show this:

{question}

Make it again with real numbers. The one I have is in {file}, and its numbers are worked out from reading the code. Here you can run
things. So run the pull request's own code on a small example, and put what comes out in place of what was worked out.

- The pull request's code is in {checkout}. Change nothing in it.
- Your own scripts go in {scratch}.
{using}
What you kept to as you wrote it still holds, but for its numbers: give each as it came out, and never round one without saying so.
End the interactive with a line or two that say what you ran, on what example, and at which commit.

Write the new one to {measured}, once and whole, when you have all of it. The guide takes it from there. If the code cannot be run
here, tell me why, and do not write it.
"""


def ask_prompt(about: dict, question: str, *, file: str, moved: str = "", outside: str = "") -> str:
    """What to send Claude for a new one. `about` is guide.asked_about's, and the rest is as for guide.question_prompt."""
    lines = "".join(f"\n    {row[2] if row[2] is not None else row[1]:>5} {row[0]} {row[3]}" for row in about["rows"])
    return ASK.format(
        n=about["n"], title=about["title"], what=f"{about['path']}, {about['words']}" if about["path"] else "the step as a whole",
        lines=lines and lines + "\n", question=question, moved=moved, outside=outside, file=file, rules=RULES.format(honest=WORKED_OUT),
    )


def change_prompt(title: str, words: str, *, file: str, behind: bool = False, moved: str = "", outside: str = "") -> str:
    return CHANGE.format(
        title=title, words=words, behind=BEHIND if behind and words != AS_IT_IS_NOW else "", file=file, moved=moved, outside=outside,
        rules=RULES.format(honest=WORKED_OUT),
    )


def measure_prompt(title: str, question: str, *, ref: str, folder: Path, name: str, checkout: Path, using: str = "") -> str:
    """What to ask in the session's own terminal, for one with real numbers. `using` is what its environments say of themselves."""
    return MEASURE.format(
        title=title, question=question, ref=ref, file=written(folder, name), measured=written(folder, name, measured=True), checkout=checkout,
        scratch=folder / "scratch", using=using and f"\n{using.strip()}\n",
    )


# ------------------------------------------------------------- the files


class Unusable(Exception):
    """There is no interactive to show where there should be one. The message is for the reader."""


def written(folder: Path, name: str, *, measured: bool = False) -> Path:
    """Where Claude writes one, in the folder its session works in."""
    return folder / WRITTEN / f"{name}{MEASURED if measured else '.html'}"


def read(path: Path) -> str:
    try:
        if path.is_symlink() or not path.is_file():
            raise Unusable("Claude wrote no interactive.")
        if path.stat().st_size > MOST_BYTES:
            raise Unusable("What Claude wrote is too large to show.")
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise Unusable("What Claude wrote could not be read.") from error
    if "<" not in text:
        raise Unusable("What Claude wrote is not a page.")
    return text


def put(path: Path, text: str) -> None:
    """Write one out whole, so that nothing ever finds half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    partly = path.with_name(f".{path.name}.partly")
    partly.write_text(text, encoding="utf-8")
    os.replace(partly, path)


def kept_at(folder: Path, name: str) -> Path:
    """Where one is kept, beside the guide in `folder`."""
    if not QUESTION.fullmatch(name):
        raise Unusable("There is no such interactive.")
    return folder / KEPT / f"{name}.html"


def drop(folder: Path, name: str) -> None:
    if QUESTION.fullmatch(name):
        kept_at(folder, name).unlink(missing_ok=True)


def newly_measured(folder: Path) -> Iterator[tuple[str, Path]]:
    """Those with real numbers that Claude has written in a terminal and the guide has yet to take, each with its name."""
    for path in sorted((folder / WRITTEN).glob(f"*{MEASURED}")):
        name = path.name.removesuffix(MEASURED)
        try:
            if QUESTION.fullmatch(name) and path.stat().st_mtime < time.time() - SETTLED:
                yield name, path
        except OSError:
            continue


# -------------------------------------------------------------- the page


def page(title: str, text: str) -> str:
    """The document that one is shown in: the app's styles for it, the script that tells the page around it how it is, and then
    what Claude wrote, as it wrote it but for links to other places."""
    style, script = ((HERE / "static" / name).read_text(encoding="utf-8") for name in ("interactive.css", "interactive.js"))
    return (
        f'<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<title>{escape(title)}</title>\n'
        f"<style>\n{style}</style>\n<script>\n{script}</script>\n</head>\n<body>\n{_NOT_ITS_OWN.sub('', text)}\n</body>\n</html>\n"
    )
