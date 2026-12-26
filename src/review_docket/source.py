"""Source files for a page: what some lines are inside of, and how their code is colored.

A guided tour shows a few lines at a time (see tour.py). `around` says which class and function those are in, by the lines
that begin them, and `paint` colors code much as GitHub does. Both go by the whole file, since a few lines alone cannot
say whether they are in a string. Everything here reads text and never runs any of it: the files are other people's.

Python is read by its own parser. For the rest there is no parser here, only the shape of the text: a line that looks like
the start of a function holds the lines after it that are indented further. That is right for code laid out as people lay
code out, and says nothing for code that is not.
"""

from __future__ import annotations

import ast
import re
import warnings
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path, PurePosixPath

from pygments.lexers import get_lexer_by_name, get_lexer_for_filename
from pygments.token import Token
from pygments.util import ClassNotFound

from .checkout import ask_git

MOST_PAINTED = 1_000_000        # characters of a file, past which its code is left in one color
MOST_AROUND = 4                 # of the lines that begin what others are in, the innermost this many


@lru_cache(maxsize=256)
def text_at(tree: Path, commit: str, path: str) -> str:
    """A file as it was at a commit. Kept, since a commit never changes. Raises CheckoutError if there is none.

    From git and never from the working tree, where a link in place of a file could lead anywhere.
    """
    return ask_git(tree, "cat-file", "blob", f"{commit}:{path}")


def lines_of(text: str) -> list[str]:
    return text.removesuffix("\n").split("\n")


# --------------------------------------------------- what lines are inside of


@dataclass(frozen=True)
class Scope:
    """A class, a function, or something else that holds lines, all numbered from 1."""

    first: int            # its decorators come before the line that names it
    line: int             # the line that names it
    last: int


def around(path: str, text: str, line: int) -> list[int]:
    """The lines that begin what a line is in, outermost first. A line that itself begins something is not in that."""
    held = [scope for scope in scopes(path, text) if scope.line < line <= scope.last]
    return [scope.line for scope in sorted(held, key=lambda scope: (scope.line, -scope.last))][-MOST_AROUND:]


@lru_cache(maxsize=256)
def scopes(path: str, text: str) -> tuple[Scope, ...]:
    """Everything in a file that holds lines and has a name, in order."""
    kind = PurePosixPath(path).suffix.lower()
    if kind in (".py", ".pyi"):
        found = _in_python(text)
        if found is not None:
            return found
    lines = lines_of(text)
    if kind in (".md", ".markdown", ".rst"):
        return tuple(_under_headings(lines, rst=kind == ".rst"))
    found = _by_indentation(lines, kind)
    if kind in (".html", ".htm", ".mako", ".xml", ".underscore"):
        found += _in_templates(lines)
    return tuple(sorted(found, key=lambda scope: (scope.line, -scope.last)))


