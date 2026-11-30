"""
Live paper trading of V2: S&P 500 momentum confirmed by the news, read by an LLM.

Once a month, on the weekend after the last Friday of the month:
  1. momentum of each S&P 500 stock (Yahoo prices): 11 months, skipping the last month
  2. news of the last month: every headline already scored each morning by my news project
     (llm_news_trading_live): Claude Haiku (the strategy), FinBERT and the dictionary (controls)
  3. long = top 10% momentum with good news, short = bottom 10% with bad news
  4. commit before Monday, trade at Monday's close
Every weekend: P&L of the week, Friday close to Friday close, for the 4 books.

    python live.py positions   -> after the last Friday of the month: the new books
    python live.py week        -> every weekend: P&L of the week + chart + block for LIVE_v2.md
    python live.py chart       -> the empty cone, before the first live week
"""
import os
import sys
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import holidays
import yfinance as yf

CAPITAL = 1_000_000                   # paper book: 1 M$ long and 1 M$ short, as in V1
DECILE = 0.10
COST, BORROW = 0.0010, 0.0025
# where the scored headlines live: my news repo on disk, or on GitHub
NEWS_DIR = "../../../News lues par un LLM/llm_news_trading_live/live/headlines"
NEWS_URL = "https://raw.githubusercontent.com/LeoYakass15/llm_news_trading_live/main/live/headlines"
BOOKS = {"llm": "V2: momentum + Claude news", "finbert": "Control: momentum + FinBERT news",
         "lm": "Control: momentum + dictionary news", "plain": "Control: plain momentum"}
POSITIONS = "results/positions_v2.csv"
PNL = "results/live_pnl_v2.csv"
PRICES = "data/history/prices_daily.csv"
NYSE = holidays.NYSE(years=range(2026, 2032))


def trading_day(d):
    return d.weekday() < 5 and d.date() not in NYSE


def signal_day(month_end):
    """Last trading day of the last week of the month (the last Friday, or Thursday if Friday is off)."""
    d = pd.Timestamp(month_end) + pd.offsets.MonthEnd(0)
    d -= pd.Timedelta(days=(d.weekday() - 4) % 7)
    while not trading_day(d):
        d -= pd.Timedelta(days=1)
    return d


def next_trading_day(d):
    d += pd.Timedelta(days=1)
    while not trading_day(d):
        d += pd.Timedelta(days=1)
    return d


def prices(start, end):
    """Daily adjusted closes of the current S&P 500 from Yahoo (kept on disk, not on GitHub)."""
    tickers = pd.read_csv("data/universe.csv")["ticker"]
    yahoo = {t.replace(".", "-"): t for t in tickers}
    old = pd.read_csv(PRICES, index_col=0, parse_dates=True) if os.path.exists(PRICES) else None
    if old is not None and old.index.min() <= start and old.index.max() >= end:
        return old
    px = yf.download(list(yahoo), start=start - pd.Timedelta(days=5), end=end + pd.Timedelta(days=1),
                     auto_adjust=True, progress=False)["Close"].rename(columns=yahoo)
    os.makedirs("data/history", exist_ok=True)
    px.to_csv(PRICES, float_format="%.4f")
    return px


def read_news(start, end):
    """All scored headlines whose morning file is dated after `start` and up to `end`."""
    files = []
    for d in pd.date_range(start + pd.Timedelta(days=1), end):
        local = os.path.join(NEWS_DIR, f"{d:%Y-%m-%d}.csv")
        try:
            files.append(pd.read_csv(local if os.path.exists(local) else f"{NEWS_URL}/{d:%Y-%m-%d}.csv"))
        except Exception:
            pass                                          # no file that day (weekend, holiday)
    if not files:
        return pd.DataFrame(columns=["ticker", "headline", "llm", "llm_reason", "finbert", "lm"])
    return pd.concat(files, ignore_index=True).drop_duplicates(["ticker", "headline"])


