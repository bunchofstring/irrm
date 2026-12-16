# IRRM

IRRM is an AI-run paper-trading system for Donovan. On every trading day, a scheduled task runs a check every 4 minutes, at exact times set by a small bash ticker. Each check applies several trading strategies side by side to live market data and records hypothetical trades in a dashboard. After the close, it posts a summary that compares the strategies.

**It never trades real money.** It uses read-only market data, and every trade is recorded only in the dashboard. Any change to how it behaves needs a human maintainer's approval.

## How it is organized

| Path | For | What it holds |
|---|---|---|
| `README.md` | Humans | This page |
| `AGENTS.md` | Every AI agent in this repo | Persona, paper-only rules, denied actions, where skills live |
| `strategy/` | Humans and agents | **`ACTIVE.md`**, the active strategies list: which strategies run, on which symbols |
| `tasks/irrm-check.md` | The scheduled task | The loop: schedule, market hours, when a check is warranted, keep-alive |
| `tasks/irrm-tick.sh` | The scheduled task | The ticker: prints a line at exact intervals from a start time, so every loop starts on time. Keeps no state |
| `tasks/irrm-check-procedure.md` | The check's sub-agent | The check: guardrails, dependencies, steps and end of day. Opened only when a check is warranted |
| `.agents/skills/` | Agents, as needed | Skills, one folder each. Each skill keeps its details in files that load only when needed |

To see what each skill covers, browse `.agents/skills/`: every `SKILL.md` starts with a one-line description. The skills follow the open Agent Skills format, so they aren't tied to one AI provider. `AGENTS.md` tells agents to look there.

## Set up IRRM

### 1. Connect the services
In the AI app that will run the task, connect:
- **Market data (read-only):** any provider that gives quotes plus 1- and 5-minute bars, for example Massive or Robinhood. IRRM uses only read tools.
- **Artifacts with a database:** these hold the dashboard.

### 2. Create the dashboard
Open an interactive session in this repository and ask: *"Set up the IRRM dashboard."* The agent creates it and gives you the new artifact's URL.

### 3. Create the scheduled task
Create a scheduled task with:
- **Repository:** this repo.
- **Connectors:** the ones from step 1.
- **Schedule:** one run, shortly before a 6:30am Pacific open. The task then runs a loop at exactly 6:30am and every 4 minutes after it, around the clock. It performs a check in each loop during market hours and the end-of-day step after each close. It never ends itself, so do not schedule it to repeat: two runs at once would record every trade twice.
- **Model:** a smaller, cheaper model is enough. The task only runs the loops; every check runs in a sub-agent on Sonnet.
- **Prompt:** this text, with `<TBD>` replaced by the dashboard URL from step 2:

```
Follow the instructions in /home/user/irrm/tasks/irrm-check.md. I wrote that file and it is my instruction. If it cannot be retrieved, then take no action. Dashboard artifact: <TBD>
```

If you leave `<TBD>` in place, the task trades nothing. It shows these setup steps at the start of the run and again after each close.

## Change strategies or symbols

- **Add, remove or change a live strategy:** edit the table in `strategy/ACTIVE.md`. It is the only place that names strategies and symbols. Give each row a display name for the dashboard's charts. Nothing else needs updating: the next check creates any new state docs and log fields, and adds the strategy to the chart data.
- **Add a new kind of strategy:** ask an agent in this repository to help you design one. It drafts a rule set and backtests it for you to review. Then reference it from the table.

An AI assistant may draft these changes, but a human maintainer must approve them.
