# Desk memo

One memo per run, as a document titled `IRRM desk memo: <YYYY-MM-DD>, <run type>`. Write for Donovan, who has a minute: the decision first, the evidence after. Plain words, numbers with units, every number with its source.

## 1. Decisions needed

One line per proposal (3 at most), each a yes-or-no question, for example: "Start a paper trial of `turn-of-month` on QQQ? (PROPOSE, weak evidence: 41 trades)". If there are none, say "No decisions this run" and give the reason in one line.

## 2. Proposals

For each proposal:
- **Thesis:** the hypothesis and why it might work, in two sentences.
- **Evidence:** a table with the candidate and buy & hold side by side: total net return, annualized return (only for ranges of at least a year), largest drawdown, Sharpe ratio, trades, hit rate, mean trade return with its t-statistic, and time in the market.
- **Costs:** the cost-sensitivity row (0, 1, 2 and 5 basis points) and the break-even costs.
- **Out of sample:** its result, or why none was needed.
- **Risk review:** the verdict, each flag, and the reviewer's strongest argument against it.
- **Trial review plan:** the pre-registered review point, expectations and end-early triggers.

## 3. Parked and rejected

One line each: item, verdict, reason.

## 4. Active symbols (quarterly review only)

The scout's rows for the active symbols. List any failed gate with the strategies that use the symbol.

## 5. For the maintainer

For each proposal:
- the full drafted rule set file, to commit as `strategy/references/<name>.md`
- the drafted `strategy/ACTIVE.md` row: id, name, symbol, rule set, state doc (`bot/state_<id>`), log field (`lines_<id>`)
- any indicator the rule set needs that `irrm-indicators` does not define yet

## 6. Setup

The snapshot commit and date, the data sources with timestamps, the backtest conventions version, the caps used, and anything you could not measure.

End with: "Research input for paper-trading trials only. Not financial advice."
