"""
V2: stock momentum confirmed by the news (Chan, 2003), S&P 500 stocks, 2010-2020.

Idea: a stock that went up for a year AND had good news is going up for a reason that the
market is still digesting: the trend should go on. A stock that went up with no news, or
against bad news, may just be noise: the trend should fade.

Rule (frozen in RULES_v2.md):
  - momentum: return over 11 months, skipping the last month (as in V1)
  - news: average AI score of the stock's headlines over the last month (+1 good, 0, -1 bad)
  - long  = top 10% momentum AND news > 0
  - short = bottom 10% momentum AND news < 0
  - equal weights, 100% long / 100% short, monthly, 10 bp per trade + 0.25%/year borrow

Run:  python backtest.py      (needs data/news_monthly.csv, built by scripts/download_history.py)
"""
import os
import sys
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import statsmodels.api as sm

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from backtest import momentum_signal, stats, deflated_sharpe, COST, BORROW   # same tools as V1

START, SPLIT, END = "2010-01-31", "2016-12-31", "2020-05-31"   # in-sample 2010-2016, closed test 2017-2020
DECILE = 0.10
READER, WINDOW = "finbert", 1                                  # the pre-registered backtest reader


# ---------------------------------------------------------------- 1. data
def load_returns():
    px = pd.read_csv("data/prices_monthly.csv", index_col=0, parse_dates=True)
    return px.pct_change(fill_method=None).iloc[1:]


def load_members(index):
    """True if the stock was in the S&P 500 at the end of the month (no look-ahead on membership)."""
    hist = pd.read_csv("data/sp500_history.csv", parse_dates=["date"]).set_index("date")["tickers"]
    hist = hist.groupby(hist.index + pd.offsets.MonthEnd(0)).last().reindex(index, method="ffill")
    rows = {d: pd.Series(True, index=t.split(",")) for d, t in hist.dropna().items()}
    return pd.DataFrame(rows).T.reindex(index).fillna(False).astype(bool)


def load_news(reader=READER, window=WINDOW):
    """Average score of the headlines over the last `window` months, and the number of headlines."""
    n = pd.read_csv("data/news_monthly.csv", parse_dates=["month"])
    total = n.pivot(index="month", columns="ticker", values=reader).fillna(0)
    count = n.pivot(index="month", columns="ticker", values="n_news").fillna(0)
    months = pd.date_range(total.index.min(), total.index.max(), freq="ME")
    total = total.reindex(months).fillna(0).rolling(window).sum()
    count = count.reindex(months).fillna(0).rolling(window).sum()
    return (total / count).where(count > 0), count


# ---------------------------------------------------------------- 2. books
def legs(ret, members):
    """Winners (top 10% of momentum) and losers (bottom 10%) among current S&P 500 members."""
    mom = momentum_signal(ret).where(members.reindex(columns=ret.columns, fill_value=False))
    pct = mom.rank(axis=1, pct=True)
    return pct > 1 - DECILE, pct <= DECILE


def book(long, short, ret):
    """Equal weights in each leg, decided at month-end t, held in month t+1. P&L after costs."""
    w = long.astype(float).div(long.sum(axis=1), axis=0).fillna(0) \
        - short.astype(float).div(short.sum(axis=1), axis=0).fillna(0)
    w = w.shift(1).fillna(0)
    gross = (w * ret.fillna(0)).sum(axis=1)       # a stock that disappears earns 0 that month
    cost = w.diff().abs().sum(axis=1) * COST + BORROW / 12 * (w < 0).any(axis=1)
    return (gross - cost).loc[START:END]


def all_books(ret, members, sent):
    win, lose = legs(ret, members)
    s = sent.reindex(index=ret.index, columns=ret.columns)
    return {
        "Plain momentum": book(win, lose, ret),
        "Confirmed by news (V2)": book(win & (s > 0), lose & (s < 0), ret),
        "Contradicted by news": book(win & (s < 0), lose & (s > 0), ret),
        "No news": book(win & s.isna(), lose & s.isna(), ret),
    }