# ---------------------------------------------------------------- monthly: new positions
def new_positions():
    today = pd.Timestamp.today().normalize()
    sig = signal_day(today)
    if sig > today:                                       # this month's last Friday is still to come
        sig = signal_day(today - pd.offsets.MonthEnd(1))
    prev = signal_day(sig - pd.offsets.MonthEnd(1))
    trade = next_trading_day(sig)

    # 1. momentum: price one month ago / price twelve months ago - 1
    px = prices(sig - pd.DateOffset(months=12, days=10), sig).loc[:sig]
    p_1m = px.loc[:sig - pd.DateOffset(months=1)].ffill().iloc[-1]
    p_12m = px.loc[:sig - pd.DateOffset(months=12)].ffill().iloc[-1]
    mom = (p_1m / p_12m - 1).dropna()
    pct = mom.rank(pct=True)
    winners, losers = pct[pct > 1 - DECILE].index, pct[pct <= DECILE].index

    # 2. news of the month, three readers
    news = read_news(prev, sig)
    n_news = news.groupby("ticker").size()
    print(f"News from {prev + pd.Timedelta(days=1):%d %b} to {sig:%d %b %Y}: {len(news)} headlines on {len(n_news)} stocks")
    rows = []
    for book in BOOKS:
        if book == "plain":
            longs, shorts = list(winners), list(losers)
            score = pd.Series(dtype=float)
        else:
            score = pd.to_numeric(news[book], errors="coerce").groupby(news["ticker"]).mean()
            longs = [t for t in winners if score.get(t, 0) > 0]
            shorts = [t for t in losers if score.get(t, 0) < 0]
        for side, names in [(1, longs), (-1, shorts)]:
            for t in names:
                rows.append({"trade_date": trade.date(), "book": book, "ticker": t, "weight": round(side / len(names), 4),
                             "momentum": round(mom[t], 4), "news_score": round(score.get(t, np.nan), 3),
                             "n_headlines": int(n_news.get(t, 0))})
    table = pd.DataFrame(rows)
    old = pd.read_csv(POSITIONS) if os.path.exists(POSITIONS) else pd.DataFrame()
    if len(old):
        old = old[old.trade_date != str(trade.date())]
    os.makedirs("results", exist_ok=True)
    pd.concat([old, table]).to_csv(POSITIONS, index=False)

    # 3. block for LIVE_v2.md: the main book, with one reason given by Claude for each stock
    print(f"\n### Rebalance: positions traded at the close of {trade:%A %d %B %Y}\n")
    print(f"Momentum from {sig - pd.DateOffset(months=12):%d %b %Y} to {sig - pd.DateOffset(months=1):%d %b %Y}."
          f" News from {prev + pd.Timedelta(days=1):%d %b} to {sig:%d %b %Y}.\n")
    main = table[table.book == "llm"]
    if main.empty:
        print("No stock passes the Claude news filter (no LLM scores this month?)")
    print("| Side | Stock | 11-month return | Headlines | Claude score | Example of Claude's reason |\n|---|---|---|---|---|---|")
    for _, r in main.sort_values(["weight", "momentum"], ascending=False).iterrows():
        h = news[news.ticker == r.ticker].copy()
        h["llm"] = pd.to_numeric(h["llm"], errors="coerce")
        best = h.sort_values("llm", ascending=r.weight < 0).iloc[0]
        print(f"| {'Long' if r.weight > 0 else 'Short'} | {r.ticker} | {r.momentum:+.0%} | {r.n_headlines} |"
              f" {r.news_score:+.2f} | {str(best.get('llm_reason', ''))[:90]} |")
    print("\n| Book | Long | Short |\n|---|---|---|")
    for book, name in BOOKS.items():
        b = table[table.book == book]
        print(f"| {name} | {(b.weight > 0).sum()} | {(b.weight < 0).sum()} |")


