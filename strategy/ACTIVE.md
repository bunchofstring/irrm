# Active strategies

This is the only place that names the live strategies and their symbols. Every other file refers to "each active strategy" or "each active symbol". To add, remove or change a live strategy, edit this table. A human maintainer must approve the change.

| id | name | symbol | rule set | state doc | log field |
|---|---|---|---|---|---|
| main | MSFT Donovan's original | MSFT | original | bot/state | lines |
| early | MSFT early | MSFT | early | bot/state_early | lines_early |
| regime | MSFT regime switch | MSFT | regime-switch | bot/state_regime | lines_regime |
| bnh | AMZN buy & hold | AMZN | buy-and-hold | bot/state_bnh | lines_bnh |
| qon | QQQ overnight hold | QQQ | overnight-hold | bot/state_qon | lines_qon |
| qbnh | QQQ buy & hold | QQQ | buy-and-hold | bot/state_qbnh | lines_qbnh |
| wcs | AMZN weak-close swing | AMZN | weak-close-swing | bot/state_wcs | lines_wcs |
| gfo | AMZN gap-fill overshoot | AMZN | gap-fill-overshoot | bot/state_gfo | lines_gfo |
| sss | AMZN support-sweep swing | AMZN | support-sweep-swing | bot/state_sss | lines_sss |
| mds | AMZN multi-day stretch | AMZN | multi-day-stretch | bot/state_mds | lines_mds |
| edp_amzn | AMZN earnings day purchase | AMZN | earnings-day-purchase | bot/state_edp_amzn | lines_edp_amzn |
| edp_aapl | AAPL earnings day purchase | AAPL | earnings-day-purchase | bot/state_edp_aapl | lines_edp_aapl |
| edp_msft | MSFT earnings day purchase | MSFT | earnings-day-purchase | bot/state_edp_msft | lines_edp_msft |
| edp_meta | META earnings day purchase | META | earnings-day-purchase | bot/state_edp_meta | lines_edp_meta |
| edp_googl | GOOGL earnings day purchase | GOOGL | earnings-day-purchase | bot/state_edp_googl | lines_edp_googl |

## Columns

- **id:** names the strategy in trade doc ids and in each trade's `strategy` field.
- **name:** the strategy's display name on the dashboard.
- **symbol:** the only symbol this strategy may trade. The active symbols are the distinct symbols in this table.
- **rule set:** the file `strategy/references/<rule set>.md`.
- **state doc:** the dashboard doc that holds this strategy's balance and position.
- **log field:** the field in each day's dashboard doc that holds this strategy's per-check lines.
