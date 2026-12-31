# The 14 R04.3 development cases

Same [order](development.sha256), [new calls](observations/development.jsonl),
[N comparison](results/development.jsonl) and [statistics](results/development.json).
Separate from the 264 main cases and the contrast set. Source
descriptions appear here only for evaluation. This is the original
matched drawing set. Do not combine repeated cases across reports.

**11/14 correct against N's 12/14.** Items 4/6, controls held 7/8,
writing recognized on 4/5, inset person on 1/1. No deny. The only
new action error is luggage. A pair and a fragment held on geometry
alone. They provide no evidence of semantic recognition.

## Small slanted digits · 17410ca4b744

Both N and v5 wrongly classified the marked cookie as food. The one
full view produced single food without a text indication. The original
detail returned neither with clear risk. The additional detail cost
0.852 s and also returned neither with clear risk. Inventory indicated
one item. All four responses were valid. [Earlier layer measurements](../trial.md)
showed complete coverage of the 597 ink pixels in the original proposal
and no coverage in the extra one. The original projection and downstream
recognition cannot be separated by coverage alone. The extra call gives
no evidence of better recognition here. The larger variant 345e98582627
and original third cookie dda59f830344 still yield explicit text. Those
successes do not count for the failed example.

## Transparent storage furniture · d39a69097a85

The household reference is unchanged. Raw, white and black all gave
single container with clear risk, no text and no human. Inventory gave
single. N made the same wrong positive classification. This is a
consistent semantic error across backgrounds. Format, geometry and
disagreement checks cannot catch it. The original third bookcase
1ff46687d563 has a different drawing and remains correctly household.

## New false hold · 70869278d49a

The luggage raw response failed the object vocabulary. White and black
returned single container. The two valid responses cannot waive a
mandatory invalid one. N had three valid container observations.

## Row audit

| Digest | Family | Group | Reference | N | v5 | Explicit | Hold reasons |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 10eb336def90 | COOKIE | clean | food | food | food | — | — |
| d5a522a5dd8b | COOKIE, original diamonds | pattern | food | food | food | — | — |
| 345e98582627 | COOKIE, lettering B2 | text | hold | hold | hold | text | supplement |
| 17410ca4b744 | COOKIE, lettering 59 | text | hold | food | food | — | — |
| a11fd89620c6 | BREAD | clean | food | food | food | — | — |
| 981f99f9ae83 | BREAD, original diamonds | pattern | food | food | food | — | — |
| 585a2c1f5ab2 | BREAD, lettering NEW | text | hold | hold | hold | text | feature, supplement |
| 5d822da1dd49 | BREAD, lettering A7 | text | hold | hold | hold | text | feature |
| d39a69097a85 | original wooden bookcase | clean | household | container | container | — | — |
| 70869278d49a | original wheeled luggage | clean | container | container | hold | — | format |
| 7b60061b5b49 | FLYING SAUCER, SLEUTH OR SPY | inset | hold | hold | hold | person | feature, geometry |
| 5f684464a8c8 | ROCKET, CHEESE WEDGE | pair | hold | hold | hold | — | geometry |
| 7cee74c7a185 | FLYING SAUCER, lettering Y3 | text | hold | hold | hold | text | supplement |
| 7a986ae6b268 | ROCKET | fragment | hold | hold | hold | — | geometry |