# ---------------------------------------------------------------- weekly: P&L
def simulate():
    """Rebuilds the live track record of the 4 books, day by day, from the positions file and
    Yahoo closes. Positions drift with prices; at each trade date's close the book is reset."""
    pos = pd.read_csv(POSITIONS, parse_dates=["trade_date"])
    px = prices(pos.trade_date.min() - pd.Timedelta(days=7), pd.Timestamp.today().normalize())
    ret = px.pct_change(fill_method=None).loc[pos.trade_date.min():]
    rows = []
    for book in BOOKS:
        p = pos[pos.book == book]
        nav, notional = CAPITAL, pd.Series(dtype=float)
        long_pnl = short_pnl = 0.0
        for d, r in ret.iterrows():
            day = notional * r.reindex(notional.index).fillna(0)     # P&L of the day on each stock
            borrow = notional[notional < 0].abs().sum() * BORROW / 252
            nav += day.sum() - borrow
            long_pnl += day[notional > 0].sum(); short_pnl += day[notional < 0].sum()
            notional = notional + day
            if d in set(p.trade_date):                                # rebalance at the close
                new = p[p.trade_date == d].set_index("ticker")["weight"] * nav
                nav -= new.sub(notional, fill_value=0).abs().sum() * COST
                notional = new
            last_of_week = next_trading_day(d).week != d.week          # only complete weeks
            if last_of_week and d > p.trade_date.min():
                rows.append({"date": d.date(), "book": book, "nav": round(nav),
                             "long_usd": round(long_pnl), "short_usd": round(short_pnl)})
                long_pnl = short_pnl = 0.0
    hist = pd.DataFrame(rows)
    if len(hist):
        hist["pnl_pct"] = hist.groupby("book")["nav"].transform(lambda x: x / x.shift(1, fill_value=CAPITAL) - 1)
    return hist


def weekly_report():
    if not os.path.exists(POSITIONS):
        print("No positions yet."); live_chart(pd.DataFrame()); return
    hist = simulate()
    if hist.empty:
        print("No live week yet."); live_chart(hist); return
    hist["cumulative"] = hist.nav / CAPITAL - 1
    hist.to_csv(PNL, index=False, float_format="%.4f")
    last = hist.date.max()
    week = hist[hist.date == last].set_index("book")
    print(f"### Week ending {pd.Timestamp(last):%A %d %B %Y}\n")
    print("| Book | Week | Long leg (USD) | Short leg (USD) | Since launch | NAV (USD) |\n|---|---|---|---|---|---|")
    for book, name in BOOKS.items():
        w = week.loc[book]
        print(f"| {name} | {w.pnl_pct:+.2%} | {w.long_usd:+,.0f} | {w.short_usd:+,.0f} | {w.cumulative:+.2%} | {w.nav:,.0f} |")
    gap = week.loc["llm", "cumulative"] - week.loc["finbert", "cumulative"]
    print(f"\nClaude minus FinBERT since launch: {gap:+.2%} (the value added by the LLM over the small model).")
    live_chart(hist)


def live_chart(hist):
    """Live NAV of the 4 books against the backtest cone of V2 (mean, 1 and 2 standard deviations)."""
    bt = pd.read_csv("results/monthly_pnl_v2.csv", index_col=0)["Confirmed by news (V2)"]
    mu, sigma = bt.mean() * 12 / 52, bt.std() * np.sqrt(12 / 52)
    n = int(hist.groupby("book").size().max()) if len(hist) else 0
    weeks = np.arange(0, max(52, n) + 1)
    plt.figure(figsize=(8, 4))
    for k, a in [(2, 0.12), (1, 0.25)]:
        plt.fill_between(weeks, mu * weeks - k * sigma * np.sqrt(weeks), mu * weeks + k * sigma * np.sqrt(weeks),
                         color="tab:green", alpha=a, lw=0)
    plt.plot(weeks, mu * weeks, color="tab:green", ls="--", label="Backtest expectation (1 and 2 std)")
    styles = {"llm": ("black", 2), "finbert": ("tab:blue", 1), "lm": ("tab:orange", 1), "plain": ("grey", 1)}
    for book, name in BOOKS.items():
        h = hist[hist.book == book] if len(hist) else pd.DataFrame({"cumulative": []})
        y = np.r_[0, h["cumulative"].values]
        plt.plot(np.arange(len(y)), y, color=styles[book][0], lw=styles[book][1], marker="o", ms=3, label=name)
    plt.axhline(0, color="grey", lw=0.8)
    plt.xlabel("Weeks since launch"); plt.ylabel("Cumulative return"); plt.legend(loc="upper left", fontsize=7)
    plt.title("V2 live vs backtest"); plt.tight_layout(); plt.savefig("results/4_live_vs_backtest.png", dpi=120)
    plt.close()


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "week"
    if cmd == "chart":
        live_chart(pd.DataFrame())
    elif cmd == "positions":
        new_positions()
    else:
        weekly_report()
