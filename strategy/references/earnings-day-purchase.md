# "Earnings Day Purchase"

Earnings-reaction breakout. On the first session after a company reports earnings, it waits for the first 30 minutes to set a range, then buys when the price breaks above that range. Its first stop sits just below the range. Once the bid has been at least 0.5% above cost, the stop moves to just above cost and then trails 3% below the highest bid. There is no end-of-day sale: the position is held until the stop fills. One position at a time. Never add to an open position.

It uses the symbol's 5-minute regular-hours bars and its earnings report dates with their timing. P is the latest completed 1-minute regular-hours close.

## Terms
- **Reaction day:** the first regular session that starts after an earnings report. A report before the open makes that same day the reaction day. A report after the close makes the next trading session the reaction day. A report during regular hours has no reaction day (do not buy).
- **Opening range:** the six 5-minute bars that begin 06:30 to 06:55 Pacific on the reaction day. OR high is their highest high. OR low is their lowest low.

## Extra state fields
- `last_entry_date`: the Pacific trading date of the last buy. Default null.

## Extra position fields
- `entry_date`: the Pacific trading date of the buy.
- `or_high`, `or_low`: the opening range at the buy.
- `report_date`: the earnings report date that made this a reaction day.
- `stops`: `{initial, breakeven_plus (null until active), trailing (null until active)}`
- `stop_reason`: "initial", "breakeven_plus" or "trailing".

## BUY rule
1. Only when the strategy has no open position.
2. Only if today is a reaction day for this strategy's symbol. The report date and timing must come from a read-only source and be marked as confirmed (verified) by the company. If they cannot be confirmed, do not buy, and log why.
3. Only if last_entry_date is not today. That is at most one buy per reaction day, so a stopped-out position is not bought again that day.
4. Only at checks at or after 07:00 Pacific, and before 12:00 Pacific. On half days, which close at 10:00 Pacific, only before 09:00.
5. Only if all six opening-range bars are present. If any is missing, do not buy, and log why.
6. BUY when P > OR high.
7. Make a paper BUY. Record entry_date, or_high, or_low and report_date, and set last_entry_date.

## SELL rule
1. Only when the strategy has an open position.
2. At each check, set peak_price = max(peak_price, current bid). Compute these levels:
   - **initial** = OR low − $0.01.
   - **breakeven_plus** = cost_price × 1.0025 (cost +0.25%). Active once peak_price ≥ cost_price × 1.005 (the bid has been at least 0.5% above cost). The extra 0.25% means a stop that fills a little low should still come out at about break-even.
   - **trailing** = peak_price × 0.97 (3% below the highest bid since the buy). Active from the same moment as breakeven_plus.
   - **stop_price** = the highest active level, and never lower than the previous stop_price (it only moves up).
   - **stop_reason** = whichever level set it.
3. stop_price is the trigger of the position's resting stop-loss order. SELL when that order fills, at its fill price. The order rests overnight and across days. If the price opens below the trigger, it fills at that opening price (GAP).
4. There is no time limit. Once breakeven_plus is active, the stop never sells below cost +0.25%, and it rises as the price makes new highs.

## End-of-day liquidation
Does NOT apply. Positions are held overnight and across days by design.

## Log line additions
- On a reaction day: `| Earnings day (report <date> <am|pm>), OR $x.xx–$x.xx`.
- The Pos part shows the stop, its reason, and the days held.

## Backtest evidence (draft, not conventions v1)

AMZN, AAPL, MSFT, META and GOOGL, each with its own $5.00 account, c = 1 bp per side. Robinhood has real intraday bars only from 2026-01-30. Earlier bars are placeholders, so the 2025 reports could not be tested. That leaves 18 reaction days from 2026-02-05 to 2026-11-03. Reaction days used 5-minute bars, except 3 in early February that only had 30-minute bars. After the reaction day, stops and peaks were tested on 30-minute bars, not the 1-minute bars and 4-minute checks of the live system.

| | This rule set (3% trailing) | Without the trailing level | Without trailing, sold at the reaction day's close |
|---|---|---|---|
| Buys (of 18 reaction days) | 8 | 8 | 8 |
| Hit rate | 6 of 8 | 6 of 8 | 5 of 8 |
| Mean trade | +2.60% | −0.19% | +0.15% |
| Best / worst trade | +9.83% / −2.44% | +0.24% / −2.44% | +1.90% / −1.81% |
| All five accounts together | $25.00 → $26.05 (+4.2%) | $24.92 (−0.3%) | $25.06 (+0.2%) |

Without the trailing level, every winning trade sold at +0.24%: the stop never rose past breakeven_plus, so gains were capped near zero, while a failed breakout lost down to the opening-range low (−2.4% to −6.9% risk at entry). The 3% trailing level let winners run (META +9.8% in August, AMZN +9.0% in November). Trailing levels of 2% and 5% each returned +2.9%. Eight trades and five variants tried are far too few to trust these numbers; the paper trial is the real test.

## Paper trial
Run it on AMZN, AAPL, MSFT, META and GOOGL for 12 months, about 20 reaction days. A human maintainer then reviews it:
- **Keep** it if its total return is positive and no single trade lost more than 5%.
- **Otherwise remove** it from `strategy/ACTIVE.md`.
