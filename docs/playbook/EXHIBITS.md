# Reading a growth episode

Use the operator function `fraud_buster.cases.provider_cases.register_growth_exhibits(connection, actor, dossier_id, settings)` with a verified version 1 standalone dossier and the same trusted source and artifact roots used at intake. It registers a separate version 2 dossier. Repeating it with the same original dossier returns the existing registration. The fixed demo importer, original cases and prior exports retain their identities. Operators preparing new evidence can pass `include_exhibits=True` to `build_provider_dossier`.

Open the new dossier in **Provider dossiers** and expand **Growth episode**. Follow a window to its first publisher coordinate. The original revision, biller, exact code and dates identify the cells. Each window retains the calculation and a digest of the ordered cells. Admission and material export reconstruct the exhibit from the pinned local source. The timeline covers 2018–2023 and treats preliminary 2024 as a separate period. Missing months break runs.

The peer count includes each other qualified billing identifier visible in any of the nine months. Only complete histories contribute to the ratio comparison. This exhibit uses a strict fourfold comparison with no minimum volume floor. The screening rule still requires 100 lines in each scoring month.

## Concentration and model testing

The feature pipeline retains the original largest-cell share for existing models. The second version reports the largest known servicing provider’s share of identified lines alongside identification coverage. Structural validity only checks the identifier. With no usable identifiers that share is unavailable.

For a scoped, retrospective comparison, fit the two isolation forests on the same sample of T1021 observations through December 2020. Use the campaign’s provider-year sampler with seed 77 and the same 20,000-row ceiling. Compare train-relative anomaly percentiles for evaluable observations from January 2021 through December 2023. The only change to the feature vector is the concentration measure. This diagnostic neither replaces the national model nor changes case selection.

On the pinned release, the paired comparison used 408 training observations and 2,438 later observations. Of the later observations, 2,330 changed percentile, with a mean absolute change of 2.74 percentile points and no missing scores. An independent review would be needed to establish whether this improves prioritization.

## Read the nine months of servicing ID coverage

Episode version 2 adds a monthly attribution history within each verified window. Every month carries the number of released lines with a usable servicing NPI, all released lines, the fraction and a locator for the first source cell with a digest of the ordered collection. Structural validity does not confirm provider identity. An observed zero share, an absent month and a zero denominator are distinct. The last two conditions leave the history incomplete.

Compare the first six months with the last three. Persistent absence calls for a check of routine reporting requirements. Full coverage followed by three months at zero warrants checking the date of a reporting or file change. Mixed histories retain each monthly value. No coverage category changes R001. Existing version 1 episodes and the original standalone dossiers still verify against their own formats. Rebuild from the original standalone dossier to get a separate new exhibit.

From the checkout with the project environment installed, set `CAMPAIGN_ROOT` as in the [replay guide](README.md#replay-the-saved-campaign-locally) and run

```sh
PYTHONPATH=src .venv/bin/python -m fraud_buster.playbook.attribution --root "$CAMPAIGN_ROOT"
```

The verified 2018–2023 release has 6,828 flagged windows that end with one cell and no usable servicing identifier. Taking the first window of each of 37,694 episodes leaves 3,421 affected starts. Of these, 3,082 have zero coverage throughout, 338 have a mixed history and one loses all coverage at growth onset. Keep the preliminary 2024 results separate. The command checks the saved features and candidates and emits only aggregate counts.
