# OIG Deep Dive

[Watch the 3:21 walkthrough](OIG-Deep-Dive.mp4) · [English captions](OIG-Deep-Dive.vtt) · [Transcript](Transcript.md) · [Chapters](Chapters.md)

**Two leads require different evidence.** O06 asks whether repeated dental counts came from services, corrections or a reporting join. O03 asks whether the historical billing account was authorized. Both are open. The public data cannot establish individual services, net payments or intent.

The video follows a local investigator in the working Fraud Buster UI. It combines captured browser interactions with longer holds on the same screens for narration. The replay button repeats a verified event against a disposable case database. The initial source scan runs before recording. The actor takes responsibility for reviewing O03 in that database. No live case, referral, outreach or payment was changed.

## Follow the investigation

| Start | What to inspect |
| --- | --- |
| 0:00 | Verify four HHS releases and the OIG snapshot. A repeated delivery reuses all 11 cases. Check 573 distinct rows, 108,151 lines and the preliminary flag. |
| 0:37 | Open O06 in both roles. Inspect 350 lines and 175 reported beneficiaries in October D0120. Compare 697 peers, a matching-rate control and a smaller panel that also doubled. |
| 1:29 | Preview the unsent request for all 21 O06 rows. Follow original lines through joins, adjustments and settlement. |
| 1:48 | Open O03. Compare status 72, the listing date and the seven preliminary T1019 months. Inspect the worker, account and remittance questions. |
| 2:33 | Apply the narrow filter, restore all leads, open O03 again and take the review. The eligibility question remains open. |

## Reproduce the evidence

Follow the [one-command replay guide](../../oig.md#one-command-historical-acceptance). Use the approved local editions. Raw files, provider keys and protected claim records are excluded from this repository. A live replay requires an authorized local copy of each source.

[Acceptance record](Acceptance.md) · [Sanitized run receipt](receipt.json) · [Media checksums](media.json) · [Protected response guide](../../oig-receipts.md)

Run `python -m fraud_buster.oig.demo` from an installed source checkout to check the packaged media, chapters, caption order and receipt. The [demo tests](../../../../tests/oig/test_oig_demo.py) also inspect the streams when ffprobe is available.
