# gwt-fulltext

A FamilySearch film can be searched by words, not only read image by image. This page records the method and a helper that builds the addresses and checks a saved transcript. The helper never touches the network and never carries a session.

## The method (reported by a research agent; check it on the live page each time)

1. Find the film's DGS number: nine digits, leading zeros kept, as a string.
2. Open, in the browser tab where the user is already signed in, an address of the form
   `https://www.familysearch.org/en/search/full-text/results?q.groupName=<DGS>&q.text=<phrase>`.
   `gwt-fulltext url` writes it for you.
3. The results list images with a snippet. Open one: the viewer has a TRANSCRIPT button that gives the machine reading of that whole image.
4. Vary the phrase: the surname and its spellings, "hijo de <father> <surname>", a first name next to a surname, a phrase every act of the type shares ("por nombre <first name>").
5. Treat the transcript as a finder, not as a reading. It confuses letters ("Dobas" for "Dobar", "Alomo" for "Alonso"). A fact needs the image, read with zoom, the margin and the signature.

A film that is restricted stays restricted: the full-text search does not open it.

## `gwt-fulltext url`

```
gwt-fulltext url --group 000000042 --text "por nombre Ana" --variants Dobar
```

One address per line: each `--text`, then one for each spelling variant of the surname (the name as written, then a b/v, r/s, z/c, y/i or ll/y change). The group must be nine digits; anything else is refused instead of being padded.

## `gwt-fulltext variants`

`gwt-fulltext variants Dobar` lists the spellings on its own.

## `gwt-fulltext scan`

Save the text of an image's TRANSCRIPT to a file, then:

```
gwt-fulltext scan transcript.txt --name Dobar --name Marlén
```

Each line of output is: line number, `exact` or `check on the image`, the word, the name it matched, the line. A word close to a name (default similarity 0.75, change with `--cutoff`) is a doubtful reading, not a finding. Exit 1 when nothing matched.

Nothing is fetched, nothing is written to Gramps, and the tests use invented names and numbers only.
