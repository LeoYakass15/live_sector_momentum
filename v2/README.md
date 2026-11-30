# V2: Stock Momentum Confirmed by the News, Read by AI

V1 of this repo buys the sectors that went up and sells the ones that went down. V2 asks a
sharper question: **can AI tell a good trend from a bad one by reading the news?**

The idea comes from Chan (2003). A stock that went up on real news (a contract, an upgrade,
strong earnings) keeps going up: the market is slow to digest the news. A stock that went up
with no news may just be noise, and noise fades. So I use language models to read the
headlines of every S&P 500 stock, and I trade momentum only when the news agrees with it.

| After costs | Plain momentum | **Confirmed by news (V2)** | Contradicted by news | No news |
|---|---|---|---|---|
| Sharpe 2010-2016 (in-sample) | -0.25 | **-0.06** | -0.19 | -0.55 |
| Sharpe 2017-2020 (closed test) | 0.24 | **0.38** | -0.08 | 0.39 |
| Return per year 2017-2020 | 5.6% | **9.8%** | -2.2% | 11.3% |

In short: the news filter beats plain momentum in both periods. The book that goes against
the news loses, as the theory says it should. But no number is significant, and the Deflated
Sharpe is 0.03. Stock momentum had a bad decade, and a news filter does not fix that. The live
book, read by an LLM, starts on 28 December 2026.

## 1. How I use AI

Every headline gets a score: **+1** (good for the stock), **0** (neutral) or **-1** (bad).
Three "readers" give this score, from the simplest to the smartest:

| Reader | What it is | How it reads | Where I use it |
|---|---|---|---|
| Loughran-McDonald dictionary | Lists of positive and negative finance words (2011) | Counts words. No AI. | Backtest + live control |
| **FinBERT** | Small language model (BERT, 110 M parameters) fine-tuned on financial news | Reads the whole sentence, not word by word | **Backtest** + live control |
| **Claude Haiku 5.5** | Large language model (LLM), through the Anthropic API | Asked "what does this mean for the stock price?" Gives a score and a one-line reason | **Live strategy** |

Two test headlines, scored by my code:

| Headline | Dictionary | FinBERT | What a human trader thinks |
|---|---|---|---|
| "Company X beats estimates, raises guidance" | 0 (no listed word) | +1 | +1 |
| "Company X shares fall less than feared after loss" | -1 ("loss") | -1 | +1 |

FinBERT catches the first one, but both old readers miss the second: the loss was expected, so the stock goes up. Reading what the news *means* is what an LLM is good at.

The **news score** of a stock is the average score of its headlines over the last month. A
stock with no headline has no score.

**Why no LLM in the backtest?** Claude was trained on text written after 2010-2020. It may
"know" that a company did well later. A backtest with it would look great for the wrong
reason (look-ahead bias). FinBERT was trained in 2019 on old financial news and only labels
the tone of the sentence, so I use it for the history. The LLM is judged only in real time,
against FinBERT, on the same headlines. That is the honest test of what the LLM adds.