def _in_python(text: str) -> tuple[Scope, ...] | None:
    """The classes and functions of a Python file, and the settings and lists of one that run over several lines. None if
    this Python cannot read it."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")            # a stray backslash in someone's file is nothing to print
            tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None
    found = []

    def look(node, named: bool) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                found.append(Scope(min([child.lineno, *(each.lineno for each in child.decorator_list)]), child.lineno, child.end_lineno))
                look(child, isinstance(child, ast.ClassDef))
            elif isinstance(child, (ast.Assign, ast.AnnAssign)) and named:
                if child.end_lineno > child.lineno:
                    found.append(Scope(child.lineno, child.lineno, child.end_lineno))
            elif isinstance(child, ast.stmt):
                look(child, named)
            elif isinstance(child, (ast.ExceptHandler, ast.match_case)):
                look(child, named)

    try:
        look(tree, True)
    except RecursionError:
        return None
    return tuple(found)


_NOT_A_NAME = r"(?!(?:if|for|while|switch|catch|return|else|do|with|try|new|throw|await|typeof|and|or|not|elif)\b)"
_BEGINS = re.compile(
    r"(?:export\s+|default\s+|declare\s+|abstract\s+|async\s+|public\s+|private\s+|protected\s+|static\s+|final\s+|pub(?:\([^)]*\))?\s+|unsafe\s+)*"
    r"(?:"
    r"(?:function|class|interface|enum|namespace|module|trait|struct|impl|fn|func|def|sub|object)\b[\s*]*[\w$(<\[]"
    r"|(?:const|let|var)\s+[\w$]+\s*(?::[^=]+)?=\s*(?:async\s*)?(?:function\b|\([^)]*\)\s*(?::[^=]+)?=>|[\w$]+\s*=>|\([^)]*$|\w+\(\s*(?:async\s*)?(?:function\b|\())"
    r"|(?:[\w$.]+\s*[:=]\s*(?:async\s*)?function\b)"
    r"|(?:describe|context|it|test|suite)(?:\.\w+)*\s*\("
    r"|" + _NOT_A_NAME + r"(?:[\w<>\[\],.?&*]+\s+)*(?:get\s+|set\s+|\*\s*)?[\w$#]+\s*\([^;]*\)\s*(?:(?::|->|throws)[^{;]+)?\{\s*$"
    r")"
)
_STYLES = (".css", ".scss", ".less", ".sass")


def _by_indentation(lines: list[str], kind: str) -> list[Scope]:
    """What looks like it begins something, with the lines after it that are indented further, and the bracket that ends it."""
    begins = re.compile(r"[^{}]*\{\s*$|@") if kind in _STYLES else re.compile(r"[\w\"'.-]+:\s*(?:#.*)?$") if kind in (".yml", ".yaml") else _BEGINS
    found: list[Scope] = []
    open_ones: list[tuple[int, int]] = []         # (indentation, line), innermost last
    last = 0                                      # the last line that had anything on it

    def close(depth: int, at: int) -> None:
        while open_ones and open_ones[-1][0] >= depth:
            _, began = open_ones.pop()
            if at > began:
                found.append(Scope(began, began, at))

    for number, raw in enumerate(lines, 1):
        said = raw.strip()
        if not said:
            continue
        line = raw.expandtabs(4)
        depth = len(line) - len(line.lstrip())
        if said[0] in ")]}" or said.startswith(("end", "</")):
            # What closes a bracket belongs to what opened it. One that opens another goes on: ") {" ends a long list of
            # arguments, and the function's body is still to come.
            if not (said[0] == ")" and said.endswith("{")):
                close(depth, number if open_ones and open_ones[-1][0] == depth else last)
        else:
            close(depth, last)
            if begins.match(said):
                open_ones.append((depth, number))
        last = number
    close(0, last)
    return found


_BLOCK = re.compile(
    r"<%(?P<mako>def|block)\b[^>]*\bname=|</%(?P<endmako>def|block)>"
    r"|\{%-?\s*(?P<block>block|macro)\s+\w+|\{%-?\s*end(?P<endblock>block|macro)\b"
)


def _in_templates(lines: list[str]) -> list[Scope]:
    """The named blocks of a Mako, Django, or Jinja template."""
    found: list[Scope] = []
    open_ones: list[tuple[str, int]] = []
    for number, line in enumerate(lines, 1):
        for match in _BLOCK.finditer(line):
            if begun := match["mako"] or match["block"]:
                open_ones.append((begun, number))
            elif open_ones and open_ones[-1][0] == (match["endmako"] or match["endblock"]):
                began = open_ones.pop()[1]
                if number > began:
                    found.append(Scope(began, began, number))
    return found


def _under_headings(lines: list[str], *, rst: bool) -> list[Scope]:
    """The sections of a document, by their headings."""
    found: list[Scope] = []
    open_ones: list[tuple[int, int]] = []
    levels: list[str] = []                       # the characters reStructuredText headings are underlined with, as they come
    fenced = False
    for number, line in enumerate(lines, 1):
        level = 0
        if rst:
            under = lines[number].strip() if number < len(lines) else ""
            if line.strip() and not line[0].isspace() and re.fullmatch(r"([=\-~^\"'`#*+.:_])\1{2,}", under) and len(under) >= len(line.strip()):
                if under[0] not in levels:
                    levels.append(under[0])
                level = levels.index(under[0]) + 1
        else:
            fenced ^= line.lstrip().startswith(("```", "~~~"))
            match = None if fenced else re.match(r"(#{1,6})\s+\S", line)
            level = len(match[1]) if match else 0
        if level:
            while open_ones and open_ones[-1][0] >= level:
                began = open_ones.pop()[1]
                found.append(Scope(began, began, number - 1))
            open_ones.append((level, number))
    found += [Scope(began, began, len(lines)) for _, began in open_ones]
    return sorted(found, key=lambda scope: (scope.line, -scope.last))


# --------------------------------------------------------- the colors of code

# What each kind of thing in code is called in the stylesheet, which has a color for each. The first that a token is a
# kind of is the one. GitHub goes by the same few, and gives a name its color by how it is used: see _by_use.
COLORS = (
    (Token.Comment.Preproc, "k"), (Token.Comment.PreprocFile, "s"), (Token.Comment, "c"),
    (Token.Keyword.Constant, "n"), (Token.Keyword.Type, "t"), (Token.Keyword, "k"), (Token.Operator.Word, "k"),
    (Token.Literal.String.Interpol, ""), (Token.Literal.String.Affix, "k"), (Token.Literal.String, "s"), (Token.Literal, "n"),
    (Token.Name.Function, "f"), (Token.Name.Class, "t"), (Token.Name.Exception, "t"), (Token.Name.Decorator, "f"),
    (Token.Name.Tag, "g"), (Token.Name.Attribute, "n"), (Token.Name.Constant, "n"), (Token.Name.Builtin.Pseudo, ""),
    (Token.Name.Builtin, "f"), (Token.Name, "?"),
    (Token.Generic.Heading, "n"), (Token.Generic.Subheading, "n"),
)
Painted = tuple[tuple[str, str], ...]          # a line of code in pieces, each with the name of its color, "" for none


@lru_cache(maxsize=64)
def paint(path: str, text: str) -> tuple[Painted, ...]:
    """A file's lines, each in pieces with a color. What cannot be colored comes back whole, and nothing of it is lost."""
    lines = lines_of(text)
    plain = tuple((("", line),) if line else () for line in lines)
    lexer = _lexer(path, text) if len(text) <= MOST_PAINTED else None
    if lexer is None:
        return plain
    painted: list[list[tuple[str, str]]] = [[]]
    try:
        for color, piece in _by_use(lexer.get_tokens_unprocessed(text)):
            for index, part in enumerate(piece.split("\n")):
                if index:
                    painted.append([])
                if part:
                    if painted[-1] and painted[-1][-1][0] == color:
                        painted[-1][-1] = (color, painted[-1][-1][1] + part)
                    else:
                        painted[-1].append((color, part))
    except Exception:  # noqa: BLE001 - a lexer that trips over someone's file costs its colors, and not the page
        return plain
    return tuple(
        tuple(painted[index]) if index < len(painted) and "".join(part for _, part in painted[index]) == line else plain[index]
        for index, line in enumerate(lines)
    )


