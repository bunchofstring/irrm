# Active strategies

This is the only place that names the live strategies and their symbols. Every other file refers to "each active strategy" or "each active symbol". To add, remove or change a live strategy, edit this table. A human maintainer must approve the change.

| id | name | symbol | rule set | state doc |
|---|---|---|---|---|
| main | CBRS Donovan's original | CBRS | original | bot/state |
| early | CBRS early | CBRS | early | bot/state_early |
| regime | CBRS regime switch | CBRS | regime-switch | bot/state_regime |
| bnh | AMZN buy & hold | AMZN | buy-and-hold | bot/state_bnh |
| qon | QQQ overnight hold | QQQ | overnight-hold | bot/state_qon |
| qbnh | QQQ buy & hold | QQQ | buy-and-hold | bot/state_qbnh |
| wcs | AMZN weak-close swing | AMZN | weak-close-swing | bot/state_wcs |
| gfo | AMZN gap-fill overshoot | AMZN | gap-fill-overshoot | bot/state_gfo |
| sss | AMZN support-sweep swing | AMZN | support-sweep-swing | bot/state_sss |
| mds | AMZN multi-day stretch | AMZN | multi-day-stretch | bot/state_mds |
| qor | QBTS overnight rebound | QBTS | overnight-rebound | bot/state_qor |
| qlr | QBTS losing-run exhaustion | QBTS | losing-run-exhaustion | bot/state_qlr |
| qtbnh | QBTS buy & hold | QBTS | buy-and-hold | bot/state_qtbnh |

## Columns

- **id:** names the strategy in the ids of its trade docs and day docs, and in their `strategy` field.
- **name:** the strategy's display name on the dashboard.
- **symbol:** the only symbol this strategy may trade. The active symbols are the distinct symbols in this table.
- **rule set:** the file `strategy/references/<rule set>.md`.
- **state doc:** the dashboard doc that holds this strategy's balance and position.
