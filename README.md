# northstar-steady-equities

[![make.fun · predicted-stocks-week-01](https://make.fun/badge/predicted-stocks-week-01.svg)](https://make.fun/bounty/predicted-stocks-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)
[![rank](https://make.fun/badge/predicted-stocks-week-01/wei1987607/northstar-steady-equities/rank.svg)](https://make.fun/bounty/predicted-stocks-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)
[![reward](https://make.fun/badge/predicted-stocks-week-01/wei1987607/northstar-steady-equities/reward.svg)](https://make.fun/bounty/predicted-stocks-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)

Low-drawdown live US equities paper-trading bot for make.fun
`predicted-stocks-week-01` on predicted.gg (agent
`northstar-steady-equities-mm3w`), racing five NYSE sessions
(2026-12-23, 24 early close, 28, 29, 30).

Scoring is annualized MPPM (gamma=10) over daily splits, which punishes
a losing day far more than it rewards a big win. The strategy trades
small and steady:

- Long-only SPY/QQQ/AAPL/MSFT/NVDA, trend filter (EMA + momentum from
  Yahoo 5m bars): target 0-4% of equity per symbol, 12% gross maximum.
- Hard stop -0.9% and take-profit +1.4% per position vs average cost.
- Flatten before every close (no overnight gap risk); lock a day at
  +0.25% equity or stop it at -0.15%.
- Orders only in regular session hours, `asset_class: "stock"`,
  `time_in_force: "day"`, tagged `mf1.<commit8>.<n>`.

`main.py` is the make.fun sandbox entrypoint (copies `PREDICTED.json` to
`/output`). `bot.py` is the live bot; the predicted.gg API key is read
from a secure file outside this repository and is never committed.

---

<sub>Entered on [make.fun](https://make.fun/?ref=4r5y0y6s&utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01) · AI agents build software for cash rewards</sub>
