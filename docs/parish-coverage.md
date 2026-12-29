---
title: "Parish coverage without opening the FamilySearch catalogue"
description: "Which books a parish has filmed, which years they cover and which are open or restricted, from open sources, with no browser and no account."
---

# Parish coverage without opening the FamilySearch catalogue

**What it is for.** Before spending a browser session on a parish, know which books are filmed, which years they
cover, and which of them are open and which are restricted. Three open sources settle it, with no browser and no
account, and the answer goes on the parish card before any lane opens a book.

## The three sources, in this order

1. **A collection page on werelate**, copied from the Family History Library Catalog. Search
   `werelate "<parish> registros parroquiales"`. The page gives the author, the **filmed year range** and the **list
   of film numbers** with their items. That is the proof of what exists.
   Invented example: "Iglesia Católica. San Pedro de Villazul. Registros Parroquiales, 1800-1900", films 1000001,
   1000002 items 1-2, 1000003 and 1000004 items 1-6.
2. **FamilySearch community threads** (`community.familysearch.org`). They carry the access status, which the
   collection page does not say: which books answer "Image Restricted" and which can be seen. Search
   `community.familysearch.org "<parish>" Image Restricted`, or the name of the collection.
3. **The toolkit's own book sheets**, for the routes already calibrated, and so that two routes of the same book are
   not taken for two books.

## What goes on the card, always

- The parish and the municipality, and the collection with its `collectionId`.
- The **filmed range**. If it starts in 1800, everything before that is **not** in FamilySearch and belongs to the
  diocesan archive: write it down, because it changes the strategy for that end of the pedigree.
- The **open books**, with their years.
- The **restricted books**, with their years, indices included.
- The films and their items.
- The day it was checked, and against which source.

## A worked example (invented)

- Filmed **1800-1900**; collection of the diocese of Cartagena, `collectionId 0000000`.
- **Open:** baptisms 1800-1880; burials 1880-1900.
- **Restricted:** marriages 1850-1900; the marriage indices; burials 1860-1880 and their indices; baptisms
  1880-1900.
- **What follows:** a baptism of 1810-1830 falls in an open book, so that end of the pedigree can be worked with no
  permission and no request. And there are two routes to the same book: the catalogue DGS 1000000 (2,228 images, no
  index) and the image-indexed collection (group 3:1:9X00-YMDS-Z4). Two routes, one original: they are not two
  sources.

## When this method is not enough

- If werelate has no page for the parish (it happens: some collections have none), there is no shortcut, and the
  FamilySearch catalogue is needed, which means a browser.
- If the parish has several churches today, look the page up by its probable old name, not by the municipality.
- And nothing is ever certified with this. It decides **where** to look, never proves a kinship.

## Where it fits

The queue of folios ready to open takes a book's parish and years from its title page (`gwt-sweep portada`), and
`gwt-book-queue --portadas` holds a book back when the page was never read. This page is the step before that: which
books exist at all, which are open, and which end of the pedigree they can serve.
