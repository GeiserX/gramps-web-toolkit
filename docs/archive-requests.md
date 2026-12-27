---
title: "How to write record requests to archives and parishes"
description: "Draft clear requests to archives, civil registries and parishes: dates, spellings, citations, one request per institution, and a sending routine."
---

# Archive requests

A drafting method for requests to archives, civil registries and parishes. These
are research habits, not legal rules or evidence that an office holds a record.
All examples below are invented. This page sends nothing and grants no permission
to disclose personal information or contact an institution.

## Read before editing

Open the current draft and the existing conversation before changing either.
Read the full draft again after editing, not only the changed sentence. Preserve
answered questions and any narrower limits the requester set. Check whether a
reply or a request has already been sent before preparing another one: `gwt-mailcheck check` does it from the exported sent mail (see [gwt-ledger](ledger.md)).

## Keep dates and spellings visible

When an examined original act and another source give different dates for the
same event, lead with the date read from the act and retain the other as a sourced
variant in parentheses. Do not silently correct either source. If the act's date
is uncertain, say so; a baptism date is not a birth date, and a same-name act is
not automatically the right person's act. Identify the event and source for each
date before calling them discrepant.

Invented example: "Birth on 14 May 1842 according to the examined act (16 May 1842
in the supplied index)." This is a drafting order, not a rule that every act is
correct or that two records identify the same person.

Include both documented surname spellings in the same request. For example,
"Alfa / Alpha; Delta / Deltta" retains two independent spelling variants without
splitting the work into duplicate requests. Label an unverified spelling as a
search hypothesis, not as an established alias or identity.

## Check that the citation can exist

Compare the cited book's documented year range with the requested event date.
If an index points to Book X but its range excludes the date, preserve the index
clue and flag the mismatch. Do not present the impossible combination as an exact
citation, and do not silently move the event to another volume.

Invented wording: "The index points to Book X, whose stated range is 1830-1840,
while the indexed date is 1842. Possibly in Book X or the next book; please check
the volume and reference." The next book is a possibility, not a confirmed
holding. If its existence or range is unknown, leave that unknown. A folio/page
reference is also not a viewer image number; see [gwt-fetch](fetch.md).

## One request per institution

Use one numbered email for each institution, in its existing thread when there
is one. Re-check the actual recipient and thread before any send. Do not combine
different institutions in To or CC, disclose another office's correspondence, or
start a new thread merely because a draft was revised. A new thread may be needed
if the office explicitly requires it; check that instruction rather than guessing.

Within each institution's request:

1. Put direct-line records first. Within that group, list exact sourced citations
   before open searches. Keep each item numbered and state what is known versus
   what needs a search.
2. Put collateral or other optional records after the direct-line requests, under
   "Additionally, if possible". Within this group, again place exact citations
   before open searches. Do not describe optional work as already agreed.

For a population register or household census sheet, request the complete sheet,
not only a cropped name or row. This is a request, not a claim of access: an office
may restrict or redact information. Seek the relevant page reference and context
without asking for unrelated personal information or assuming permission to share
living people's data.

## Synthetic request outline

> Reply in the verified existing thread for Institution A.
>
> 1. Direct-line birth: [examined act date] ([other date and source] as a variant).
>    Spellings: Alfa / Alpha. Exact reference: [verified book, folio and source].
> 2. Direct-line marriage: an open search within [explicit period and place].
>    Spellings: Delta / Deltta. This is a search hypothesis, not a found act.
> 3. Additionally, if possible: [collateral record with exact citation].
> 4. Additionally, if possible: [bounded open search for another record].
> 5. For the cited household entry, please provide the complete sheet, subject
>    to the office's access and redaction rules.

Replace placeholders only with checked information. Do not send the outline or
invent missing references. A favorable notification is not the certificate:
keep the decision, actual document receipt and any explicitly sourced appeal
instructions separate. Do not invent a deadline, fee, delivery channel or right
of access. Obtain the required approval for recipients and final words before
sending, and approval for any cost before committing to paid work.

## Sending routine

Every email to an archive, parish or registry follows the same six steps. The tools only check, prepare and list;
they never open a mailbox or a sheet and never send. Export the sent mail and the sheet, and pass the files
(see [gwt-ledger](ledger.md), "Before sending: gwt-mailcheck").

1. **Write.** `gwt-mailcheck render TEMPLATE --set ...` from a template, or your own words. A letter names only
   people who have died, and never living people's data.
2. **Check.** `gwt-mailcheck row --to ADDR --subject S --sent SENT...` before sending. Exit 1 means the same mail
   was already sent: reply in that thread instead, or wait. Mail to the same address on another subject is listed:
   read it first. Add `--topic LABEL` (and `--ref` when the archive gave a reference): mail to the same address on the
   same topic is refused too, even with another subject; under another address of the same domain the same topic only
   warns (`topic?`, one domain may group several archives) and the same reference still refuses.
3. **Send** by the owner's rules for approval, recipients and cost. Nothing here replaces them.
4. **Record.** Add the row `row` printed to the sent-mail sheet, with the message id. Its follow-up date is 10 days
   later unless `--days` says otherwise. Add a `hilo` (`thread`) column with the thread id when you have it: it
   tells a reminder from a second request in step 6.
5. **Chase.** First run `replies` (step 6) and fill `respuesta` in the sheet: `due` sees a reply only when the
   sheet records it. Then `gwt-mailcheck due --sent SHEET` lists follow-ups that have come and have no reply (`--group` puts them under each archive; `--all --ics` writes every pending follow-up as a calendar file to import). Chase in the same
   thread, and set a new follow-up date.
6. **Close.** `gwt-mailcheck replies --sent SHEET --inbox INBOX` lists sent mail that already has an answer. Read
   the answer, then fill `respuesta`. A reply is not the certificate: keep the decision and the document receipt
   separate, as above.

A received mail that fits several requests is not given to any of them. `replies` prints one line for each candidate:
`ambiguous`, the sent id, recipient, subject, date and id of the received mail, and the day the candidate was sent.
Read the mail and fill `respuesta` only for the request it answers. The others stay in `due`.

```text
ambiguous   s1   archivo@example.org   Solicitud   2026-12-08   r1   2026-12-01
ambiguous   s2   archivo@example.org   Solicitud   2026-12-08   r1   2026-12-04
```

- A request and its reminders in one thread count as one request, so the answer is listed for each of those rows. They
  must repeat the subject, the topic or the reference, and must not carry two different topics or references.
- A different subject in the same thread, with no shared topic or reference, may be a second request: `ambiguous`.
- The thread decides before the subject when a sent row has the incoming thread, even if that row was sent after the
  mail: requests recorded in other threads are excluded, while a request with the same subject and no recorded thread
  still competes. When no sent row has the incoming thread, `replies` falls back to matching by sender and subject
  across recorded threads as well.
- The copy of a sent mail in the inbox export answers no request, not even another one in the same thread. It has the
  `id` of a sent row and comes from that row's `cuenta` (`account`). Keep that column filled: without it, a copy is
  recognised only when its sender is not the recipient, its subject has no added `Re:` and the two dates agree.
- An answer from before the sending never counts. With two plain dates, an answer from the sending day counts. Two
  times that have an offset are compared to the minute, second or fraction of a second that both have, and an equal
  time counts. If a time has no offset, or only one of
  the dates has a time, an answer dated one day before the sending still counts, because the time zones may differ.
- A request that already has a `respuesta` can still be a candidate, because the mail may be the answer it had. When every
  candidate has one, nothing is printed.
