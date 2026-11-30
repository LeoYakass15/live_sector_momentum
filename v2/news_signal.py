"""
How the AI reads the news, and how a pile of headlines becomes one number per stock and month.

Three "readers" give each headline a score: +1 (good news), 0 (neutral), -1 (bad news).

1. Loughran-McDonald dictionary (2011). Lists of positive and negative finance words.
   More positive than negative words -> +1. No AI: it is my baseline.
2. FinBERT (ProsusAI/finbert). A small language model (BERT, 110 M parameters) fine-tuned
   on financial news. Free, runs on a laptop. It reads the whole sentence, not word by word.
3. Claude Haiku (an LLM), live only. It is asked what the headline means for the stock price,
   not only whether the words sound happy. Scores come from my news project
   (llm_news_trading_live), which reads every S&P 500 headline each morning.

News score of a stock over a month = the average score of all its headlines in that month
(computed in backtest.py and live.py). A stock with no headline has no score: "no news".
"""
import os
import re
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))


def _words(name):
    with open(os.path.join(HERE, "data", name)) as f:
        return set(w.strip().lower() for w in f if w.strip())


POSITIVE = _words("lm_positive.txt")
NEGATIVE = _words("lm_negative.txt")


def lm_score(headline):
    """Dictionary score of one headline: +1, 0 or -1."""
    words = re.findall(r"[a-z]+", str(headline).lower())
    pos = sum(w in POSITIVE for w in words)
    neg = sum(w in NEGATIVE for w in words)
    return 1 if pos > neg else -1 if neg > pos else 0


_finbert = None


def finbert_probs(headlines, batch_size=64):
    """FinBERT probabilities (positive, neutral, negative) for a list of headlines."""
    global _finbert
    if _finbert is None:
        from transformers import pipeline
        _finbert = pipeline("text-classification", model="ProsusAI/finbert", top_k=None)
    out = _finbert(list(headlines), batch_size=batch_size, truncation=True, max_length=64)
    return pd.DataFrame([{x["label"][:3]: x["score"] for x in row} for row in out])  # pos, neu, neg


def finbert_score(probs):
    """+1 / 0 / -1: the label FinBERT finds most likely."""
    label = probs[["pos", "neu", "neg"]].idxmax(axis=1)
    return label.map({"pos": 1, "neu": 0, "neg": -1})
