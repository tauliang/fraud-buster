# Fraud Buster in five minutes

[Watch the demo](Fraud-Buster.mp4) · [English captions](Fraud-Buster.vtt) · [Replay guide](README.md)

This recording uses masked historical HHS data. The analyst and reviewer roles are simulated. An AI-generated voice narrates the walkthrough.

## 00:00 · The G0463 signal

Imagine you’re reviewing Medicaid billing, and one account jumps to 12 times its usual volume. Where would you start? Let me show you how Fraud Buster takes us from that first alert to the records we’d need to explain it.

## 00:20 · Four public HHS files

We start with four public files from the Department of Health and Human Services. Together, they contain more than 325 million rows. Fraud Buster checks each file against its published size, row count, and digital fingerprint.

## 00:40 · A deliberately selected sample

For this demo, we screened just over 4,000 billing accounts paired with procedure codes. We kept four pairs that triggered the rule, and four that didn’t. We chose those examples on purpose. They can’t tell us how common fraud is.

## 01:00 · Open a lead

I’ll sign in as the analyst. Here are our four leads. Let’s open the one for procedure code G0463. We’ve masked provider identifiers for this recording. The monthly counts come straight from the Medicaid release.

## 01:20 · Test the growth rule

Look at these first six months, from March through August of 2024. The median is 368 published lines a month. The rule asks whether the next three months each clear four times that baseline.

## 01:40 · Three months above the threshold

In September, the count jumps to 4,444. October goes higher. And even after that drop in November, the count is still above 3,000. That’s why this lead stays on the list. A single busy month wouldn’t have been enough.

## 02:00 · Preview the source

Before I open a case, I want to check what went into those totals. Show source preview brings up the original fields and the location of each row. The preview stops at 100 rows. We can ask for the full set here.

## 02:20 · Trace all 142 contributing rows

The query comes back with 142 rows behind this one alert. Each row is a summary. It can represent many lines of billing. To check a number, a reviewer can follow the row back to the original file.

## 02:40 · Separate observations from explanations

Now I’ll create a case and write down what we actually observed. All three months cleared the threshold. What else might explain that? A clinic may have added a location, or several sites may have started billing through one account.

## 03:00 · Draft a records request

I’d ask for the billing roster before and after September, along with a sample of the underlying claims. Then I’d match the service dates to visit records. Check for corrections. That gives the next reviewer a specific question they can answer.

## 03:20 · Related codes 97530 and 97110

The same approach works when a second procedure code changes the picture. In a separate investigation, Fraud Buster connected two therapy codes on the same billing account. Over 5,000 lines lacked a servicing identifier. Who actually provided the care?

## 03:40 · OIG exclusion review

Here’s another way to find leads. This queue checks activity after an exclusion. The historical replay opened 11 reviews. Let’s look at the dental example. In 16 of 21 rows, the line count was exactly twice the number of beneficiaries.

## 04:00 · Compare the dental lead with peers

Among nearly 700 comparable providers, the most we saw was two such rows. That makes this pattern unusual. A reporting error could still explain it. Before escalating, check whether a data join counted the same service twice.

## 04:20 · A second opinion on G0463

Back in our original case, I’ll request a second review and switch roles. Both roles are simulated here. The reviewer can challenge my interpretation. Approving the case for follow-up leaves the question of fraud open.

## 04:40 · Verify the evidence package

Now we can export the evidence, the source references, and the decisions together. Another analyst can retrace the calculation and see what’s still missing. That’s the point of Fraud Buster. Start with a signal. Leave with a question you can test.
