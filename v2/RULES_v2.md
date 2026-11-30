# Rules of the V2 live book (frozen on 30 November 2026)

V2 adds an AI news filter to stock momentum. V1 (the sector ETF book, [../RULES.md](../RULES.md))
keeps running unchanged: the two track records run side by side. These rules are written
before the first V2 trade. If I change one, the book becomes "v3" and starts a new track
record. I never rewrite the past.

1. **Universe**: the S&P 500 stocks in [data/universe.csv](data/universe.csv) (list of 30 November 2026). I refresh the list once a year, in December, before the rebalance.
2. **Signal day**: the last Friday of the month (Thursday if the market is closed on Friday).
3. **Momentum**: Yahoo adjusted close one month before the signal day, divided by the close twelve months before, minus 1 (11 months, the last month is skipped, as in V1).
4. **News**: every headline about the stock in the files of my news project ([llm_news_trading_live](https://github.com/LeoYakass15/llm_news_trading_live)) dated after the previous signal day and up to this signal day. Those files are written and committed every morning before the open, so the scores cannot be changed later.
5. **AI reader**: Claude Haiku 5.5, with the frozen prompt of the news project. Each headline gets +1 (good for the stock), 0 or -1. The news score of a stock is the average over the month. A headline the LLM failed to score (API down) has no score: I never score it again later.
6. **Positions**: winners = top 10% of momentum, losers = bottom 10%. **Long the winners whose news score is above 0. Short the losers whose news score is below 0.** Equal weights, 1,000,000 USD long and 1,000,000 USD short. A stock with no headline is not traded. If a leg is empty, that side stays in cash.
7. **Controls**: the same rule with FinBERT, with the Loughran-McDonald dictionary, and with no news filter (plain stock momentum). They are reported every week next to the main book, so the value added by the LLM can be measured. They are never changed into the main book.
8. **Trading**: positions are computed on the weekend and committed to GitHub before Monday 09:00 Paris time. Trade at the close of the next trading day (usually Monday). No change during the month. Positions drift with prices.
9. **Costs**: 10 bp on every USD traded, plus 0.25% per year on the short notional (borrow).
10. **Weekly report**: P&L of the 4 books from Yahoo closes, Friday to Friday, committed before Monday 09:00 Paris time in [LIVE_v2.md](LIVE_v2.md). Every week is reported, good or bad.

**Difference with the backtest.** The backtest (2010-2020) uses FinBERT, calendar months and
daily headlines. Claude cannot be backtested honestly: it was trained on text from those years
and may know what happened next. So the LLM is only judged live, against the FinBERT control.
