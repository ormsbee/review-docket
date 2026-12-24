# Dictionaries

What the desktop window checks your spelling against as you type in its pages: a list of
words in the form that Chromium, and so Qt's web view, reads. PySide6 comes with none. The
files are copied unchanged from [Chromium's dictionaries](https://chromium.googlesource.com/chromium/deps/hunspell_dictionaries),
and renamed: Qt knows a dictionary by its file's name.

| File | From | Git's ID for it |
| --- | --- | --- |
| `en-US.bdic` | `en-US-10-2.bdic` | `fb4bae636596` |
| `LICENSE-en-US.txt` | `README_en_US.txt` | `4585c30cedd1` |

Words you add yourself are not kept here: see `spelling.py`.

The words come from [SCOWL](http://wordlist.aspell.net), whose license asks that its notice
go with them: it is in `LICENSE-en-US.txt`, under "Copyright, Sources, and Credits".

To update: download the newest `en-US-*.bdic` and `README_en_US.txt` from there, and check
each against the ID its listing gives with `git hash-object`.
