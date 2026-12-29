Adds `gwt-sweep portada --book B --place PARISH --from YEAR --to YEAR`: a sweep no longer starts on a catalogue label, `start` refuses a book whose title page has not been recorded and says which command records it. The parish and the years are the ones the page itself says, on one line, with the years in order.

Breaking for a sweep already started: a book in a state file written before this change has no title page recorded, so `start` on it is refused (exit 1) until someone reads the page and runs `gwt-sweep portada` for that book.
