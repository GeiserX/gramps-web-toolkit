---
description: Put the tools in a reader session and see whether there is a newer version.
title: "Install the toolkit for reader sessions"
---

# Install for readers

A reader session needs the tools on its PATH before it starts reading. Without them a reader rebuilds by hand what `gwt-film` and `gwt-fulltext` already do.

## Install once

Python 3.11 or newer, git and pipx:

```sh
git clone https://github.com/HALCONDEORO/gramps-web-toolkit
pipx install --editable ./gramps-web-toolkit
gwt
```

The last command lists the tools.

## Start of each shift

```sh
gwt brief --fetch
```

It says whether there is a newer version and prints what the field taught about each tool. When it says the copy is behind:

```sh
git -C gramps-web-toolkit pull --ff-only
```
