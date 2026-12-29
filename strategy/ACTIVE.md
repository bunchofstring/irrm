# Active strategies

This is the only place that names the live strategies and their symbols. Every other file refers to "each active strategy" or "each active symbol". To add, remove or change a live strategy, edit this table. A human maintainer must approve the change.

| id | name | symbol | rule set | state doc | log field |
|---|---|---|---|---|---|
| main | CBRS Donovan's original | CBRS | original | bot/state | lines |
| early | CBRS early | CBRS | early | bot/state_early | lines_early |
| regime | CBRS regime switch | CBRS | regime-switch | bot/state_regime | lines_regime |
| bnh | AMZN buy & hold | AMZN | buy-and-hold | bot/state_bnh | lines_bnh |
| qon | QQQ overnight hold | QQQ | overnight-hold | bot/state_qon | lines_qon |
| qbnh | QQQ buy & hold | QQQ | buy-and-hold | bot/state_qbnh | lines_qbnh |
| wcs | AMZN weak-close swing | AMZN | weak-close-swing | bot/state_wcs | lines_wcs |
| gfo | AMZN gap-fill overshoot | AMZN | gap-fill-overshoot | bot/state_gfo | lines_gfo |
| sss | AMZN support-sweep swing | AMZN | support-sweep-swing | bot/state_sss | lines_sss |
| mds | AMZN multi-day stretch | AMZN | multi-day-stretch | bot/state_mds | lines_mds |
| q3b | QBTS three-rule blend | QBTS | three-rule-blend | bot/state_q3b | lines_q3b |
| qib | QBTS intraday blend | QBTS | intraday-blend | bot/state_qib | lines_qib |
| qor | QBTS overnight rebound | QBTS | overnight-rebound | bot/state_qor | lines_qor |
| qfs | QBTS first-signal blend | QBTS | first-signal-blend | bot/state_qfs | lines_qfs |
| qlr | QBTS losing-run exhaustion | QBTS | losing-run-exhaustion | bot/state_qlr | lines_qlr |
| qdb | QBTS double bottom | QBTS | double-bottom | bot/state_qdb | lines_qdb |

## Columns

- **id:** names the strategy in trade doc ids and in each trade's `strategy` field.
- **name:** the strategy's display name on the dashboard.
- **symbol:** the only symbol this strategy may trade. The active symbols are the distinct symbols in this table.
- **rule set:** the file `strategy/references/<rule set>.md`.
- **state doc:** the dashboard doc that holds this strategy's balance and position.
- **log field:** the field in each day's dashboard doc that holds this strategy's per-check lines.
