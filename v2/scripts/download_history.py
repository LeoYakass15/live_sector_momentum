"""
Build the news history for the backtest (run once, ~2 hours on a laptop CPU, ~10 min on a Colab GPU).

1. Headlines: Benzinga headlines 2009-2020 for US stocks, public dataset on Hugging Face.
2. Keep the stocks that were in the S&P 500 at the time (data/sp500_history.csv).
3. Score every headline with FinBERT and with the Loughran-McDonald dictionary.
4. Save the monthly sentiment of each stock in data/news_monthly.csv (small, on GitHub).

Run from the v2 folder:  python scripts/download_history.py
"""
import os
import sys
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from news_signal import lm_score, finbert_probs, finbert_score

URL = ("https://huggingface.co/datasets/khaihernlow/massive-stock-news-analysis-db-for-nlpbacktests"
       "/resolve/main/data/raw_analyst_ratings.jsonl")
RAW = "data/history/raw_analyst_ratings.jsonl"
SCORED = "data/history/headlines_scored.csv.gz"

os.makedirs("data/history", exist_ok=True)
if not os.path.exists(RAW):
    import requests
    with requests.get(URL, stream=True, timeout=60) as r, open(RAW, "wb") as f:
        for block in r.iter_content(1 << 20):
            f.write(block)

# 1-2. headlines of stocks that were in the S&P 500 (and that have Yahoo prices)
news = pd.read_json(RAW, lines=True)[["headline", "publisher", "date", "stock"]]
news["date"] = pd.to_datetime(news["date"].astype(str).str[:10], errors="coerce")   # New York day
news = news.dropna(subset=["date"]).rename(columns={"stock": "ticker"})
members = set(",".join(pd.read_csv("data/sp500_history.csv")["tickers"]).split(","))
prices = pd.read_csv("data/prices_monthly.csv", index_col=0, nrows=1).columns
news = news[news["ticker"].isin(members) & news["ticker"].isin(prices)]
# a headline about 20 stocks ("46 Stocks Moving In Friday's Session") says nothing about each one
n_stocks = news.groupby(["date", "headline"])["ticker"].transform("nunique")
news = news[n_stocks <= 3]
print(f"{len(news):,} headlines, {news.ticker.nunique()} stocks, {news.date.min():%Y-%m} to {news.date.max():%Y-%m}")

# 3. FinBERT on each distinct headline (slow part), then the dictionary (instant)
unique = news["headline"].drop_duplicates().tolist()
probs = pd.concat([finbert_probs(unique[i:i + 5000]) for i in range(0, len(unique), 5000)], ignore_index=True)
probs["finbert"] = finbert_score(probs)
probs.index = unique
news["finbert"] = news["headline"].map(probs["finbert"])
news["lm"] = news["headline"].map(lm_score)
news.to_csv(SCORED, index=False)

# 4. monthly table: number of headlines and average score per stock (window = 1 month)
month = news["date"].dt.to_period("M").dt.to_timestamp("M").rename("month")
monthly = news.groupby([month, "ticker"]).agg(n_news=("headline", "count"), finbert=("finbert", "sum"),
                                              lm=("lm", "sum")).reset_index()
monthly.to_csv("data/news_monthly.csv", index=False)   # sums: the backtest divides by n_news
print("Saved data/news_monthly.csv:", len(monthly), "stock-months")
