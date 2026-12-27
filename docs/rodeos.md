---
title: "What to try when a parish record cannot be read"
description: "Ways around a restricted, missing or undigitised book: what each other source gives, what it never gives, and the steps to repeat the search."
---

# Rodeos: ways round a record you cannot read

When the book that would prove a person is restricted, missing or not digitised, the fact can still be bounded from other sources. Each row of this table is one way round that worked: what it gives, what it never gives, and the pattern to repeat it. None of these replaces the act: everything here is a lead (`indicio`) until an act is read.

| Source | What it gives | What it never gives | Pattern | State |
|---|---|---|---|---|
| AGRM, Catastro de Ensenada 3851 Beniel (1757) | Head of family and quota | The parents | `https://archivoconsulta.carm.es/ArchiDocWeb/pages/tiles/imagenes2/FINAL/VOLHACIENDA_3851///HACIENDA_3851_NNNN.jpg` with NNNN from 0001 to 0064; curl with a 4 s pause; the alphabetical index is images 0005-0013 | Open |
| AGRM 3937 and 3883 | — | — | Not digitised: the image URL answers 404 | Closed |
| AGRM, vecindario de la huerta 3908/3909 (1771) | Age, status, trade, children | The parents | Read in full on 2026-12-05 (direct curl): the index is images 0003-0004; Santomera (partido 20) cover fol. 186 = image 0435, repartimiento fols. 186-197 = images 0435-0458; El Raal (partido 22) fols. 205-211 = images 0475-0488. Beniel is not in the 3909 index | Open |
| FamilySearch, a parish collection with parent search | Children of one couple | The act, when the book is restricted | Search by parents (`q.fatherGivenName`, etc.); coverage ends around 1900 | Open |
| FamilySearch, full-text search | Paternal grandparents named in a baptism | The closed books | Search "abuelos paternos X y Y" in baptisms of open books (invented example: Ana García, Pueblo Nuevo 1783, ark 3:1:XXXX-XXXX-XXX) | Open |
| The weddings of the children | Grandparents named | Exact dates | The marriages of the children of a couple, each naming the grandparents | Closed (exhausted) |
| Margins in French registers (iipsrv viewers) | Surnames per view | The full act | Pull views at 1100 px, crop 13% off each side, mount 7 views per sheet, read the surnames, re-pull the good ones at 2200 px | Open |
| The typed index of the restricted book itself | Folio and act number without opening the book | The act's content | Many restricted books have a typed index of names and folios at the front or back, itself open. A name missing from the index is a negative for the index only: record it as an index search and leave the book unresolved until the acts are read ([negative](negative.md)) | Open |

## AD37: images without the viewer

AD37 images download with curl, no viewer and no lease, in two steps with a 3 s pause between requests:

1. `https://archives.touraine.fr/visualizer/api?arkName=<ark>&start=0&end=<N>&group=0` gives the list of UUIDs. N is the last image index, counted from 0; the API refuses a whole request whose N is past the end of the register, even when the earlier indices in it exist. Ask in batches of 100. When a batch is refused, bisect its `end` (keep `start`) until you find the largest N the API accepts: that is the last valid index, and the request from `start` to it gives the rest of the register. `gwt-fetch touraine` does this by itself.
2. `https://archives.touraine.fr/images/<uuid>.jpg` gives each image.

The server wants a browser `User-Agent` (starting with `Mozilla/5.0`; no `Referer` needed, checked): `gwt-fetch touraine` sends it and pauses by itself, so prefer it to hand curl.

Before bisecting, look at the book's structure: in 6NUM7/281/005 the baptisms run forwards (views 1-281) and the marriages backwards (views ~283-323). In the AD37 books examined, the margins carry no surnames before about 1690.

## Discarded

- Cemeteries (Find a Grave and similar): of no value for Beniel.
