# OIG Deep Dive transcript

This walkthrough uses masked captures from the historical HHS and OIG replay. The two cases remain open. Public aggregates cannot establish who delivered a service, whether payment settled, or whether fraud occurred.

## 00:00:00 · One verified release

Can a billing pattern point us to the right records, even when the explanation might be a reporting error? Here’s a historical replay in Fraud Buster. One release event starts the checks. The worker verifies four public HHS files and the exclusion snapshot. Deliver that release again, and the same cases come back.

## 00:00:19 · Read the worklist

The queue has eleven masked leads. Together they cover 573 original procedure rows and 108,151 published lines. A row can match two provider roles. It still counts once. The 2024 flag warns us that those numbers can change.

## 00:00:37 · Follow the dental lead

Open O06. The billing and servicing fields carry the same identifier. Across September and October 2018, the dental panel has fourteen codes and twenty-one rows. Sixteen rows have exactly twice as many lines as reported beneficiaries.

## 00:00:54 · Inspect one row

Look at D0120 in October. There are 350 lines for 175 beneficiaries. That ratio is exact. We still can’t tell whether any particular person received two services or whether a payer paid twice.

## 00:01:09 · Challenge the pattern

Among 697 matched peers, the largest count of exact doubles was two. One peer matched all fourteen October rates per line. For the ten codes that doubled here, that peer averaged one line per beneficiary. Yet a smaller panel also doubled in the same period. A common reporting problem deserves a check.

## 00:01:29 · Trace original lines

Open the unsent draft for all twenty-one rows. Ask for original lines, authorized member tokens, dates, sites, units and modifiers. Follow claim versions through corrections, reversals and settlement. If a single service appears twice only after a data join, fix the reporting process.

## 00:01:48 · Check dated eligibility

Now open O03. The exclusion and status 72 begin on June twentieth, 2017. Both may reflect one administrative update. From May through November 2024, seven T1019 rows report 3,348 lines. Every servicing field is blank. Use looks ordinary. The median is about 29 lines per beneficiary, compared with 30 among 114 comparable billers.

## 00:02:17 · Verify the account

This time the question is which account was authorized. Preview the draft for all seven rows. Request final submissions, dated state account mappings, waiver scope and service authorizations. Compare worker assignments and visit logs with payer remittances.

## 00:02:33 · Test a narrower view

Apply the narrow filter. It keeps earlier positive totals, requires the listed biller and adds timing and beneficiary thresholds. Only three leads remain. O03 disappears because every month is preliminary. The eligibility question is still open.

## 00:02:48 · Restore all leads

Restore the full queue and reopen O03. The request still needs an authorized custodian and a documented basis for access. The selected public rows tell a reviewer where to look. They do not identify individual claims.

## 00:03:02 · Hand off for review

An authorized reviewer can now take each question back to the original records and reconcile the evidence claim by claim. Both cases remain open. No message went out, no referral was made, and no payment changed. These leads tell us what to verify. Neither establishes fraud or a loss.