**The pipeline.** The headlines come from my other project,
[llm_news_trading_live](https://github.com/LeoYakass15/llm_news_trading_live). Every morning
before the open, it downloads the headlines on each S&P 500 stock and asks Claude Haiku to score
them (one call per company, JSON output). Then it commits the file to GitHub. The scores
cannot be changed afterwards. V2 just reads those files once a month. One LLM pipeline
feeds two strategies: one trades the news the next day, and this one holds for a month.

## 2. The strategy

At the end of each month:
1. **Momentum**: return of each S&P 500 stock over 11 months, skipping the last month (same signal as V1).
2. **Winners** = top 10% of momentum (~38 stocks). **Losers** = bottom 10%.
3. **Long** the winners whose news score is above 0. **Short** the losers whose news score is below 0.
4. Equal weights, 100% long and 100% short, held one month. Costs: 10 bp per trade plus 0.25% per year to borrow the shorts.

About 14 winners have good news and 9 losers have bad news each month. The book holds about
25 stocks.

## 3. Data

- **Headlines**: 317,000 Benzinga headlines on 487 S&P 500 stocks, April 2009 to June 2020 ([public dataset on Hugging Face](https://huggingface.co/datasets/khaihernlow/massive-stock-news-analysis-db-for-nlpbacktests)). I drop headlines that name more than 3 stocks ("46 stocks moving in Friday's session").
- **FinBERT scores**: 257,000 distinct headlines scored on a laptop CPU in 1h45 ([`scripts/download_history.py`](scripts/download_history.py)). FinBERT finds 30% good, 50% neutral, 20% bad. FinBERT and the dictionary agree on only 58% of the headlines.
- **Prices**: Yahoo monthly adjusted closes. **Index members**: the S&P 500 list at each date ([fja05680/sp500](https://github.com/fja05680/sp500)), so I only trade stocks that were in the index at the time.
- **Factors**: Fama-French market and momentum (UMD), Ken French Data Library.

## 4. Results

![Equity curves](results/1_equity_curves.png)

**Does the news tell good trends from bad ones?** This is the heart of the project. I split
the winners and losers by what the news said, then look at the next month's return against
the average S&P 500 stock (2010-2016):

![News groups](results/2_news_groups.png)

| Group | Stocks / month | Next month vs index |
|---|---|---|
| Winners, good news | 13 | **+0.33%** |
| Winners, no news | 13 | **-0.46%** |
| Losers, bad news | 9 | -0.18% |
| Losers, no news | 12 | **+0.54%** |

The clearest finding is about **news vs no news**, as in Chan (2003). Winners with no news
fall back, and losers with no news bounce. A trend without news is noise. The "No news" book
loses 13.6% per year in 2010-2016. It is not stable, though: in the 2017-2020 test the no-news book earns 11.3% per year. The **tone** read by FinBERT helps less: winners with bad
news do as well as winners with good news. This is the gap I want the LLM to close live.
FinBERT reads whether a sentence sounds happy. An LLM can judge whether the news changes the
value of the company.

**Is it real?** No, not yet:

| Measure | Result |
|---|---|
| V2 Sharpe 2010-2016 | -0.06 (t = -0.1) |
| V2 Sharpe 2017-2020, closed test | 0.38 (t = 0.7) |
| Trials counted (25 from V1 + 8 in V2) | 33, all in [`results/trials_log_v2.csv`](results/trials_log_v2.csv) |
| Sharpe expected from the best of 33 useless strategies | 0.64 |
| **Deflated Sharpe Ratio** | **0.03** (target 0.95) |
| V2 minus plain momentum | +4.0% per year, t = 0.7 |
| Beta to stock momentum (UMD) | 1.5, R² 56% |

The 2017-2020 period was closed while I chose the rule. It confirms the order (confirmed >
plain > contradicted), but ten years of stock data cannot give a significant Sharpe at this
level. V2 is still mostly a momentum bet (UMD beta 1.5), and momentum did badly in the 2010s.

![Trials](results/3_trials.png)

**What I did not do.** I did not pick the reader or the window after seeing the results. The
pre-registered rule (FinBERT, 1 month) is not the best trial: the dictionary with 3 months has
a higher in-sample Sharpe (0.06). I also tried a sector version: it loses (Sharpe -0.65) and
is reported anyway.

## 5. Limits

- **Survivorship**: Yahoo has no prices for many delisted stocks, so I cover 514 of the 731 stocks that were in the S&P 500 in 2010-2020 (70%). The missing ones are often failures that the short leg would have caught, so the backtest probably understates the short leg.
- **Headlines**: one source (Benzinga), heavy on analyst ratings. The live uses Yahoo Finance headlines, published outside market hours (after 4 pm and before 9 am New York time).
- **The LLM is not backtested** (look-ahead, section 1). Its value is unknown until the live record says so.
- **Small book**: about 25 stocks, so one stock can move the month.

## 6. Live track record

Rules frozen in [RULES_v2.md](RULES_v2.md) before the first trade. The live book uses
**Claude Haiku** as its reader. Three controls run on the same stocks every week: FinBERT,
the dictionary, and plain momentum. The key live number is **Claude minus FinBERT**: what
the LLM adds over the small model.

- Once a month, on the weekend after the last Friday: `python live.py positions`. Commit before Monday, trade at Monday's close. Every long and short comes with the reason Claude gave.
- Every weekend: `python live.py week`. P&L of the 4 books, Friday to Friday, in [LIVE_v2.md](LIVE_v2.md).
- First trade: close of Monday 28 December 2026.

![Live vs backtest](results/4_live_vs_backtest.png)

## How to run

```
pip install -r requirements.txt
python scripts/download_history.py   # once: headlines + FinBERT scores (~2h on CPU, 10 min on GPU)
python backtest.py                   # backtest, statistics and charts in results/
python live.py positions             # monthly
python live.py week                  # weekly
```

References: Chan (2003), *Stock Price Reaction to News and No-News*. Jegadeesh and Titman
(1993). Araci (2019), *FinBERT*. Loughran and McDonald (2011). Lopez-Lira and Tang (2023),
*Can ChatGPT Forecast Stock Price Movements?* Bailey and Lopez de Prado (2014).