def _by_use(tokens):
    """Tokens with the names of their colors. A plain name has the color of what it is used as: a call, something of an
    object's, a constant, or a class. Pygments calls nearly every name just that, and GitHub tells them apart."""
    kept = [(_color(kind), said) for _, kind, said in tokens if said]
    before = ""                                   # the last thing said that was not space, a comment, or a string
    for index, (color, said) in enumerate(kept):
        if color == "?":
            after = next((each for _, each in kept[index + 1: index + 4] if each.strip()), "").lstrip()
            if after.startswith("("):
                color = "t" if _is_class(said) else "f"
            elif said.isupper() and len(said) > 1:
                color = "n"
            elif _is_class(said):
                color = "t"
            else:
                color = "n" if before.endswith(".") else ""
        if said.strip():
            before = "" if color in ("c", "s") else said.rstrip()
        yield color, said


def _is_class(name: str) -> bool:
    return name[:1].isupper() and not name.isupper()


def _color(kind) -> str:
    return next((color for each, color in COLORS if kind in each), "")


def _lexer(path: str, text: str):
    name = PurePosixPath(path).name.lower()
    try:
        if name.endswith((".html", ".htm", ".mako", ".underscore")):
            # A template's name does not say what it is written in, and its contents do.
            within = "mako" if re.search(r"<%[!@\w ]|</%|^\s*%\s*(?:if|for|end)", text, re.M) else "django" if re.search(r"\{%|\{\{", text) else ""
            return get_lexer_by_name(f"html+{within}" if within else "html")
        return get_lexer_for_filename(name)
    except ClassNotFound:
        return None
