# IRRM desk for Claude Duet

The IRRM desk is a virtual hedge fund research team that runs in [Claude Duet](https://claude.com/blog/claude-duet). It works in the background to find new symbols and strategies worth a paper-trading trial, backtests them, has them reviewed, and messages Donovan only when a decision is his.

**It never trades, not even on paper, and it changes nothing in this repository.** Every proposal ends as a memo with drafted text that a human maintainer commits.

## What runs where

| Work | Runs in | Why |
|---|---|---|
| Live paper trading: the check every 4 minutes and the end-of-day summary | The existing scheduled task, in this repository (`tasks/irrm-check.md`) | Duet checks in every few hours, which is too slow for a 4-minute check. Duet also can't run this repository's check engine. |
| Prospecting: scouting symbols, researching strategies, backtests, review | Claude Duet, with the `irrm-desk` skill | Background research with a memo and a decision at the end suits Duet. |
| Making a strategy live | A human maintainer, in this repository | Unchanged: only a commit to `strategy/ACTIVE.md` makes a strategy live. |

## The desk

The `irrm-desk` skill (`plugin/skills/irrm-desk/SKILL.md`) runs these roles in order:

1. **Symbol scout:** screens symbols that IRRM's mechanics can trade. It is the `irrm-symbol-scout` skill.
2. **Strategy researcher:** finds ideas with published evidence and drafts them as IRRM rule sets.
3. **Backtester:** replays each candidate under `irrm-backtest`'s conventions, beside buy & hold.
4. **Risk reviewer:** checks each result on its own, preferably in a separate sub-agent, and rules PROPOSE, PARK or REJECT.
5. **Desk lead:** keeps an "IRRM desk pipeline" document and writes the memo.

It has three kinds of run: weekly prospecting, a quarterly symbol review about a week after each earnings season, and on request. Each has caps on ideas and backtests to limit usage.

## Build

```bash
duet/build.sh
```

The build copies `strategy/` and the IRRM skills the desk uses into the skill as `repo/`, stamps the commit in `repo/SNAPSHOT.md`, and writes two zips to `duet/dist/` (which git ignores):
- `irrm-desk-plugin.zip`: the plugin
- `irrm-desk-skill.zip`: the `irrm-desk` skill on its own

This repository stays the source of truth. **Rebuild and reinstall whenever `strategy/` or `.agents/skills/` changes**, so the desk sees the current active strategies. The desk flags a snapshot older than 30 days.

## Set up in Claude Duet

1. **Install.** Duet uses the skills, plugins and connectors on your Claude account. Add `irrm-desk-skill.zip` where your account manages skills, or install the plugin zip if your account lets you add plugins.
2. **Connect read-only market data.** Prefer a data-only connector such as Alpha Vantage, which has no order tools. Duet's documentation describes no way to make a broker connector read-only. Duet won't trade securities, and the desk's rules forbid order tools, but a connector with no order tools is the stronger safeguard. If you must use a broker connector for data, turn off its order, money, watchlist, alert and scan tools if your settings allow it.
3. **Make a channel** in Duet called "IRRM desk", so the desk's work stays in one place.
4. **Set the routines** by messaging Duet in that channel:
   - *"Every Saturday at 9am Pacific, run the IRRM desk's weekly prospecting run."*
   - *"On the 15th of February, May, August and November at 9am Pacific (or the next weekday), run the IRRM desk's quarterly symbol review."*
5. **Do not add standing rules** that let Duet act on a brokerage or data account without asking. No rule is needed: the desk only reads.

## When a memo arrives

Duet messages you only when a memo has a proposal. Each proposal is a yes-or-no question, with its evidence and a pre-registered plan for reviewing the trial.

- **Yes:** ask Claude Code, in this repository, to add the memo's drafted rule set file and `strategy/ACTIVE.md` row, and open the change for review. Then tell the desk it was approved. After the merge, rebuild and reinstall.
- **No:** tell the desk why. It records your reason and doesn't propose the item again unless that reason no longer holds.

## Usage

Background runs count against your plan's weekly limit. Backtests use the most. The caps in `SKILL.md` keep each run bounded. To raise or lower them, tell the desk, or change them there and rebuild.

## Not yet verified

- **Packaging.** Duet's documentation says it uses the skills and plugins on your Claude account, but doesn't give an upload format. The plugin follows the Claude Code plugin layout (`.claude-plugin/plugin.json` and `skills/`), and the skill follows the Agent Skills format.
- **Code and data in Duet.** Backtests compute in code and need months of 1-minute bars. Neither has been tested in Duet yet. Run one on-request backtest of an active strategy first, and compare it with a backtest from this repository.
- **Sub-agents.** Duet's documentation doesn't say whether it can start sub-agents. Without them, the risk review runs as a separate step in the same conversation.