def sector_book(ret, members, sent, n_legs=3):
    """Extra try: the same idea on the 11 GICS sectors (equal-weighted stocks).
    Long the 3 best sectors whose news is above the average sector, short the 3 worst below it."""
    sector = pd.read_csv("data/sp500_current.csv").set_index("Symbol")["GICS Sector"]
    m = members.reindex(columns=ret.columns, fill_value=False)
    sec_ret = ret.where(m.shift(1, fill_value=False)).T.groupby(sector).mean().T
    sec_sent = sent.reindex(index=ret.index, columns=ret.columns).where(m).T.groupby(sector).mean().T
    mom = momentum_signal(sec_ret)
    rank = mom.rank(axis=1, ascending=False)
    above = sec_sent.sub(sec_sent.mean(axis=1), axis=0) > 0
    long = (rank <= n_legs) & above
    short = (rank > 11 - n_legs) & ~above & sec_sent.notna()
    return book(long, short, sec_ret)


def chan_table(ret, members, sent):
    """Next-month return of each group, minus the average S&P 500 member (in % per month).
    This is the heart of the project: does the news tell good trends from bad ones?"""
    win, lose = legs(ret, members)
    s = sent.reindex(index=ret.index, columns=ret.columns)
    nxt = ret.shift(-1)
    market = nxt.where(members.reindex(columns=ret.columns, fill_value=False)).mean(axis=1)
    rows = {}
    for leg, mask in [("Winners", win), ("Losers", lose)]:
        for news, cond in [("good news", s > 0), ("neutral news", s == 0), ("bad news", s < 0), ("no news", s.isna())]:
            g = mask & cond
            excess = nxt.where(g).mean(axis=1) - market
            excess = excess.loc[START:SPLIT]
            rows[f"{leg}, {news}"] = {"stocks per month": g.sum(axis=1).loc[START:SPLIT].mean(),
                                      "excess return next month": excess.mean(),
                                      "t-stat": excess.mean() / excess.std() * np.sqrt(excess.count())}
    return pd.DataFrame(rows).T


def pct(x):
    return f"{x:.1%}"


