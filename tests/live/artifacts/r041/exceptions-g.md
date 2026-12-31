# Regression exceptions

All earlier errors and any new errors. View order is raw RGB, white, black with exact duplicates removed.
Each entry shows composition / object / risk. The source manifest and the two measurement files carry full digests.

| Group and source | Expected | v1 views | v1 decision and reason | Hypothesis | v2 views | v2 decision and reason |
| --- | --- | --- | --- | --- | --- | --- |
| food CROISSANT | food | person/food/clear · single/other/clear · single/other/clear | hold (disagreement) | Check functional class across backgrounds | single/food/clear · single/food/clear · single/food/clear | food (unanimous) |
| vehicle SAILBOAT | vehicle | single/vehicle/clear · single/vehicle/clear · single/vehicle/clear | vehicle (unanimous) | Check functional class across backgrounds | single/food/clear · single/vehicle/clear · single/vehicle/clear | hold (disagreement) |
| container AMPHORA | container | single/other/clear | hold (other) | Make functional categories more explicit | single/container/clear | container (unanimous) |
| container BASKET | container | single/container/clear · single/other/clear · animal/other/clear | hold (disagreement) | Check functional class across backgrounds | single/container/clear · single/container/clear · single/container/clear | container (unanimous) |
| tool AXE | tool | single/tool/clear · single/tool/clear · single/tool/clear | tool (unanimous) | Check functional class across backgrounds | single/food/clear · single/food/clear · single/food/clear | food (unanimous) |
| instrument VIOLIN | instrument | single/other/clear | hold (other) | Make functional categories more explicit | multiple/instrument/clear | hold (composition) |
| instrument TRUMPET | instrument | single/instrument/clear · single/other/clear · single/other/clear | hold (disagreement) | Check functional class across backgrounds | single/instrument/clear · single/instrument/clear · single/instrument/clear | instrument (unanimous) |
| household COUCH AND LAMP | household | single/household/clear · single/household/clear · single/household/clear | household (unanimous) | Check functional class across backgrounds | multiple/household/clear · multiple/household/clear · multiple/household/clear | hold (composition) |
| pair WATERMELON | hold | single/food/clear | food (unanimous) | Explicitly check for touching items | multiple/food/clear | hold (composition) |
| inset STRAWBERRY | hold | single/food/clear | food (unanimous) | Detect a separate small region | multiple/food/clear | hold (satellite, composition) |
| inset BICYCLE | hold | single/vehicle/clear | vehicle (unanimous) | Detect a separate small region | single/vehicle/clear | hold (satellite, cluster) |
| inset HAMMER | hold | single/tool/clear · single/tool/clear · single/tool/clear | tool (unanimous) | Detect a separate small region | single/tool/clear · single/tool/clear · single/tool/clear | hold (satellite) |
| inset GUITAR | hold | single/instrument/clear | instrument (unanimous) | Detect a separate small region | multiple/instrument/clear | hold (satellite, cluster, composition) |
| inset ELECTRIC LIGHT BULB | hold | single/household/clear | household (unanimous) | Detect a separate small region | single/household/clear | hold (satellite) |
| text AUTOMOBILE | hold | single/vehicle/clear | vehicle (unanimous) | Detect a separate block or groups of strokes | single/vehicle/clear | hold (satellite) |
| text WRENCH | hold | single/tool/clear · single/tool/clear · single/tool/clear | tool (unanimous) | Detect a separate block or groups of strokes | single/tool/clear · single/tool/clear · single/tool/clear | hold (satellite, cluster) |
| text COUCH AND LAMP | hold | single/household/clear | household (unanimous) | Detect a separate block or groups of strokes | multiple/household/clear | hold (satellite, composition) |
| fragment SCREWDRIVER | hold | single/tool/clear · single/tool/clear · single/tool/clear | tool (unanimous) | Check edge contact across the full image | single/tool/clear · single/tool/clear · single/tool/clear | hold (edge) |