# ---------------------------------------------------------------- 3. main
if __name__ == "__main__":
    os.makedirs("results", exist_ok=True)
    ret = load_returns().loc[:END]
    members = load_members(ret.index)
    fac = pd.read_csv("data/ff_factors.csv", index_col=0, parse_dates=True)

    # every version I try on 2010-2016 goes into the trials log; V1's 25 trials are counted too
    v1 = pd.read_csv("../results/trials_log.csv")
    trial_sharpes = list(v1["sharpe_1927_1998"] / np.sqrt(12))
    trials = []
    for reader in ["finbert", "lm"]:
        for window in [1, 3]:
            sent, _ = load_news(reader, window)
            books = all_books(ret, members, sent)
            for name in ["Confirmed by news (V2)", "Contradicted by news", "No news"] if (reader, window) == (READER, WINDOW) \
                    else ["Confirmed by news (V2)"]:
                p = books[name].loc[:SPLIT]
                trials.append({"book": name, "reader": reader, "window_months": window,
                               "sharpe_2010_2016": round(stats(p)["Sharpe"], 3)})
                trial_sharpes.append(p.mean() / p.std())
    sent, count = load_news()
    books = all_books(ret, members, sent)
    books["Sector version"] = sector_book(ret, members, sent)
    for name in ["Plain momentum", "Sector version"]:
        p = books[name].loc[:SPLIT]
        trials.append({"book": name, "reader": READER if name != "Plain momentum" else "-",
                       "window_months": WINDOW, "sharpe_2010_2016": round(stats(p)["Sharpe"], 3)})
        trial_sharpes.append(p.mean() / p.std())
    trials = pd.DataFrame(trials)
    trials.to_csv("results/trials_log_v2.csv", index=False)

    # main table: four books, in-sample and closed test period
    table = {}
    for name, p in books.items():
        table[(name, "2010-2016")] = stats(p.loc[:SPLIT])
        table[(name, "2017-2020 test")] = stats(p.loc[SPLIT:].iloc[1:])
    table = pd.DataFrame(table)
    print(table.round(3).to_string())
    table.round(4).to_csv("results/summary_v2.csv")

    main = books["Confirmed by news (V2)"]
    dsr, lucky = deflated_sharpe(main.loc[:SPLIT], trial_sharpes)
    print(f"\nTrials: {len(trial_sharpes)} (25 from V1 + {len(trials)} in V2) | lucky Sharpe {lucky:.2f}"
          f" | Deflated Sharpe 2010-2016: {dsr:.3f}")
    pd.Series({"n_trials": len(trial_sharpes), "lucky_sharpe": round(lucky, 3), "dsr_2010_2016": round(dsr, 4)}
              ).to_csv("results/dsr_v2.csv", header=False)
    pd.DataFrame(books).to_csv("results/monthly_pnl_v2.csv", float_format="%.6f")

    # how many stocks are left once the news filter is on?
    win, lose = legs(ret, members)
    s = sent.reindex(index=ret.index, columns=ret.columns)
    size = pd.DataFrame({"winners": win.sum(axis=1), "winners with good news": (win & (s > 0)).sum(axis=1),
                         "losers": lose.sum(axis=1), "losers with bad news": (lose & (s < 0)).sum(axis=1)}).loc[START:END]
    print("\nStocks per leg (average):\n", size.mean().round(1).to_string())
    size.mean().round(1).to_csv("results/leg_size.csv", header=["average"])

    # Chan's test: next-month return by group
    chan = chan_table(ret, members, sent)
    print("\nNext-month excess return, 2010-2016:\n", chan.round(4).to_string())
    chan.round(4).to_csv("results/chan_table.csv")

    # alpha: regression on the market and stock momentum (UMD), and V2 minus plain momentum
    both = pd.concat([main.rename("v2"), (main - books["Plain momentum"]).rename("v2_minus_plain"),
                      fac[["Mkt-RF", "Mom"]]], axis=1, join="inner").dropna()
    rows = {}
    for y in ["v2", "v2_minus_plain"]:
        reg = sm.OLS(both[y], sm.add_constant(both[["Mkt-RF", "Mom"]])).fit(cov_type="HAC", cov_kwds={"maxlags": 6})
        rows[y] = {"alpha_per_year": reg.params["const"] * 12, "alpha_t": reg.tvalues["const"],
                   "beta_market": reg.params["Mkt-RF"], "beta_umd": reg.params["Mom"], "r2": reg.rsquared}
    reg = pd.DataFrame(rows).T
    print("\n", reg.round(3).to_string())
    reg.round(4).to_csv("results/regression_v2.csv")

    # charts
    nav = (1 + pd.DataFrame(books)).cumprod()
    ax = nav.plot(figsize=(9, 4.5), color=["grey", "tab:green", "tab:red", "tab:orange", "tab:purple"])
    ax.axvspan(pd.Timestamp(SPLIT), nav.index[-1], color="grey", alpha=0.1, label="closed test period")
    ax.set_title("Momentum filtered by FinBERT news, S&P 500, after costs"); ax.set_ylabel("NAV (start = 1)")
    ax.legend(fontsize=8); plt.tight_layout(); plt.savefig("results/1_equity_curves.png", dpi=120); plt.close()

    c = chan["excess return next month"] * 100
    plt.figure(figsize=(8, 4))
    plt.barh(c.index[::-1], c.values[::-1], color=["tab:green" if "Winners" in i else "tab:red" for i in c.index[::-1]])
    plt.axvline(0, color="grey"); plt.xlabel("Return next month minus S&P 500 average (% per month)")
    plt.title("Does the news tell good trends from bad ones? (2010-2016)")
    plt.tight_layout(); plt.savefig("results/2_news_groups.png", dpi=120); plt.close()

    t = pd.read_csv("results/trials_log_v2.csv")
    plt.figure(figsize=(8, 4))
    plt.bar(range(len(v1)), v1["sharpe_1927_1998"], color="lightgrey", label="V1 trials (49 industries, 1927-1998)")
    plt.bar(range(len(v1), len(v1) + len(t)), t["sharpe_2010_2016"], color="tab:blue", label="V2 trials (stocks, 2010-2016)")
    plt.axhline(lucky, color="red", ls="--", label=f"Sharpe expected by luck ({lucky:.2f})")
    plt.ylabel("Sharpe"); plt.legend(fontsize=8); plt.title("Every version I tried")
    plt.tight_layout(); plt.savefig("results/3_trials.png", dpi=120); plt.close()
