import datetime
import hashlib
import html
import json
import math
import os
import re
import sqlite3
import textwrap
import time
import urllib.error
import urllib.request
from contextlib import closing
from urllib.parse import quote_plus, urlencode

import altair as alt
import feedparser
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import yfinance as yf
from google import genai
from google.genai import types
from plotly.subplots import make_subplots

# =============================================================================
# 1. Page config
# =============================================================================
st.set_page_config(
    page_title="AI Macro & Equity Terminal",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)

# =============================================================================
# 2. Constants / settings
# =============================================================================
GEMINI_MODELS = ("gemini-2.5-flash", "gemini-2.5-pro")
GROQ_MODELS = ("openai/gpt-oss-120b", "llama-3.3-70b-versatile", "openai/gpt-oss-20b")

SCORING_VERSION = "v2"
SCORE_CACHE_TTL = 6 * 3600
NEWS_TTL_SEC = 270
NEWS_REFRESH_EVERY = "5m"
MARKET_TTL_SEC = 60

MIN_DIRECTIONAL_SAMPLE = 8
MIN_ALERT_SAMPLE = 3
ALERT_THRESHOLD = 1.0

IMPACT_WEIGHT = {"Low": 1.0, "Medium": 2.0, "High": 3.0}
RELEVANCE_WEIGHT = {"Direct": 1.0, "Indirect": 0.5, "None": 0.0}
SENTIMENTS = ("Bullish", "Bearish", "Neutral")
IMPACTS = ("Low", "Medium", "High")
RELEVANCES = ("Direct", "Indirect", "None")

SYMBOL_RE = re.compile(r"[A-Za-z0-9:.\-^=]{1,20}")
DB_PATH = os.environ.get("TERMINAL_DB_PATH", "terminal_sentiment.db")

CHART_REFRESH_EVERY = "60s"
CHART_TIMEFRAMES = {
    "5m · 5D": ("5d", "5m"),
    "15m · 1M": ("1mo", "15m"),
    "1h · 3M": ("3mo", "1h"),
    "1D · 1Y": ("1y", "1d"),
}
INTERVAL_DELTA = {
    "5m": pd.Timedelta(minutes=5),
    "15m": pd.Timedelta(minutes=15),
    "1h": pd.Timedelta(hours=1),
    "1d": pd.Timedelta(days=1),
}
_H = pd.Timedelta
REACTION_HORIZONS = {
    "5m": [("+15m", _H(minutes=15)), ("+1h", _H(hours=1)), ("+4h", _H(hours=4))],
    "15m": [("+1h", _H(hours=1)), ("+4h", _H(hours=4)), ("+1d", _H(days=1))],
    "1h": [("+1h", _H(hours=1)), ("+4h", _H(hours=4)), ("+1d", _H(days=1))],
    "1d": [("+1d", _H(days=1)), ("+3d", _H(days=3)), ("+5d", _H(days=5))],
}
EVENT_LOOKAHEAD = {"5m": _H(days=2), "15m": _H(days=3), "1h": _H(days=5), "1d": _H(days=14)}
EVENT_HORIZON_DAYS = 14
MAX_MACRO_EVENTS = 10
EVENTS_TTL_SEC = 300
EVENT_SCORE_TTL = 3 * 3600
EVENT_SCORING_VERSION = "ev1"
EVENT_FEEDS = (
    "https://nfs.faireconomy.media/ff_calendar_thisweek.json",
    "https://nfs.faireconomy.media/ff_calendar_nextweek.json",
)
NEWS_MARKER_SIZE = {"Low": 9, "Medium": 12, "High": 15}

IDEA_TTL_SEC = 1800
IDEA_BUCKET_SEC = 1200
IDEA_VERSION = "id1"
EVENT_PAST_HOURS = 6

try:
    _ST_VER = tuple(int(x) for x in st.__version__.split(".")[:2])
except Exception:
    _ST_VER = (0, 0)
STRETCH = (
    {"width": "stretch"} if _ST_VER >= (1, 50) else {"use_container_width": True}
)

if hasattr(st, "fragment"):

    def auto_fragment(run_every):
        return st.fragment(run_every=run_every)

else:

    def auto_fragment(run_every):
        return lambda fn: fn


# =============================================================================
# 3. Terminal dark-mode CSS
# =============================================================================
st.markdown(
    """
    <style>
    .stApp { background-color: #0b0e14; color: #e2e8f0; }
    .metric-card {
        background-color: #131722;
        border: 1px solid #2a2e39;
        padding: 10px;
        border-radius: 6px;
        text-align: center;
        margin-bottom: 8px;
    }
    .tape-strip {
        background-color: #131722;
        border: 1px solid #2a2e39;
        border-radius: 6px;
        padding: 8px 14px;
        margin-bottom: 12px;
        display: flex;
        flex-wrap: wrap;
        gap: 18px;
        justify-content: space-between;
        font-size: 0.85rem;
    }
    .bullish { background-color: rgba(16, 185, 129, 0.12); padding: 12px; border-radius: 6px; border-left: 4px solid #10b981; margin-bottom: 10px; }
    .bearish { background-color: rgba(239, 68, 68, 0.12); padding: 12px; border-radius: 6px; border-left: 4px solid #ef4444; margin-bottom: 10px; }
    .neutral { background-color: rgba(148, 163, 184, 0.12); padding: 12px; border-radius: 6px; border-left: 4px solid #94a3b8; margin-bottom: 10px; }
    .ratio-bar-bg { width: 100%; background-color: #ef4444; height: 14px; border-radius: 7px; overflow: hidden; display: flex; }
    .ratio-bar-bull { background-color: #10b981; height: 100%; transition: width 0.4s ease; }
    </style>
""",
    unsafe_allow_html=True,
)

# =============================================================================
# 4. Watchlists and symbol mapping
# =============================================================================
INDICES_ETFS = {
    "Nasdaq 100 (NQ / NDX)": "NASDAQ:NDX",
    "FTSE 100 (UKX)": "TVC:UKX",
    "S&P 500 (SPX)": "TVC:SPX",
    "Invesco QQQ (QQQ)": "NASDAQ:QQQ",
    "SPDR S&P 500 (SPY)": "AMEX:SPY",
}

TOP_10_US = {
    "NVIDIA (NVDA)": "NASDAQ:NVDA",
    "Apple (AAPL)": "NASDAQ:AAPL",
    "Microsoft (MSFT)": "NASDAQ:MSFT",
    "Alphabet (GOOGL)": "NASDAQ:GOOGL",
    "Amazon (AMZN)": "NASDAQ:AMZN",
    "Meta Platforms (META)": "NASDAQ:META",
    "Broadcom (AVGO)": "NASDAQ:AVGO",
    "Tesla (TSLA)": "NASDAQ:TSLA",
    "Micron Technology (MU)": "NASDAQ:MU",
    "AMD (AMD)": "NASDAQ:AMD",
}

TOP_10_UK = {
    "Shell (SHEL)": "LSE:SHEL",
    "AstraZeneca (AZN)": "LSE:AZN",
    "HSBC Holdings (HSBA)": "LSE:HSBA",
    "Unilever (ULVR)": "LSE:ULVR",
    "RELX (REL)": "LSE:REL",
    "Glencore (GLEN)": "LSE:GLEN",
    "Rolls-Royce (RR.)": "LSE:RR.",
    "Rio Tinto (RIO)": "LSE:RIO",
    "BP (BP.)": "LSE:BP.",
    "Experian (EXPN)": "LSE:EXPN",
}

ALL_GROUPS = {
    "Indices & ETFs": INDICES_ETFS,
    "Top 10 US Stocks": TOP_10_US,
    "Top 10 UK Stocks": TOP_10_UK,
}

UK_SEARCH_KEYWORDS = {
    "SHEL.L": ("Shell", "SHEL", "oil", "gas"),
    "AZN.L": ("AstraZeneca", "AZN", "pharma"),
    "HSBA.L": ("HSBC", "HSBA", "bank"),
    "ULVR.L": ("Unilever", "ULVR"),
    "REL.L": ("RELX", "REL"),
    "GLEN.L": ("Glencore", "GLEN", "mining"),
    "RR.L": ("Rolls-Royce", "Rolls Royce", "RR"),
    "RIO.L": ("Rio Tinto", "RIO", "mining"),
    "BP.L": ("BP", "oil", "energy"),
    "EXPN.L": ("Experian", "EXPN"),
}

TV_TO_YF = {
    "NASDAQ:NDX": "^NDX",
    "TVC:UKX": "^FTSE",
    "TVC:SPX": "^GSPC",
    "NASDAQ:QQQ": "QQQ",
    "AMEX:SPY": "SPY",
    "LSE:RR.": "RR.L",
    "LSE:BP.": "BP.L",
}

INDEX_ALIASES = {"NDX": "^NDX", "SPX": "^GSPC", "UKX": "^FTSE"}
INDEX_NEWS_PROXY = {"^NDX": "QQQ", "^GSPC": "SPY", "^FTSE": "ISF.L"}

TAPE_SYMBOLS = [
    ("^GSPC", "S&P 500"),
    ("^NDX", "Nasdaq 100"),
    ("^FTSE", "FTSE 100"),
    ("SPY", "SPY"),
    ("QQQ", "QQQ"),
    ("XLP", "XLP"),
    ("GC=F", "Gold"),
    ("TLT", "20Y Bonds"),
    ("NVDA", "NVIDIA"),
    ("SHEL.L", "Shell"),
    ("AZN.L", "AstraZeneca"),
]

MACRO = [
    ("VIX", "^VIX", "{:,.2f}", True, "pct"),
    ("US 10Y YIELD", "^TNX", "{:.3f}%", False, "bp"),
    ("DXY", "DX-Y.NYB", "{:,.2f}", False, "pct"),
    ("GBP/USD", "GBPUSD=X", "{:.4f}", False, "pct"),
    ("WTI CRUDE", "CL=F", "${:,.2f}", False, "pct"),
    ("GOLD", "GC=F", "${:,.0f}", False, "pct"),
]


def to_yahoo_symbol(symbol):
    if symbol in TV_TO_YF:
        return TV_TO_YF[symbol]
    prefix, _, rest = symbol.rpartition(":")
    clean = rest.strip()
    if clean.upper() in INDEX_ALIASES:
        return INDEX_ALIASES[clean.upper()]
    if prefix.upper() == "LSE" and not clean.upper().endswith(".L"):
        clean = clean.rstrip(".").replace(".", "-") + ".L"
    return clean


def news_symbol(symbol):
    yf_sym = to_yahoo_symbol(symbol)
    return INDEX_NEWS_PROXY.get(yf_sym, yf_sym)


# =============================================================================
# 5. Small helpers
# =============================================================================
def get_secret(name):
    try:
        value = st.secrets.get(name)
        if value:
            return str(value).strip()
    except Exception:
        pass
    return os.environ.get(name, "").strip()


def fmt_pct(value, digits=2):
    return "n/a" if value is None else f"{value:+.{digits}f}%"


def color_for(value, invert=False):
    if value is None:
        return "#94a3b8"
    good = value >= 0
    if invert:
        good = not good
    return "#10b981" if good else "#ef4444"


def fmt_price(value, ccy):
    if value is None:
        return "n/a"
    symbols = {"USD": "$", "GBP": "£", "EUR": "€"}
    if ccy in symbols:
        return f"{symbols[ccy]}{value:,.2f}"
    if ccy in ("GBp", "GBX"):
        return f"{value:,.2f}p"
    if ccy == "pts":
        return f"{value:,.2f} pts"
    return f"{value:,.2f} {ccy}"


def metric_card(label, value_html, sub_html="", sub_color="#94a3b8"):
    return (
        "<div class='metric-card'>"
        f"<small style='color:#94a3b8;'><b>{html.escape(label)}</b></small><br>"
        f"<span style='font-size:1.1rem;font-weight:bold;'>{value_html}</span><br>"
        f"<span style='color:{sub_color};font-weight:600;font-size:.82rem;'>"
        f"{sub_html}</span></div>"
    )


def time_ago(ts):
    if not ts:
        return ""
    secs = max(0, time.time() - ts)
    if secs < 90:
        return "just now"
    if secs < 3600:
        return f"{int(secs // 60)}m ago"
    if secs < 86400:
        return f"{int(secs // 3600)}h ago"
    return f"{int(secs // 86400)}d ago"


def parse_published(value):
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value) if value > 0 else None
    if isinstance(value, str):
        try:
            dt = datetime.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=datetime.timezone.utc)
            return dt.timestamp()
        except ValueError:
            return None
    return None


def clean_text(text, limit=300):
    if not text or not isinstance(text, str):
        return ""
    text = re.sub(r"<[^>]+>", " ", html.unescape(text))
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit]


def show_plotly(fig, key):
    cfg = {
        "scrollZoom": True,
        "displaylogo": False,
        "modeBarButtonsToRemove": ["lasso2d", "select2d"],
    }
    try:
        st.plotly_chart(fig, theme=None, config=cfg, key=key, **STRETCH)
    except TypeError:
        st.plotly_chart(fig, theme=None, config=cfg, key=key, use_container_width=True)


def style_map(styler, func, subset):
    mapper = getattr(styler, "map", None) or styler.applymap
    return mapper(func, subset=subset)


def signed_color(value):
    if value is None or pd.isna(value):
        return "color:#94a3b8"
    return "color:#10b981" if value >= 0 else "color:#ef4444"


def sentiment_color(value):
    return {
        "Bullish": "color:#10b981",
        "Bearish": "color:#ef4444",
    }.get(value, "color:#94a3b8")


# =============================================================================
# 6. SQLite log of every scored headline
# =============================================================================
def _db():
    return closing(sqlite3.connect(DB_PATH, timeout=10))


@st.cache_resource
def init_db():
    with _db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS headlines (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                logged_at REAL NOT NULL,
                symbol TEXT NOT NULL,
                title TEXT NOT NULL,
                link TEXT NOT NULL,
                source TEXT,
                published_ts REAL,
                score INTEGER,
                sentiment TEXT,
                impact TEXT,
                relevance TEXT,
                provider TEXT,
                UNIQUE(symbol, link)
            )
        """)
        cols = {row[1] for row in conn.execute("PRAGMA table_info(headlines)")}
        if "rationale" not in cols:
            conn.execute("ALTER TABLE headlines ADD COLUMN rationale TEXT")
        conn.commit()
    return True


def log_headlines(db_symbol, items, provider):
    now = time.time()
    rows = [
        (
            now,
            db_symbol,
            it["title"],
            it["link"],
            it.get("source"),
            it.get("published_ts"),
            it["score"],
            it["sentiment"],
            it["impact"],
            it["relevance"],
            provider,
            it.get("rationale"),
        )
        for it in items
    ]
    with _db() as conn:
        conn.executemany(
            "INSERT OR IGNORE INTO headlines (logged_at, symbol, title, link,"
            " source, published_ts, score, sentiment, impact, relevance,"
            " provider, rationale) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            rows,
        )
        conn.commit()


def load_history(db_symbol):
    with _db() as conn:
        return pd.read_sql_query(
            "SELECT logged_at, published_ts, title, link, source, score,"
            " sentiment, impact, relevance, provider, rationale FROM headlines"
            " WHERE symbol = ? ORDER BY COALESCE(published_ts, logged_at) DESC",
            conn,
            params=(db_symbol,),
        )


# =============================================================================
# 7. Market data (all cached)
# =============================================================================
@st.cache_data(ttl=MARKET_TTL_SEC, show_spinner=False)
def load_quotes(yf_symbols):
    out = {}
    if not yf_symbols:
        return out
    try:
        data = yf.download(
            list(yf_symbols),
            period="1mo",
            interval="1d",
            group_by="ticker",
            auto_adjust=True,
            progress=False,
            threads=True,
        )
    except Exception:
        return out
    for sym in yf_symbols:
        try:
            series_df = data[sym] if len(yf_symbols) > 1 else data
            close = series_df["Close"].dropna()
        except Exception:
            continue
        if len(close) < 2:
            continue
        curr, prev = float(close.iloc[-1]), float(close.iloc[-2])
        out[sym] = {
            "last": curr,
            "chg": curr - prev,
            "pct": (curr / prev - 1) * 100,
            "mom5": (
                (curr / float(close.iloc[-6]) - 1) * 100
                if len(close) >= 6
                else None
            ),
        }
    return out


@st.cache_data(ttl=MARKET_TTL_SEC, show_spinner=False)
def load_symbol_context(yf_sym):
    ctx = {"ok": False}
    try:
        ticker = yf.Ticker(yf_sym)
        df = ticker.history(period="1y")
    except Exception:
        return ctx
    if df is None or df.empty:
        return ctx
    close = df["Close"].dropna()
    if len(close) < 2:
        return ctx

    curr, prev = float(close.iloc[-1]), float(close.iloc[-2])
    ctx.update(
        ok=True,
        price=curr,
        change=curr - prev,
        pct=(curr / prev - 1) * 100,
        mom5=(
            (curr / float(close.iloc[-6]) - 1) * 100 if len(close) >= 6 else None
        ),
        asof=str(close.index[-1].date()),
        rsi=None,
        rel_vol=None,
        dist50=None,
        dist200=None,
        earnings=None,
    )

    ccy = None
    try:
        ccy = ticker.fast_info["currency"]
    except Exception:
        pass
    if yf_sym.startswith("^"):
        ccy = "pts"
    elif not ccy:
        ccy = "GBp" if yf_sym.endswith(".L") else "USD"
    ctx["currency"] = ccy

    if len(close) >= 15:
        delta = close.diff()
        gain = delta.clip(lower=0).ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
        loss = (-delta.clip(upper=0)).ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
        rsi = 100 - 100 / (1 + gain / loss)
        last_rsi = rsi.iloc[-1]
        ctx["rsi"] = float(last_rsi) if pd.notna(last_rsi) else None

    try:
        vol = df["Volume"]
        if len(vol) >= 21 and vol.iloc[-21:-1].mean() > 0:
            ctx["rel_vol"] = float(vol.iloc[-1] / vol.iloc[-21:-1].mean())
    except Exception:
        pass

    if len(close) >= 50:
        ctx["dist50"] = (curr / float(close.rolling(50).mean().iloc[-1]) - 1) * 100
    if len(close) >= 200:
        ctx["dist200"] = (curr / float(close.rolling(200).mean().iloc[-1]) - 1) * 100

    if not yf_sym.startswith("^") and "=" not in yf_sym:
        try:
            cal = ticker.calendar
            dates = []
            if isinstance(cal, dict):
                dates = cal.get("Earnings Date") or []
                eps = cal.get("Earnings Average")
                if isinstance(eps, (int, float)) and pd.notna(eps):
                    ctx["eps_est"] = float(eps)
            elif hasattr(cal, "loc") and "Earnings Date" in cal.index:
                dates = cal.loc["Earnings Date"].tolist()
            today = datetime.date.today()
            upcoming = []
            for d in dates:
                d = d.date() if hasattr(d, "date") else d
                if isinstance(d, datetime.date) and d >= today:
                    upcoming.append(d)
            if upcoming:
                ctx["earnings"] = min(upcoming)
        except Exception:
            pass
    return ctx


@st.cache_data(ttl=300, show_spinner=False)
def load_price_series(yf_sym, period="6mo"):
    try:
        df = yf.Ticker(yf_sym).history(period=period)
    except Exception:
        return pd.DataFrame(columns=["date", "close"])
    if df is None or df.empty:
        return pd.DataFrame(columns=["date", "close"])
    idx = pd.DatetimeIndex(df.index)
    if idx.tz is not None:
        idx = idx.tz_localize(None)
    return pd.DataFrame({"date": idx.normalize(), "close": df["Close"].values})


# =============================================================================
# 8. News retrieval (with UK stock RSS support)
# =============================================================================
def fetch_finnhub_news(ticker, api_key, max_items=100):
    today = datetime.date.today()
    params = {
        "symbol": ticker,
        "from": (today - datetime.timedelta(days=14)).isoformat(),
        "to": today.isoformat(),
        "token": api_key,
    }
    url = "https://finnhub.io/api/v1/company-news?" + urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=12) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, list):
        raise RuntimeError(
            f"Finnhub returned an unexpected response: {str(payload)[:180]}"
        )
    articles = []
    for item in payload[:max_items]:
        title = (item.get("headline") or "").strip()
        link = (item.get("url") or "").strip()
        if title and link.startswith(("https://", "http://")):
            articles.append({
                "title": title,
                "link": link,
                "source": item.get("source") or "Finnhub",
                "published_ts": parse_published(item.get("datetime")),
                "summary": clean_text(item.get("summary")),
            })
    return articles


def fetch_yahoo_news(ticker):
    payload = yf.Ticker(ticker).news or []
    articles = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        content = item.get("content")
        content = content if isinstance(content, dict) else item
        title = (content.get("title") or "").strip()
        canonical = content.get("canonicalUrl") or {}
        clickthrough = content.get("clickThroughUrl") or {}
        link = (
            (canonical.get("url") if isinstance(canonical, dict) else None)
            or (clickthrough.get("url") if isinstance(clickthrough, dict) else None)
            or content.get("link")
            or item.get("link")
        )
        if title and isinstance(link, str) and link.startswith(("https://", "http://")):
            provider = content.get("provider")
            articles.append({
                "title": title,
                "link": link,
                "source": (
                    provider.get("displayName", "Yahoo Finance")
                    if isinstance(provider, dict)
                    else "Yahoo Finance"
                ),
                "published_ts": parse_published(
                    content.get("pubDate") or content.get("displayTime")
                ),
                "summary": clean_text(
                    content.get("summary") or content.get("description")
                ),
            })
    return articles


@st.cache_data(ttl=NEWS_TTL_SEC, show_spinner=False)
def fetch_uk_rss_news(yf_sym, target_name):
    base_name = target_name.split("(")[0].strip()
    terms = list(UK_SEARCH_KEYWORDS.get(yf_sym, (base_name, yf_sym.replace(".L", ""))))
    query = quote_plus(" OR ".join(f'"{t}"' for t in terms[:2]))
    feeds = [
        f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={quote_plus(yf_sym)}&region=UK&lang=en-GB",
        f"https://news.google.com/rss/search?q={query}+FTSE+OR+London+OR+shares&hl=en-GB&gl=GB&ceid=GB:en",
    ]
    articles = []
    for url in feeds:
        try:
            parsed = feedparser.parse(
                url,
                agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            )
            for entry in getattr(parsed, "entries", [])[:15]:
                title = clean_text(getattr(entry, "title", ""), 200)
                link = getattr(entry, "link", "") or ""
                if title and link.startswith(("https://", "http://")):
                    pub_ts = None
                    if getattr(entry, "published_parsed", None):
                        pub_ts = time.mktime(entry.published_parsed)
                    src = "Yahoo UK RSS" if "yahoo.com" in url else "UK Financial RSS"
                    articles.append({
                        "title": title,
                        "link": link,
                        "source": src,
                        "published_ts": pub_ts,
                        "summary": clean_text(getattr(entry, "summary", "")),
                    })
        except Exception:
            continue
    return articles


def fetch_news(symbol, limit, finnhub_key="", target_name=""):
    errors, articles = [], []
    yf_sym = to_yahoo_symbol(symbol)
    ticker = news_symbol(symbol)

    if finnhub_key and not ticker.endswith(".L") and not ticker.startswith("^"):
        try:
            articles = fetch_finnhub_news(ticker, finnhub_key)
        except Exception as exc:
            errors.append(f"Finnhub: {type(exc).__name__}: {exc}")

    if len(articles) < limit:
        try:
            articles.extend(fetch_yahoo_news(ticker))
        except Exception as exc:
            errors.append(f"Yahoo Finance: {type(exc).__name__}: {exc}")

    if yf_sym.endswith(".L") and len(articles) < max(limit, 5):
        articles.extend(fetch_uk_rss_news(yf_sym, target_name or yf_sym))

    unique, seen_links, seen_titles = [], set(), set()
    for article in articles:
        title_key = article["title"].casefold()
        if article["link"] in seen_links or title_key in seen_titles:
            continue
        seen_links.add(article["link"])
        seen_titles.add(title_key)
        unique.append(article)

    unique.sort(key=lambda a: a.get("published_ts") or 0, reverse=True)
    return unique[:limit], errors


# =============================================================================
# 9. AI scoring (shared prompt + shared normaliser)
# =============================================================================
def build_prompt(articles, target, json_shape_hint=False):
    blocks = []
    for i, article in enumerate(articles, 1):
        line = f"{i}. {article['title']}"
        if article.get("summary"):
            line += f"\n   Summary: {article['summary']}"
        blocks.append(line)
    headline_text = "\n".join(blocks)

    shape = ""
    if json_shape_hint:
        shape = (
            "\nReturn exactly one JSON object in this shape:\n"
            '{"results":[{"score":2,"sentiment":"Bullish","impact":"Medium",'
            '"relevance":"Direct","rationale":"One concise sentence."}]}\n'
        )
    return f"""You are an objective equity-news analyst. Assess each headline's likely
direct financial impact on {target}. Headlines are numbered; return exactly one
result per headline, in the same order.
{shape}
Fields:
- sentiment: Bullish, Bearish or Neutral.
- score: Bullish +1 to +5; Bearish -1 to -5; Neutral 0.
- impact: Low, Medium or High (how material this is for {target}'s valuation).
- relevance: Direct if the news is about {target} itself; Indirect if it is about
  a related company, sector, supplier/customer or macro event that affects
  {target} only second-hand; None if {target} is merely mentioned in passing.
- rationale: one concise sentence.

Rules: use Neutral (score 0) when a headline is ambiguous or lacks a clear
catalyst, and always when relevance is None. Keep scores for Indirect news
modest (+/-1 to +/-2). Do not infer facts that are not in the headline or its
summary. This is news sentiment, not a trade recommendation.

HEADLINES:
{headline_text}
"""


def normalize_results(parsed, expected, provider):
    if not isinstance(parsed, list):
        raise ValueError(f"{provider} response did not contain a JSON results list.")
    parsed = parsed[:expected]
    if len(parsed) != expected:
        raise ValueError(
            f"{provider} scored {len(parsed)} of {expected} headlines."
            " Please fetch again."
        )
    results = []
    for item in parsed:
        item = item if isinstance(item, dict) else {}
        sentiment = str(item.get("sentiment", "Neutral")).strip().title()
        if sentiment not in SENTIMENTS:
            sentiment = "Neutral"
        impact = str(item.get("impact", "Low")).strip().title()
        if impact not in IMPACTS:
            impact = "Low"
        relevance = str(item.get("relevance", "Direct")).strip().title()
        if relevance not in RELEVANCES:
            relevance = "Direct"
        try:
            score = max(-5, min(5, int(item.get("score", 0))))
        except (TypeError, ValueError):
            score = 0
        if relevance == "None":
            sentiment = "Neutral"
        if sentiment == "Bullish":
            score = max(1, score)
        elif sentiment == "Bearish":
            score = min(-1, score)
        else:
            score = 0
        results.append({
            "score": score,
            "sentiment": sentiment,
            "impact": impact,
            "relevance": relevance,
            "rationale": str(item.get("rationale", "")).strip(),
        })
    return results


def _gemini_json(prompt, schema, api_key):
    client = genai.Client(api_key=api_key)
    response, model_errors = None, []
    for model_name in GEMINI_MODELS:
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.1,
                    response_mime_type="application/json",
                    response_schema=schema,
                ),
            )
            break
        except Exception as exc:
            model_errors.append(f"{model_name}: {type(exc).__name__}: {exc}")
    if response is None:
        raise RuntimeError(" | ".join(model_errors))
    if not response.text:
        raise RuntimeError("Gemini returned an empty response.")
    return json.loads(response.text)


def analyze_news_batch_gemini(articles, target_asset, api_key):
    if not articles:
        return []
    schema = {
        "type": "ARRAY",
        "items": {
            "type": "OBJECT",
            "properties": {
                "score": {"type": "INTEGER"},
                "sentiment": {"type": "STRING", "enum": list(SENTIMENTS)},
                "impact": {"type": "STRING", "enum": list(IMPACTS)},
                "relevance": {"type": "STRING", "enum": list(RELEVANCES)},
                "rationale": {"type": "STRING"},
            },
            "required": ["score", "sentiment", "impact", "relevance", "rationale"],
        },
    }
    parsed = _gemini_json(build_prompt(articles, target_asset), schema, api_key)
    return normalize_results(parsed, len(articles), "Gemini")


def get_groq_available_model_ids(api_key):
    request = urllib.request.Request(
        "https://api.groq.com/openai/v1/models",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "AI-Macro-Equity-Terminal/1.0",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            payload = json.loads(response.read().decode("utf-8"))
        return {
            item.get("id")
            for item in payload.get("data", [])
            if isinstance(item, dict) and item.get("id")
        }
    except Exception:
        return set()


def _groq_json(prompt, api_key, max_tokens=2200):
    available = get_groq_available_model_ids(api_key)
    model_candidates = [m for m in GROQ_MODELS if m in available] or [GROQ_MODELS[0]]

    api_response, attempted, last_error = None, [], None
    for model_id in model_candidates:
        payload = {
            "model": model_id,
            "messages": [
                {
                    "role": "system",
                    "content": "Return valid JSON only. Follow the requested schema exactly.",
                },
                {"role": "user", "content": prompt},
            ],
            "response_format": {"type": "json_object"},
            "max_completion_tokens": max_tokens,
        }
        request = urllib.request.Request(
            "https://api.groq.com/openai/v1/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "User-Agent": "AI-Macro-Equity-Terminal/1.0",
            },
            method="POST",
        )
        attempted.append(model_id)
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                api_response = json.loads(response.read().decode("utf-8"))
            break
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            last_error = f"Groq model {model_id} HTTP {exc.code}: {body[:450]}"
            if exc.code == 404 or "model_not_found" in body:
                continue
            raise RuntimeError(last_error) from exc
        except Exception as exc:
            last_error = f"Groq model {model_id}: {type(exc).__name__}: {exc}"
            raise RuntimeError(last_error) from exc

    if api_response is None:
        raise RuntimeError(
            f"No configured Groq model was accessible. Tried: {', '.join(attempted)}."
            f" Last error: {last_error or 'model list returned no matching models'}"
        )

    choices = api_response.get("choices") or []
    if not choices:
        raise RuntimeError(f"Groq returned no choices: {str(api_response)[:300]}")
    content = (choices[0].get("message", {}).get("content") or "").strip()
    if not content:
        raise RuntimeError("Groq returned an empty response.")
    if content.startswith("```"):
        content = content.split("\n", 1)[-1]
        if content.endswith("```"):
            content = content[:-3].strip()
    parsed = json.loads(content)
    if isinstance(parsed, dict):
        parsed = parsed.get("results") or parsed.get("analyses") or parsed.get("items")
    return parsed


def analyze_news_batch_groq(articles, target_asset, api_key):
    if not articles:
        return []
    prompt = build_prompt(articles, target_asset, json_shape_hint=True)
    parsed = _groq_json(prompt, api_key, max_tokens=500 + 160 * len(articles))
    return normalize_results(parsed, len(articles), "Groq")


@st.cache_data(ttl=SCORE_CACHE_TTL, show_spinner=False, max_entries=300)
def cached_score_gemini(items, target, version, _api_key):
    articles = [{"title": t, "summary": s} for t, s in items]
    return analyze_news_batch_gemini(articles, target, _api_key)


@st.cache_data(ttl=SCORE_CACHE_TTL, show_spinner=False, max_entries=300)
def cached_score_groq(items, target, version, _api_key):
    articles = [{"title": t, "summary": s} for t, s in items]
    return analyze_news_batch_groq(articles, target, _api_key)


def score_articles(articles, target, gemini_key, groq_key):
    items = tuple((a["title"], a.get("summary", "")) for a in articles)
    errors = []
    if gemini_key:
        try:
            scores = cached_score_gemini(items, target, SCORING_VERSION, gemini_key)
            return scores, "Gemini", errors
        except Exception as exc:
            errors.append(f"Gemini: {type(exc).__name__}: {exc}")
    if groq_key:
        try:
            scores = cached_score_groq(items, target, SCORING_VERSION, groq_key)
            return scores, "Groq (fallback)" if gemini_key else "Groq", errors
        except Exception as exc:
            errors.append(f"Groq: {type(exc).__name__}: {exc}")
    return None, None, errors


# =============================================================================
# 10. Sentiment maths
# =============================================================================
def item_weight(item):
    return IMPACT_WEIGHT.get(item.get("impact"), 1.0) * RELEVANCE_WEIGHT.get(
        item.get("relevance"), 1.0
    )


def summarize(items):
    bulls = sum(x["sentiment"] == "Bullish" for x in items)
    bears = sum(x["sentiment"] == "Bearish" for x in items)
    neutrals = sum(x["sentiment"] == "Neutral" for x in items)
    directional = [x for x in items if x["sentiment"] != "Neutral"]
    wsum = sum(item_weight(x) for x in directional)
    weighted = (
        sum(x["score"] * item_weight(x) for x in directional) / wsum if wsum else 0.0
    )
    all_avg = sum(x["score"] for x in items) / len(items) if items else 0.0
    return {
        "bulls": bulls,
        "bears": bears,
        "neutrals": neutrals,
        "directional": bulls + bears,
        "weighted": weighted,
        "all_avg": all_avg,
    }


def bucket_for(weighted):
    if weighted >= ALERT_THRESHOLD:
        return "Bullish"
    if weighted <= -ALERT_THRESHOLD:
        return "Bearish"
    return "Neutral"


def check_sentiment_flip(key, name, items):
    summary = summarize(items)
    if summary["directional"] < MIN_ALERT_SAMPLE:
        return
    buckets = st.session_state.setdefault("sentiment_buckets", {})
    new_bucket = bucket_for(summary["weighted"])
    old_bucket = buckets.get(key)
    if old_bucket is not None and old_bucket != new_bucket:
        icon = {"Bullish": "🟢", "Bearish": "🔴", "Neutral": "⚪"}[new_bucket]
        st.toast(
            f"{name}: sentiment flipped {old_bucket} → {new_bucket}"
            f" (weighted {summary['weighted']:+.2f})",
            icon=icon,
        )
    buckets[key] = new_bucket


# =============================================================================
# 11. Sidebar
# =============================================================================
def on_watchlist_select(group_name):
    selection = st.session_state.get(f"wl_{group_name}")
    try:
        rows = list(selection["selection"]["rows"])
    except Exception:
        rows = []
    labels = list(ALL_GROUPS[group_name].keys())
    if rows and rows[0] < len(labels):
        st.session_state["group_sel"] = group_name
        st.session_state[f"asset_sel_{group_name}"] = labels[rows[0]]
        st.session_state["custom_sym"] = ""


with st.sidebar:
    st.header("⚙️ Terminal Settings")

    def key_input(label, secret_name):
        typed = st.text_input(label, type="password").strip()
        stored = get_secret(secret_name)
        if not typed and stored:
            st.caption(f"✅ Using {secret_name} from secrets / environment")
        return typed or stored

    gemini_api_key = key_input("Gemini API Key", "GEMINI_API_KEY")
    groq_api_key = key_input("Groq API Key (AI fallback)", "GROQ_API_KEY")
    finnhub_api_key = key_input("Finnhub API Key (Free @ finnhub.io)", "FINNHUB_API_KEY")

    st.subheader("📈 Active Chart & AI Target")
    selected_group = st.selectbox(
        "Market Category", list(ALL_GROUPS.keys()), key="group_sel"
    )
    selected_label = st.selectbox(
        "Select Asset",
        list(ALL_GROUPS[selected_group].keys()),
        key=f"asset_sel_{selected_group}",
    )
    raw_custom = st.text_input(
        "Or type any custom symbol (optional):", key="custom_sym"
    ).strip()
    if raw_custom and not SYMBOL_RE.fullmatch(raw_custom):
        st.error("Symbols may only contain letters, digits and : . - ^ = (max 20).")
        raw_custom = ""
    custom_ticker = raw_custom.upper()

    active_symbol = custom_ticker or ALL_GROUPS[selected_group][selected_label]
    active_name = custom_ticker or selected_label
    active_yf = to_yahoo_symbol(active_symbol)

    headline_count = st.slider("Headlines to Analyze", 4, 30, 9)
    sentiment_filter = st.radio(
        "Display Sentiments:",
        ["Bullish & Bearish Only", "All"],
        index=0,
        horizontal=True,
    )
    refresh_btn = st.button("🔄 Fetch & Score News", **STRETCH)
    if refresh_btn:
        st.session_state["force_refresh"] = True

try:
    init_db()
except Exception as exc:
    st.sidebar.warning(f"Sentiment log unavailable: {exc}")


# =============================================================================
# 12. Native Top Ticker Strip
# =============================================================================
def render_native_ticker_tape():
    quotes = load_quotes(tuple(sym for sym, _ in TAPE_SYMBOLS))
    items_html = []
    for sym, label in TAPE_SYMBOLS:
        q = quotes.get(sym)
        if not q:
            continue
        col = "#10b981" if q["pct"] >= 0 else "#ef4444"
        items_html.append(
            f"<span><b>{html.escape(label)}</b> {q['last']:,.2f} "
            f"<span style='color:{col};font-weight:700;'>({q['pct']:+.2f}%)</span></span>"
        )
    if items_html:
        st.markdown(
            f"<div class='tape-strip'>{''.join(items_html)}</div>",
            unsafe_allow_html=True,
        )


render_native_ticker_tape()


# =============================================================================
# 13. Panels (Watchlist, Macro, Fundamentals, Price Metrics, AI Sentiment)
# =============================================================================
def render_watchlist():
    all_syms = tuple(
        dict.fromkeys(
            to_yahoo_symbol(tv) for group in ALL_GROUPS.values() for tv in group.values()
        )
    )
    quotes = load_quotes(all_syms)
    tabs = st.tabs(list(ALL_GROUPS.keys()))

    def pct_color(v):
        if v is None or pd.isna(v):
            return "color:#94a3b8"
        return "color:#10b981" if v >= 0 else "color:#ef4444"

    for tab, (group_name, items) in zip(tabs, ALL_GROUPS.items()):
        with tab:
            rows = []
            for label, tv_symbol in items.items():
                q = quotes.get(to_yahoo_symbol(tv_symbol))
                rows.append({
                    "Asset": label,
                    "Last": q["last"] if q else None,
                    "1D %": q["pct"] if q else None,
                    "5D %": q["mom5"] if q else None,
                })
            df = pd.DataFrame(rows)
            num_cols = ["Last", "1D %", "5D %"]
            df[num_cols] = df[num_cols].astype(float)

            styler = df.style.format(
                {"Last": "{:,.2f}", "1D %": "{:+.2f}%", "5D %": "{:+.2f}%"},
                na_rep="n/a",
            )
            mapper = getattr(styler, "map", None) or styler.applymap
            styler = mapper(pct_color, subset=["1D %", "5D %"])

            st.dataframe(
                styler,
                hide_index=True,
                key=f"wl_{group_name}",
                on_select=lambda g=group_name: on_watchlist_select(g),
                selection_mode="single-row",
                height=min(38 + 35 * len(df), 380),
                **STRETCH,
            )
    st.caption(
        "Click a row to load it into the chart, indicators and AI panel. "
        "UK prices are in pence."
    )


def render_macro():
    st.subheader("🌍 Macro")
    quotes = load_quotes(tuple(m[1] for m in MACRO))
    for start in range(0, len(MACRO), 2):
        cols = st.columns(2)
        for col, (label, sym, fmt, invert, style) in zip(cols, MACRO[start:start + 2]):
            q = quotes.get(sym)
            if not q:
                col.markdown(metric_card(label, "n/a"), unsafe_allow_html=True)
                continue
            last, chg = q["last"], q["chg"]
            if style == "bp":
                if last > 20:
                    last, chg = last / 10, chg / 10
                sub = f"{chg * 100:+.1f} bp"
            else:
                sub = fmt_pct(q["pct"])
            col.markdown(
                metric_card(label, fmt.format(last), sub, color_for(chg, invert)),
                unsafe_allow_html=True,
            )


def render_price_and_indicators(ctx):
    st.subheader("📈 Technicals & Price Metrics")
    w1, w2 = st.columns(2)
    if ctx.get("ok"):
        ccy = ctx["currency"]
        price_html = fmt_price(ctx["price"], ccy)
        change_html = f"{ctx['change']:+,.2f} ({ctx['pct']:+.2f}%)"
        change_color = color_for(ctx["change"])
        mom_html = fmt_pct(ctx["mom5"]) + " vs 5D ago"
        mom_color = color_for(ctx["mom5"])
    else:
        price_html, change_html, change_color = "n/a", "no data from Yahoo", "#94a3b8"
        mom_html, mom_color = "n/a", "#94a3b8"

    w1.markdown(
        metric_card(
            f"PRICE ({active_name})", price_html, change_html, change_color
        ),
        unsafe_allow_html=True,
    )
    w2.markdown(
        metric_card("5-DAY MOMENTUM", "Rate of Change", mom_html, mom_color),
        unsafe_allow_html=True,
    )
    if not ctx.get("ok"):
        return

    rsi = ctx["rsi"]
    if rsi is None:
        rsi_val, rsi_sub, rsi_col = "n/a", "", "#94a3b8"
    else:
        rsi_val = f"{rsi:.0f}"
        if rsi >= 70:
            rsi_sub, rsi_col = "Overbought", "#ef4444"
        elif rsi <= 30:
            rsi_sub, rsi_col = "Oversold", "#10b981"
        else:
            rsi_sub, rsi_col = "Neutral zone", "#94a3b8"

    rel_vol = ctx["rel_vol"]
    i1, i2, i3, i4 = st.columns(4)
    i1.markdown(metric_card("RSI (14)", rsi_val, rsi_sub, rsi_col), unsafe_allow_html=True)
    i2.markdown(
        metric_card(
            "VOL vs 20D",
            "n/a" if rel_vol is None else f"{rel_vol:.2f}×",
            "last bar partial" if rel_vol is not None else "",
        ),
        unsafe_allow_html=True,
    )
    i3.markdown(
        metric_card("VS 50D MA", fmt_pct(ctx["dist50"], 1), "", color_for(ctx["dist50"])),
        unsafe_allow_html=True,
    )
    i4.markdown(
        metric_card("VS 200D MA", fmt_pct(ctx["dist200"], 1), "", color_for(ctx["dist200"])),
        unsafe_allow_html=True,
    )


def render_sentiment_history(db_symbol, name):
    with st.expander("🕰️ Logged sentiment vs price"):
        try:
            df = load_history(db_symbol)
        except Exception as exc:
            st.caption(f"Sentiment log unavailable: {exc}")
            return
        if df.empty:
            st.caption("Nothing logged yet for this symbol.")
            return

        df["ts"] = df["published_ts"].fillna(df["logged_at"])
        df["date"] = (
            pd.to_datetime(df["ts"], unit="s", utc=True).dt.tz_localize(None).dt.normalize()
        )
        df["w"] = [
            IMPACT_WEIGHT.get(i, 1.0) * RELEVANCE_WEIGHT.get(r, 1.0)
            for i, r in zip(df["impact"], df["relevance"])
        ]
        directional = df[(df["sentiment"] != "Neutral") & (df["w"] > 0)].copy()
        directional["ws"] = directional["score"] * directional["w"]
        daily = directional.groupby("date").agg(
            ws=("ws", "sum"), w=("w", "sum"), n=("score", "size")
        )
        daily["sentiment"] = daily["ws"] / daily["w"]
        daily = daily.reset_index()

        st.caption(
            f"{len(df)} headlines logged for {name} "
            f"({len(directional)} directional) across {df['date'].nunique()} day(s)."
        )
        price = load_price_series(db_symbol)
        if len(daily) >= 1 and not price.empty:
            sent_chart = (
                alt.Chart(daily)
                .mark_bar(opacity=0.65)
                .encode(
                    x=alt.X("date:T", title=None),
                    y=alt.Y(
                        "sentiment:Q",
                        title="Weighted sentiment",
                        scale=alt.Scale(domain=[-5, 5]),
                    ),
                    color=alt.condition(
                        alt.datum.sentiment > 0,
                        alt.value("#10b981"),
                        alt.value("#ef4444"),
                    ),
                    tooltip=["date:T", alt.Tooltip("sentiment:Q", format="+.2f"), "n:Q"],
                )
            )
            price_chart = (
                alt.Chart(price)
                .mark_line(color="#60a5fa")
                .encode(
                    x=alt.X("date:T", title=None),
                    y=alt.Y("close:Q", title="Price", scale=alt.Scale(zero=False)),
                )
            )
            st.altair_chart(
                alt.layer(sent_chart, price_chart)
                .resolve_scale(y="independent")
                .properties(height=220),
                **STRETCH,
            )

        st.download_button(
            "⬇️ Export log (CSV)",
            df.drop(columns=["ts", "w"]).to_csv(index=False),
            file_name=f"{db_symbol}_sentiment_log.csv",
            mime="text/csv",
            key=f"dl_{db_symbol}",
        )


def refresh_news(symbol, name, count, gemini_key, groq_key, finnhub_key):
    state = st.session_state
    for key in ("scored_news", "ai_error", "ai_provider", "provider_errors", "db_error"):
        state.pop(key, None)

    articles, fetch_errors = fetch_news(symbol, count, finnhub_key, target_name=name)
    state["news_errors"] = fetch_errors
    state["news_source_count"] = len(articles)
    state["scored_news"] = []

    if articles:
        scores, provider, provider_errors = score_articles(
            articles, name, gemini_key, groq_key
        )
        state["provider_errors"] = provider_errors
        if scores is not None:
            items = [{**a, **s} for a, s in zip(articles, scores)]
            state["scored_news"] = items
            state["ai_provider"] = provider
            db_symbol = to_yahoo_symbol(symbol)
            try:
                log_headlines(db_symbol, items, provider)
            except Exception as exc:
                state["db_error"] = f"{type(exc).__name__}: {exc}"
            check_sentiment_flip(db_symbol, name, items)
        else:
            state["ai_error"] = "\n\n".join(provider_errors) or (
                "No AI provider was configured. Add a Gemini or Groq API key."
            )
    state["news_fetched_at"] = time.time()


@auto_fragment(NEWS_REFRESH_EVERY)
def render_ai_panel(symbol, name, count, sent_filter, gemini_key, groq_key, finnhub_key):
    state = st.session_state
    st.subheader(f"🤖 AI Sentiment ({name})")

    if not gemini_key and not groq_key:
        st.info(
            "👈 Enter a Gemini API key, a Groq API key, or both in the sidebar."
        )
        return

    fingerprint = hashlib.sha256(
        f"{gemini_key}:{groq_key}:{finnhub_key}".encode()
    ).hexdigest()[:12]
    cache_key = f"{symbol}_{count}_{fingerprint}"

    forced = state.pop("force_refresh", False)
    stale = time.time() - state.get("news_fetched_at", 0) > NEWS_TTL_SEC
    if forced or stale or state.get("cache_key") != cache_key or "scored_news" not in state:
        with st.spinner(f"Fetching news and scoring {name} with AI..."):
            refresh_news(symbol, name, count, gemini_key, groq_key, finnhub_key)
        state["cache_key"] = cache_key

    news_items = state.get("scored_news", [])
    for error in state.get("news_errors", []):
        st.warning(error)

    if state.get("ai_error"):
        st.error("AI analysis failed:\n\n" + state["ai_error"])
    else:
        if state.get("ai_provider") == "Groq (fallback)":
            st.info("Gemini was unavailable; headlines were analysed by Groq.")

    if not news_items:
        st.warning(f"No scored, ticker-specific headlines available for {name}.")
    else:
        summary = summarize(news_items)
        bulls, bears, neutrals = summary["bulls"], summary["bears"], summary["neutrals"]
        directional_total = summary["directional"]

        if sent_filter == "Bullish & Bearish Only":
            display_items = [x for x in news_items if x["sentiment"] != "Neutral"]
            neutral_note = f"Neutral: {neutrals} (hidden)"
        else:
            display_items = news_items
            neutral_note = f"Neutral: {neutrals}"

        bull_pct = round(bulls / directional_total * 100) if directional_total else 0
        bear_pct = 100 - bull_pct if directional_total else 0
        low_conf = directional_total < MIN_DIRECTIONAL_SAMPLE

        sources = ", ".join(sorted({x.get("source", "News") for x in news_items}))
        st.caption(
            f"Analysed {len(news_items)} headlines • AI: {state.get('ai_provider', 'AI')} • "
            f"Sources: {sources} • updated {time_ago(state.get('news_fetched_at'))}"
        )

        m1, m2 = st.columns(2)
        m1.markdown(
            metric_card(
                "BULL : BEAR RATIO",
                f"<b style='color:#10b981'>{bulls}</b> :"
                f" <b style='color:#ef4444'>{bears}</b>",
                f"n = {directional_total} directional"
                + (" (low conf.)" if low_conf else ""),
                "#f59e0b" if low_conf else "#94a3b8",
            ),
            unsafe_allow_html=True,
        )
        m2.markdown(
            metric_card(
                "WEIGHTED AI SCORE",
                f"{summary['weighted']:+.2f} / 5.0",
                f"all avg {summary['all_avg']:+.2f}",
            ),
            unsafe_allow_html=True,
        )

        if directional_total == 0:
            bar_inner = "<div class='ratio-bar-bg' style='background-color:#334155'></div>"
            left_label = "<span style='color:#94a3b8'><b>NO DIRECTIONAL SIGNAL</b></span>"
            right_label = ""
            wrap_style = ""
        else:
            bar_inner = (
                "<div class='ratio-bar-bg'>"
                f"<div class='ratio-bar-bull' style='width:{bull_pct}%'></div></div>"
            )
            left_label = f"<span style='color:#10b981'><b>BULLISH ({bull_pct}%)</b></span>"
            right_label = f"<span style='color:#ef4444'><b>BEARISH ({bear_pct}%)</b></span>"
            wrap_style = "opacity:0.4;filter:grayscale(0.7);" if low_conf else ""
        st.markdown(
            f"""
            <div style="margin:10px 0 14px 0;{wrap_style}">
              <div style="display:flex;justify-content:space-between;font-size:.78rem;margin-bottom:4px;">
                {left_label}
                <span style="color:#94a3b8">{neutral_note}</span>
                {right_label}
              </div>
              {bar_inner}
            </div>
            """,
            unsafe_allow_html=True,
        )

        for item in display_items:
            sentiment = item["sentiment"]
            badge_color = {"Bullish": "#10b981", "Bearish": "#ef4444"}.get(
                sentiment, "#94a3b8"
            )
            link = item.get("link", "")
            safe_link = (
                html.escape(link, quote=True)
                if isinstance(link, str) and link.startswith(("https://", "http://"))
                else "#"
            )
            age = time_ago(item.get("published_ts"))
            age_html = f" • {html.escape(age)}" if age else ""
            st.markdown(
                f"""
                <div class="{sentiment.lower()}">
                  <div style="display:flex;justify-content:space-between;font-size:.75rem;margin-bottom:3px;">
                    <span style="color:{badge_color};font-weight:bold;">
                      {sentiment.upper()} ({item["score"]:+d}) • {html.escape(item["impact"])} impact • {html.escape(item["relevance"])}{age_html}
                    </span>
                    <a href="{safe_link}" target="_blank" rel="noopener noreferrer"
                       style="color:#60a5fa;text-decoration:none;">{html.escape(str(item.get("source", "News")))} ↗</a>
                  </div>
                  <div style="font-weight:600;font-size:.88rem;margin-bottom:3px;">{html.escape(str(item.get("title", "")))}</div>
                  <div style="font-size:.78rem;color:#cbd5e1;">{html.escape(str(item.get("rationale", "")))}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    render_sentiment_history(to_yahoo_symbol(symbol), name)


# =============================================================================
# 13b. Price chart helpers + standalone Left / Right / Center widgets
# =============================================================================
@st.cache_data(ttl=MARKET_TTL_SEC, show_spinner=False)
def load_ohlc(yf_sym, period, interval):
    try:
        df = yf.Ticker(yf_sym).history(period=period, interval=interval)
    except Exception:
        return None, "UTC"
    if df is None or df.empty:
        return None, "UTC"
    df = df.dropna(subset=["Open", "High", "Low", "Close"])
    if df.empty:
        return None, "UTC"
    idx = pd.DatetimeIndex(df.index)
    tz = str(idx.tz) if idx.tz is not None else "UTC"
    if idx.tz is not None:
        idx = idx.tz_localize(None)
    out = df[["Open", "High", "Low", "Close", "Volume"]].astype(float)
    out.index = idx.normalize() if interval == "1d" else idx
    return out[~out.index.duplicated(keep="last")], tz


def compute_levels(daily, n_each=3, window=5):
    if daily is None or len(daily) < 2 * window + 20:
        return []
    highs = daily["High"].to_numpy(dtype=float)
    lows = daily["Low"].to_numpy(dtype=float)
    last = float(daily["Close"].iloc[-1])
    n = len(daily)

    pivots = []
    for i in range(window, n - window):
        if highs[i] >= highs[i - window:i + window + 1].max():
            pivots.append((i, float(highs[i])))
        if lows[i] <= lows[i - window:i + window + 1].min():
            pivots.append((i, float(lows[i])))
    if not pivots:
        return []

    prev_close = daily["Close"].shift(1)
    true_range = pd.concat(
        [
            daily["High"] - daily["Low"],
            (daily["High"] - prev_close).abs(),
            (daily["Low"] - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    atr = float(true_range.tail(14).mean())
    tol = max(0.5 * atr if atr == atr else 0.0, last * 0.004)

    pivots.sort(key=lambda p: p[1])
    clusters, current = [], [pivots[0]]
    for pivot in pivots[1:]:
        mean = sum(p[1] for p in current) / len(current)
        if pivot[1] - mean <= tol:
            current.append(pivot)
        else:
            clusters.append(current)
            current = [pivot]
    clusters.append(current)

    levels = [
        {"price": sum(p[1] for p in c) / len(c), "touches": len(c)}
        for c in clusters
        if len(c) >= 2
    ]
    below = sorted((l for l in levels if l["price"] < last), key=lambda l: -l["price"])
    above = sorted((l for l in levels if l["price"] >= last), key=lambda l: l["price"])
    return [{**l, "kind": "Support"} for l in below[:n_each]] + [
        {**l, "kind": "Resistance"} for l in above[:n_each]
    ]


def price_at(bars, interval, t):
    times = bars.index
    if interval == "1d":
        i = times.searchsorted(t.normalize(), side="right") - 1
        return float(bars["Close"].iloc[i]) if i >= 0 else None
    i = times.searchsorted(t, side="right") - 1
    if i < 0:
        return None
    if t < times[i] + INTERVAL_DELTA[interval]:
        return float(bars["Open"].iloc[i])
    return float(bars["Close"].iloc[i])


def marker_position(bars, interval, dt):
    times = bars.index
    n = len(times)
    i = min(max(times.searchsorted(dt, side="right") - 1, 0), n - 1)
    if interval == "1d":
        return i, times[i], False
    if dt < times[i] + INTERVAL_DELTA[interval]:
        return i, dt, False
    if i + 1 < n:
        return i + 1, times[i + 1], True
    return i, times[i], True


def _wrap(text, width=58):
    return "<br>".join(
        textwrap.wrap(html.escape(str(text or "")), width, break_long_words=False)
    )


def compute_news_rows(hist, bars, tz, interval, show_neutral):
    rows = []
    if hist is None or hist.empty:
        return rows
    times = bars.index
    delta = INTERVAL_DELTA[interval]
    horizons = REACTION_HORIZONS[interval]
    ymin, ymax = float(bars["Low"].min()), float(bars["High"].max())
    offset = (ymax - ymin) * 0.02

    for rec in hist.to_dict("records"):
        sentiment = rec.get("sentiment")
        if sentiment == "Neutral" and not show_neutral:
            continue
        published = rec.get("published_ts")
        exact = published is not None and pd.notna(published)
        ts = published if exact else rec.get("logged_at")
        if ts is None or pd.isna(ts):
            continue
        dt = pd.to_datetime(float(ts), unit="s", utc=True).tz_convert(tz).tz_localize(None)
        base = price_at(bars, interval, dt)
        if base is None:
            continue

        j, x, shifted = marker_position(bars, interval, dt)
        if sentiment == "Bullish":
            y = float(bars["Low"].iloc[j]) - offset
        elif sentiment == "Bearish":
            y = float(bars["High"].iloc[j]) + offset
        else:
            y = base

        rets = {}
        for label, horizon in horizons:
            if interval == "1d":
                target = dt.normalize() + horizon
                available = target <= times[-1]
            else:
                target = dt + horizon
                available = target <= times[-1] + delta
            later = price_at(bars, interval, target) if available else None
            rets[label] = (later / base - 1) * 100 if later else None

        score = int(rec.get("score") or 0)
        impact = rec.get("impact") or "Low"
        relevance = rec.get("relevance") or "Direct"
        size = NEWS_MARKER_SIZE.get(impact, 10) * (0.85 if relevance == "Indirect" else 1.0)
        move_txt = "  ".join(
            f"{lab} {v:+.2f}%" if v is not None else f"{lab} pending"
            for lab, v in rets.items()
        )
        note = ""
        if not exact:
            note = " (time = when logged)"
        elif shifted:
            note = " (outside trading hours: shown at next open)"
        hover = (
            f"<b>{str(sentiment).upper()} {score:+d}</b> · {html.escape(impact)} impact"
            f" · {html.escape(relevance)}<br>{dt:%a %d %b %H:%M}{note}<br>"
            f"{_wrap(rec.get('title'))}<br>"
            + (f"<i>{_wrap(rec.get('rationale'))}</i><br>" if rec.get("rationale") else "")
            + f"Price then: {base:,.2f}<br>{move_txt}"
        )
        rows.append({
            "dt": dt, "x": x, "y": y, "size": size, "hover": hover, "base": base,
            "sentiment": sentiment, "score": score, "impact": impact,
            "relevance": relevance, "title": rec.get("title") or "",
            "link": rec.get("link") or "", "source": rec.get("source") or "",
            "rets": rets,
            "sign": 1 if sentiment == "Bullish" else -1 if sentiment == "Bearish" else 0,
        })
    return rows


def reaction_stats(rows, labels):
    out = []
    for lab in labels:
        moves = [
            r["sign"] * r["rets"][lab]
            for r in rows
            if r["sign"] and r["rets"].get(lab) is not None
        ]
        if not moves:
            continue
        hits = sum(m > 0 for m in moves)
        out.append({
            "Horizon": lab,
            "Signals": len(moves),
            "Hit Rate": f"{hits / len(moves):.0%}",
            "Avg Move": f"{sum(moves) / len(moves):+.2f}%",
        })
    return out


# ---- Upcoming events + AI expected scores -----------------------------------
@st.cache_resource
def _calendar_store():
    return {"events": None}


@st.cache_data(ttl=EVENTS_TTL_SEC, show_spinner=False)
def fetch_economic_calendar():
    store = _calendar_store()
    try:
        events = _download_calendar()
    except Exception:
        if store["events"] is not None:
            return store["events"]
        raise
    store["events"] = events
    return events


def _download_calendar():
    events = []
    for n, url in enumerate(EVENT_FEEDS):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=12) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except Exception:
            if n == 0:
                raise
            continue
        if not isinstance(payload, list):
            continue
        for item in payload:
            if not isinstance(item, dict):
                continue
            ts = parse_published(item.get("date"))
            if ts is None:
                continue
            events.append({
                "title": clean_text(item.get("title"), 80),
                "country": str(item.get("country") or "").upper(),
                "impact": str(item.get("impact") or ""),
                "forecast": clean_text(item.get("forecast"), 30),
                "previous": clean_text(item.get("previous"), 30),
                "actual": clean_text(item.get("actual"), 30),
                "ts": ts,
            })
    return events


def event_when(e):
    if e["time_known"]:
        return f"{e['dt']:%a %d %b %H:%M}"
    return f"{e['dt']:%a %d %b} (TBC)"


def collect_events(yf_sym, ctx, tz):
    now_utc = pd.Timestamp.now(tz="UTC")
    uk = yf_sym.endswith(".L") or yf_sym == "^FTSE"
    countries = {"GBP", "USD"} if uk else {"USD"}
    error = None
    try:
        econ = fetch_economic_calendar()
    except Exception as exc:
        econ, error = [], f"Economic calendar unavailable: {type(exc).__name__}: {exc}"

    macro = []
    for e in econ:
        if e["country"] not in countries or e["impact"] not in ("High", "Medium"):
            continue
        when = pd.to_datetime(e["ts"], unit="s", utc=True)
        if not (
            now_utc - pd.Timedelta(hours=EVENT_PAST_HOURS)
            <= when
            <= now_utc + pd.Timedelta(days=EVENT_HORIZON_DAYS)
        ):
            continue
        macro.append({
            "kind": "Macro",
            "label": f"{e['country']} {e['title']}",
            "dt": when.tz_convert(tz).tz_localize(None),
            "time_known": True,
            "released": when <= now_utc,
            "feed_impact": e["impact"],
            "forecast": e["forecast"],
            "previous": e["previous"],
            "actual": e.get("actual", ""),
            "detail": "",
        })
    macro.sort(key=lambda e: (e["feed_impact"] != "High", e["dt"]))
    events = macro[:MAX_MACRO_EVENTS]

    earnings = ctx.get("earnings") if ctx.get("ok") else None
    if earnings and (earnings - datetime.date.today()).days <= 45:
        eps = ctx.get("eps_est")
        events.append({
            "kind": "Earnings",
            "label": f"{yf_sym} earnings",
            "dt": pd.Timestamp(datetime.datetime.combine(earnings, datetime.time(12, 0))),
            "time_known": False,
            "feed_impact": "High",
            "forecast": "",
            "previous": "",
            "detail": f"EPS consensus {eps:.2f}" if eps is not None else "",
        })
    events.sort(key=lambda e: e["dt"])
    return events, error


EVENT_SCHEMA = {
    "type": "ARRAY",
    "items": {
        "type": "OBJECT",
        "properties": {
            "expected_score": {"type": "INTEGER"},
            "score_if_above": {"type": "INTEGER"},
            "score_if_below": {"type": "INTEGER"},
            "impact": {"type": "STRING", "enum": list(IMPACTS)},
            "rationale": {"type": "STRING"},
        },
        "required": [
            "expected_score", "score_if_above", "score_if_below", "impact", "rationale",
        ],
    },
}


def build_event_prompt(events, target, context, json_shape_hint=False):
    lines = []
    for i, e in enumerate(events, 1):
        parts = [f"{i}. [{e['kind']}] {e['label']} ({e['when']})"]
        if e.get("forecast"):
            parts.append(f"forecast: {e['forecast']}")
        if e.get("previous"):
            parts.append(f"previous: {e['previous']}")
        if e.get("detail"):
            parts.append(e["detail"])
        lines.append(" | ".join(parts))
    shape = ""
    if json_shape_hint:
        shape = (
            "\nReturn exactly one JSON object in this shape:\n"
            '{"results":[{"expected_score":0,"score_if_above":-2,"score_if_below":2,'
            '"impact":"High","rationale":"One concise sentence."}]}\n'
        )
    return f"""You are an objective macro and equity analyst. Below are scheduled events
that have NOT happened yet. For each one, assess how its outcome could move
{target}. Return exactly one result per event, in the same order.
{shape}
Fields:
- expected_score: -5 to +5, the base-case effect on {target}.
- score_if_above: -5 to +5, the effect on {target} if the actual figure comes in
  above forecast (for earnings: beat).
- score_if_below: -5 to +5, the effect if the actual comes in below forecast
  (for earnings: miss).
- impact: Low, Medium or High.
- rationale: one concise sentence on how the event transmits to {target}.

CONTEXT for {target}: {context or "none"}

EVENTS:
{chr(10).join(lines)}
"""


def normalize_event_results(parsed, expected, provider):
    if not isinstance(parsed, list):
        raise ValueError(f"{provider} response did not contain a JSON results list.")
    parsed = parsed[:expected]
    if len(parsed) != expected:
        raise ValueError(f"{provider} scored {len(parsed)} of {expected} events.")

    def clamp(value):
        try:
            return max(-5, min(5, int(value)))
        except (TypeError, ValueError):
            return 0

    out = []
    for item in parsed:
        item = item if isinstance(item, dict) else {}
        impact = str(item.get("impact", "Medium")).strip().title()
        out.append({
            "expected_score": clamp(item.get("expected_score")),
            "score_if_above": clamp(item.get("score_if_above")),
            "score_if_below": clamp(item.get("score_if_below")),
            "ai_impact": impact if impact in IMPACTS else "Medium",
            "rationale": str(item.get("rationale", "")).strip(),
        })
    return out


@st.cache_data(ttl=EVENT_SCORE_TTL, show_spinner=False, max_entries=100)
def cached_score_events(items, target, context, version, _gemini_key, _groq_key):
    keys = ("kind", "label", "when", "forecast", "previous", "detail")
    events = [dict(zip(keys, item)) for item in items]
    errors = []
    if _gemini_key:
        try:
            parsed = _gemini_json(
                build_event_prompt(events, target, context), EVENT_SCHEMA, _gemini_key
            )
            return normalize_event_results(parsed, len(events), "Gemini"), "Gemini"
        except Exception as exc:
            errors.append(f"Gemini: {type(exc).__name__}: {exc}")
    if _groq_key:
        try:
            parsed = _groq_json(
                build_event_prompt(events, target, context, json_shape_hint=True),
                _groq_key,
                max_tokens=500 + 160 * len(events),
            )
            label = "Groq (fallback)" if _gemini_key else "Groq"
            return normalize_event_results(parsed, len(events), "Groq"), label
        except Exception as exc:
            errors.append(f"Groq: {type(exc).__name__}: {exc}")
    raise RuntimeError(" | ".join(errors) or "No AI provider configured.")


def event_context(ctx):
    if not ctx.get("ok"):
        return ""
    bits = []
    if ctx.get("mom5") is not None:
        bits.append(f"5-day move {ctx['mom5']:+.0f}%")
    if ctx.get("rsi") is not None:
        bits.append(f"RSI(14) about {int(round(ctx['rsi'] / 5) * 5)}")
    if ctx.get("dist50") is not None:
        bits.append(f"{ctx['dist50']:+.0f}% vs 50-day average")
    return ", ".join(bits)


def event_color(e):
    score = e.get("resolved_score", e.get("expected_score"))
    if score is None:
        return "#94a3b8"
    if score >= 1:
        return "#10b981"
    if score <= -1:
        return "#ef4444"
    return "#94a3b8" if "resolved_score" in e else "#f59e0b"


def event_hover(e):
    lines = [f"<b>{html.escape(e['label'])}</b>", event_when(e)]
    fp = " · ".join(
        x for x in (
            f"Forecast {e['forecast']}" if e.get("forecast") else "",
            f"Prev {e['previous']}" if e.get("previous") else "",
            e.get("detail") or "",
        ) if x
    )
    if fp:
        lines.append(html.escape(fp))
    if e.get("actual"):
        res = f" → {e['verdict']} ({e['resolved_score']:+d})" if "resolved_score" in e else ""
        lines.append(f"<b>ACTUAL {html.escape(e['actual'])}</b>{res}")
    if "expected_score" in e:
        lines.append(
            f"AI expected {e['expected_score']:+d} · if above {e['score_if_above']:+d}"
            f" · if below {e['score_if_below']:+d}"
        )
        if e.get("rationale"):
            lines.append(f"<i>{_wrap(e['rationale'])}</i>")
    return "<br>".join(lines)


# ---- Figure -----------------------------------------------------------------
def ts_str(t):
    return pd.Timestamp(t).strftime("%Y-%m-%d %H:%M:%S")


def build_rangebreaks(bars, interval):
    idx = bars.index
    breaks = []
    if not (idx.weekday >= 5).any():
        breaks.append({"bounds": ["sat", "mon"]})
    present = set(idx.normalize())
    missing = [
        d.strftime("%Y-%m-%d")
        for d in pd.date_range(idx[0].normalize(), idx[-1].normalize(), freq="D")
        if d.weekday() < 5 and d not in present
    ]
    if missing:
        breaks.append({"values": missing})
    if interval != "1d":
        ends = idx + INTERVAL_DELTA[interval]
        lo = float((idx.hour + idx.minute / 60).min())
        hi = float((ends.hour + ends.minute / 60).max())
        if 0 < hi - lo < 20 and math.ceil(hi) < 24:
            breaks.append({"pattern": "hour", "bounds": [math.ceil(hi), math.floor(lo)]})
    return breaks


def build_chart(bars, interval, news_rows, levels, events, x_end, name, revision):
    has_vol = bool(bars["Volume"].fillna(0).sum() > 0)
    if has_vol:
        fig = make_subplots(
            rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.02,
            row_heights=[0.8, 0.2],
        )
    else:
        fig = make_subplots(rows=1, cols=1)

    ymin, ymax = float(bars["Low"].min()), float(bars["High"].max())
    span = max(ymax - ymin, 1e-9)

    fig.add_trace(
        go.Candlestick(
            x=bars.index, open=bars["Open"], high=bars["High"],
            low=bars["Low"], close=bars["Close"], name=name, showlegend=False,
            increasing_line_color="#10b981", increasing_fillcolor="#10b981",
            decreasing_line_color="#ef4444", decreasing_fillcolor="#ef4444",
        ),
        row=1, col=1,
    )
    if has_vol:
        colors = ["#10b981" if c >= o else "#ef4444" for o, c in zip(bars["Open"], bars["Close"])]
        fig.add_trace(
            go.Bar(x=bars.index, y=bars["Volume"], marker_color=colors,
                   opacity=0.45, showlegend=False, name="Volume"),
            row=2, col=1,
        )

    for lv in levels:
        p = lv["price"]
        if not (ymin - span * 0.1 <= p <= ymax + span * 0.1):
            continue
        color = "#10b981" if lv["kind"] == "Support" else "#ef4444"
        fig.add_shape(
            type="line", xref="paper", x0=0, x1=1, yref="y", y0=p, y1=p,
            line=dict(color=color, width=1, dash="dash"), layer="below",
        )
        fig.add_annotation(
            xref="paper", x=1, yref="y", y=p, xanchor="left", showarrow=False,
            text=f"{'S' if lv['kind'] == 'Support' else 'R'} {p:,.2f} ({lv['touches']}×)",
            font=dict(size=10, color=color),
        )

    for sentiment, color, symbol in (
        ("Bullish", "#10b981", "triangle-up"),
        ("Bearish", "#ef4444", "triangle-down"),
        ("Neutral", "#94a3b8", "circle"),
    ):
        pts = [r for r in news_rows if r["sentiment"] == sentiment]
        if not pts:
            continue
        fig.add_trace(
            go.Scatter(
                x=[r["x"] for r in pts], y=[r["y"] for r in pts], mode="markers",
                name=f"{sentiment} news",
                marker=dict(symbol=symbol, size=[r["size"] for r in pts], color=color,
                            line=dict(width=1, color="#e2e8f0")),
                hovertext=[r["hover"] for r in pts],
                hovertemplate="%{hovertext}<extra></extra>",
            ),
            row=1, col=1,
        )

    if events:
        for e in events:
            fig.add_shape(
                type="line", xref="x", yref="paper", y0=0, y1=1,
                x0=ts_str(e["dt"]), x1=ts_str(e["dt"]),
                line=dict(color=event_color(e), width=1,
                          dash="solid" if e.get("released") else "dot"),
                layer="below",
            )
        fig.add_trace(
            go.Scatter(
                x=[e["dt"] for e in events], y=[ymax + span * 0.07] * len(events),
                mode="markers", name="Upcoming event",
                marker=dict(symbol="diamond", size=12, color=[event_color(e) for e in events],
                            line=dict(width=1, color="#e2e8f0")),
                hovertext=[event_hover(e) for e in events],
                hovertemplate="%{hovertext}<extra></extra>",
            ),
            row=1, col=1,
        )

    fig.update_xaxes(
        range=[ts_str(bars.index[0]), ts_str(x_end)],
        rangeslider_visible=False,
        rangebreaks=build_rangebreaks(bars, interval),
        showspikes=True, spikemode="across", spikethickness=1, spikecolor="#64748b",
        gridcolor="#1e222d",
    )
    fig.update_yaxes(
        side="right", gridcolor="#1e222d",
        showspikes=True, spikemode="across", spikethickness=1, spikecolor="#64748b",
    )
    fig.update_layout(
        template="plotly_dark", paper_bgcolor="#0b0e14", plot_bgcolor="#0b0e14",
        height=540 if has_vol else 460, margin=dict(l=8, r=84, t=28, b=8),
        legend=dict(orientation="h", y=1.04, x=0, font=dict(size=11)),
        hovermode="closest", dragmode="pan", uirevision=revision,
        hoverlabel=dict(align="left", bgcolor="#131722", font_size=12),
    )
    return fig


# =============================================================================
# 13c. Live results, AI trade ideas, fundamentals, money flow / rotation
# =============================================================================
FLOW_UNIVERSE = {
    "Indices": {
        "SPY": "S&P 500", "QQQ": "Nasdaq 100", "IWM": "Russell 2000", "DIA": "Dow",
        "EFA": "Developed ex-US", "EEM": "Emerging mkts", "EWU": "UK",
    },
    "Sectors": {
        "XLK": "Technology", "XLY": "Discretionary", "XLC": "Communication",
        "XLF": "Financials", "XLI": "Industrials", "XLV": "Health care",
        "XLP": "Staples", "XLU": "Utilities", "XLE": "Energy",
        "XLB": "Materials", "XLRE": "Real estate",
    },
    "Bonds": {
        "TLT": "20Y+ Treasuries", "IEF": "7-10Y Treasuries", "SHY": "1-3Y Treasuries",
        "HYG": "High yield", "LQD": "IG credit",
    },
    "Commodities": {"GLD": "Gold", "SLV": "Silver", "USO": "Oil", "DBC": "Broad commodities"},
    "FX / Crypto": {"UUP": "US dollar", "BTC-USD": "Bitcoin"},
}
FLOW_NAMES = {t: n for g in FLOW_UNIVERSE.values() for t, n in g.items()}
FLOW_GROUP = {t: g for g, m in FLOW_UNIVERSE.items() for t in m}
GROUP_COLORS = {
    "Indices": "#60a5fa", "Sectors": "#2dd4bf", "Bonds": "#a78bfa",
    "Commodities": "#facc15", "FX / Crypto": "#f472b6",
}


def parse_num(text):
    if not text:
        return None
    m = re.match(r"\s*([-+]?\d+(?:\.\d+)?)\s*([KMBT]?)", str(text).replace(",", ""), re.I)
    if not m:
        return None
    mult = {"": 1, "K": 1e3, "M": 1e6, "B": 1e9, "T": 1e12}[m.group(2).upper()]
    return float(m.group(1)) * mult


def resolve_event(e):
    if not (e.get("released") and e.get("actual") and "score_if_above" in e):
        return
    actual, forecast = parse_num(e["actual"]), parse_num(e.get("forecast"))
    if actual is None or forecast is None:
        return
    if actual > forecast:
        e["resolved_score"], e["verdict"] = e["score_if_above"], "Above forecast"
    elif actual < forecast:
        e["resolved_score"], e["verdict"] = e["score_if_below"], "Below forecast"
    else:
        e["resolved_score"], e["verdict"] = 0, "In line"


def _dur(secs):
    secs = int(abs(secs))
    d, rem = divmod(secs, 86400)
    h, rem = divmod(rem, 3600)
    m = rem // 60
    return f"{d}d {h}h" if d else f"{h}h {m}m" if h else f"{m}m"


def event_status(e, now_local):
    secs = (e["dt"] - now_local).total_seconds()
    if secs >= 0:
        return f"in {_dur(secs)}"
    if e["kind"] == "Earnings":
        return "today"
    return f"● out {_dur(secs)} ago" if e.get("actual") else f"⏳ awaiting ({_dur(secs)})"


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def load_fundamentals(yf_sym):
    if yf_sym.startswith("^") or "=" in yf_sym:
        return {}
    try:
        info = yf.Ticker(yf_sym).info or {}
    except Exception:
        return {}
    keys = (
        "sector", "industry", "marketCap", "trailingPE", "forwardPE",
        "priceToSalesTrailing12Months", "revenueGrowth", "earningsGrowth",
        "profitMargins", "returnOnEquity", "debtToEquity", "dividendYield",
        "targetMeanPrice", "recommendationKey", "numberOfAnalystOpinions",
    )
    return {k: info[k] for k in keys if info.get(k) is not None}


def atr_of(bars, n=14):
    prev = bars["Close"].shift(1)
    tr = pd.concat(
        [bars["High"] - bars["Low"], (bars["High"] - prev).abs(), (bars["Low"] - prev).abs()],
        axis=1,
    ).max(axis=1)
    val = float(tr.tail(n).mean())
    return val if val == val else 0.0


@st.cache_data(ttl=MARKET_TTL_SEC, show_spinner=False)
def load_flow_frames(tickers):
    try:
        data = yf.download(
            list(tickers), period="6mo", interval="1d", group_by="ticker",
            auto_adjust=True, progress=False, threads=True,
        )
    except Exception:
        return {}
    frames = {}
    for t in tickers:
        try:
            df = data[t][["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Close"]).astype(float)
        except Exception:
            continue
        idx = pd.DatetimeIndex(df.index)
        if idx.tz is not None:
            idx = idx.tz_localize(None)
        df.index = idx.normalize()
        df = df[~df.index.duplicated(keep="last")]
        if len(df) >= 30:
            frames[t] = df
    return frames


def _z(series):
    sd = series.std(ddof=0)
    return (series - series.mean()) / sd if sd and sd == sd else series * 0


def compute_flow(frames):
    spy = frames.get("SPY")
    if spy is None:
        return None, {}
    ref = spy["Close"]

    def ret(c, n):
        return (float(c.iloc[-1]) / float(c.iloc[-1 - n]) - 1) * 100 if len(c) > n else None

    ref_ret = {n: ret(ref, n) for n in (1, 5, 20)}
    rows, rrg = [], {}
    for t, df in frames.items():
        c = df["Close"].reindex(ref.index, method="ffill").dropna()
        if len(c) < 30:
            continue
        r1, r5, r20 = ret(c, 1), ret(c, 5), ret(c, 20)
        rng = (df["High"] - df["Low"]).replace(0, float("nan"))
        mfm = (((df["Close"] - df["Low"]) - (df["High"] - df["Close"])) / rng).fillna(0)
        vol20 = float(df["Volume"].tail(20).sum())
        cmf = float((mfm * df["Volume"]).tail(20).sum() / vol20) if vol20 > 0 else None
        dollar = df["Close"] * df["Volume"]
        base = float(dollar.iloc[-21:-1].mean()) if len(dollar) > 21 else 0.0
        dvr = float(dollar.iloc[-1]) / base if base > 0 else None

        rs = c / ref.reindex(c.index)
        ratio = 100 * rs / rs.rolling(20).mean()
        mom = 100 * ratio / ratio.shift(5)
        pts = [(float(x), float(y)) for x, y in zip(ratio.tail(5), mom.tail(5)) if x == x and y == y]
        quad = "—"
        if pts:
            x, y = pts[-1]
            quad = ("Leading" if y >= 100 else "Weakening") if x >= 100 else (
                "Improving" if y >= 100 else "Lagging"
            )
            if len(pts) >= 2:
                rrg[t] = pts
        rows.append({
            "Ticker": t, "Name": FLOW_NAMES[t], "Group": FLOW_GROUP[t],
            "d1": r1, "d5": r5, "d20": r20,
            "rs5": None if r5 is None else r5 - ref_ret[5],
            "rs20": None if r20 is None else r20 - ref_ret[20],
            "cmf": cmf, "dvr": dvr, "quad": quad,
        })
    if not rows:
        return None, {}
    table = pd.DataFrame(rows)
    num = ["d1", "d5", "d20", "rs5", "rs20", "cmf", "dvr"]
    table[num] = table[num].astype(float)
    table["flow"] = (
        0.4 * _z(table["rs5"]).fillna(0)
        + 0.2 * _z(table["rs20"]).fillna(0)
        + 0.4 * _z(table["cmf"]).fillna(0)
    )
    return table.sort_values("flow", ascending=False).reset_index(drop=True), rrg


def load_flow():
    return compute_flow(load_flow_frames(tuple(FLOW_NAMES)))


def rotation_summary(table):
    def names(frame):
        return ", ".join(f"{r['Name']} ({r['Ticker']})" for r in frame.to_dict("records"))

    flow = table.set_index("Ticker")["flow"]

    def avg(tickers):
        v = flow.reindex(tickers).mean()
        return None if v != v else float(v)

    defensive, cyclical = avg(["XLP", "XLU", "XLV"]), avg(["XLK", "XLY", "XLF", "XLI", "XLC"])
    havens = avg(["GLD", "TLT", "IEF", "UUP"])
    if defensive is None or cyclical is None:
        regime = "Not enough sector data for a rotation read."
    elif defensive - cyclical > 0.5:
        regime = "Defensive tilt: money favouring staples / utilities / health care over cyclicals."
    elif cyclical - defensive > 0.5:
        regime = "Risk-on tilt: money favouring tech / discretionary / financials over defensives."
    else:
        regime = "No clear sector rotation: defensives and cyclicals are roughly balanced."
    if havens is None:
        haven_txt = ""
    elif havens > 0.3:
        haven_txt = "Havens (gold, Treasuries, USD) are attracting flows."
    elif havens < -0.3:
        haven_txt = "Havens (gold, Treasuries, USD) are losing flows."
    else:
        haven_txt = "Havens (gold, Treasuries, USD) look flat."
    return {
        "into": names(table.head(3)), "out": names(table.tail(3).iloc[::-1]),
        "regime": regime, "havens": haven_txt,
    }


def flow_bar_figure(table, column, label):
    data = table.dropna(subset=[column]).sort_values(column, ascending=True)
    values = data[column].tolist()
    pct = column != "flow"
    fig = go.Figure(go.Bar(
        y=[f"{r['Ticker']} · {r['Name']}" for r in data.to_dict("records")],
        x=values, orientation="h",
        marker_color=["#10b981" if v >= 0 else "#ef4444" for v in values],
        text=[f"{v:+.2f}{'%' if pct else ''}" for v in values], textposition="outside",
        hovertext=[f"{r['Group']}" for r in data.to_dict("records")],
        hovertemplate="%{y}<br>" + label + " %{x:+.2f}<br>%{hovertext}<extra></extra>",
    ))
    fig.update_layout(
        template="plotly_dark", paper_bgcolor="#0b0e14", plot_bgcolor="#0b0e14",
        height=max(320, 21 * len(data) + 60), margin=dict(l=8, r=40, t=10, b=8),
        xaxis=dict(gridcolor="#1e222d", zeroline=True, zerolinecolor="#475569", title=label),
        yaxis=dict(tickfont=dict(size=10)), dragmode=False,
    )
    return fig


def rrg_figure(table, rrg):
    pts = [p for v in rrg.values() for p in v]
    xs, ys = [p[0] for p in pts] + [100], [p[1] for p in pts] + [100]
    xr, yr = [min(xs) - 0.4, max(xs) + 0.4], [min(ys) - 0.4, max(ys) + 0.4]
    fig = go.Figure()
    for x0, x1, y0, y1, col in (
        (100, xr[1], 100, yr[1], "rgba(16,185,129,0.08)"),
        (100, xr[1], yr[0], 100, "rgba(245,158,11,0.08)"),
        (xr[0], 100, yr[0], 100, "rgba(239,68,68,0.08)"),
        (xr[0], 100, 100, yr[1], "rgba(96,165,250,0.08)"),
    ):
        fig.add_shape(type="rect", x0=x0, x1=x1, y0=y0, y1=y1, fillcolor=col,
                      line=dict(width=0), layer="below")
    for text, x, y, xa, ya in (
        ("LEADING", 0.99, 0.99, "right", "top"), ("WEAKENING", 0.99, 0.01, "right", "bottom"),
        ("LAGGING", 0.01, 0.01, "left", "bottom"), ("IMPROVING", 0.01, 0.99, "left", "top"),
    ):
        fig.add_annotation(xref="paper", yref="paper", x=x, y=y, text=text, showarrow=False,
                           xanchor=xa, yanchor=ya, font=dict(size=11, color="#64748b"))
    records = {r["Ticker"]: r for r in table.to_dict("records")}
    for group, color in GROUP_COLORS.items():
        tickers = [t for t in records if records[t]["Group"] == group and t in rrg]
        if not tickers:
            continue
        for t in tickers:
            fig.add_trace(go.Scatter(
                x=[p[0] for p in rrg[t]], y=[p[1] for p in rrg[t]], mode="lines",
                line=dict(color=color, width=1), opacity=0.45, showlegend=False, hoverinfo="skip"))
        fig.add_trace(go.Scatter(
            x=[rrg[t][-1][0] for t in tickers], y=[rrg[t][-1][1] for t in tickers],
            mode="markers+text", text=tickers, textposition="top center",
            textfont=dict(size=10, color=color), marker=dict(size=9, color=color), name=group,
            hovertext=[f"{records[t]['Name']} · {records[t]['quad']}" for t in tickers],
            hovertemplate="%{hovertext}<br>RS %{x:.1f} · mom %{y:.1f}<extra></extra>"))
    fig.update_layout(
        template="plotly_dark", paper_bgcolor="#0b0e14", plot_bgcolor="#0b0e14", height=540,
        margin=dict(l=8, r=8, t=10, b=8), legend=dict(orientation="h", y=1.06, x=0),
        xaxis=dict(range=xr, title="Relative strength vs SPY", gridcolor="#1e222d"),
        yaxis=dict(range=yr, title="Momentum of relative strength", gridcolor="#1e222d"),
        dragmode="pan",
    )
    return fig


@auto_fragment(CHART_REFRESH_EVERY)
def render_money_flow():
    st.subheader("💸 Money Flow & Rotation")
    table, rrg = load_flow()
    if table is None or table.empty:
        st.warning("No ETF data from Yahoo Finance right now (SPY is needed as the benchmark).")
        return
    summary = rotation_summary(table)
    st.markdown(
        f"**Flowing into:** {summary['into']}  \n**Flowing out of:** {summary['out']}  \n"
        f"{summary['regime']} {summary['havens']}"
    )

    groups = table.groupby("Group")["flow"].mean()
    cols = st.columns(len(GROUP_COLORS))
    for col, group in zip(cols, GROUP_COLORS):
        v = float(groups.get(group, float("nan")))
        col.markdown(
            metric_card(group.upper(), "n/a" if v != v else f"{v:+.2f}",
                        "net inflow" if v > 0.15 else "net outflow" if v < -0.15 else "neutral",
                        "#94a3b8" if v != v else color_for(v)),
            unsafe_allow_html=True,
        )

    rank_options = {
        "Flow score": "flow", "1D %": "d1", "5D %": "d5", "20D %": "d20",
        "5D vs SPY": "rs5", "Money flow (CMF 20)": "cmf",
    }
    rank_label = st.radio("Rank by", list(rank_options), horizontal=True, key="flow_rank")
    left, right = st.columns(2)
    with left:
        show_plotly(flow_bar_figure(table, rank_options[rank_label], rank_label), key="flow_bars")
    with right:
        show_plotly(rrg_figure(table, rrg), key="flow_rrg")

    shown = table.rename(columns={
        "d1": "1D %", "d5": "5D %", "d20": "20D %", "rs5": "RS 5D", "rs20": "RS 20D",
        "cmf": "CMF(20)", "dvr": "$Vol ×", "flow": "Flow score", "quad": "Quadrant",
    })
    pct_cols = ["1D %", "5D %", "20D %", "RS 5D", "RS 20D"]
    styler = shown.style.format(
        {**{c: "{:+.2f}%" for c in pct_cols}, "CMF(20)": "{:+.3f}", "$Vol ×": "{:.2f}×",
         "Flow score": "{:+.2f}"}, na_rep="n/a",
    )
    styler = style_map(styler, signed_color, pct_cols + ["CMF(20)", "Flow score"])
    st.dataframe(styler, hide_index=True, height=min(38 + 35 * len(shown), 420), **STRETCH)


# ---- Dedicated Left-Column Panels (Fundamentals + News Impact) --------------
def render_fundamentals_panel(yf_sym):
    st.subheader("📊 Fundamentals")
    funda = load_fundamentals(yf_sym)
    if not funda:
        st.caption("Fundamentals apply to individual equities (not indices or FX).")
        return
    labels = {
        "sector": ("Sector", str),
        "marketCap": ("Market Cap", lambda v: f"${v / 1e9:,.2f}B" if v >= 1e9 else f"${v / 1e6:,.1f}M"),
        "trailingPE": ("Trailing P/E", lambda v: f"{v:.2f}"),
        "forwardPE": ("Forward P/E", lambda v: f"{v:.2f}"),
        "revenueGrowth": ("Rev Growth", lambda v: f"{v * 100:+.1f}%"),
        "earningsGrowth": ("EPS Growth", lambda v: f"{v * 100:+.1f}%"),
        "profitMargins": ("Profit Margin", lambda v: f"{v * 100:.1f}%"),
        "returnOnEquity": ("ROE", lambda v: f"{v * 100:.1f}%"),
        "targetMeanPrice": ("Analyst Target", lambda v: f"{v:,.2f}"),
        "recommendationKey": ("Rating", lambda v: str(v).replace("_", " ").upper()),
    }
    cards = [(lbl, fmt(funda[k])) for k, (lbl, fmt) in labels.items() if k in funda]
    for i in range(0, len(cards), 2):
        cols = st.columns(2)
        for col, (lbl, val) in zip(cols, cards[i:i + 2]):
            col.markdown(metric_card(lbl, html.escape(val)), unsafe_allow_html=True)


def render_news_impact_panel(yf_sym, sent_filter):
    st.subheader("📰 News Impact")
    tf_label = st.session_state.get("chart_tf", "1h · 3M")
    period, interval = CHART_TIMEFRAMES.get(tf_label, ("3mo", "1h"))
    bars, tz = load_ohlc(yf_sym, period, interval)
    if bars is None or len(bars) < 2:
        st.caption("No price bars loaded yet.")
        return
    try:
        hist = load_history(yf_sym)
    except Exception:
        hist = None
    news_rows = compute_news_rows(hist, bars, tz, interval, sent_filter == "All")
    labels = [lab for lab, _ in REACTION_HORIZONS[interval]]
    if not news_rows:
        st.caption("No scored headlines fall inside the active chart range yet.")
        return
    stats = reaction_stats(news_rows, labels)
    if stats:
        st.dataframe(pd.DataFrame(stats), hide_index=True, **STRETCH)
    df = pd.DataFrame([
        {
            "Time": r["dt"].strftime("%d %b %H:%M"),
            "AI": r["sentiment"],
            "Score": r["score"],
            "Headline": r["title"],
            **{lab: r["rets"].get(lab) for lab in labels},
        }
        for r in sorted(news_rows, key=lambda r: r["dt"], reverse=True)
    ])
    df[labels] = df[labels].astype(float)
    styler = df.style.format(
        {lab: "{:+.2f}%" for lab in labels},
        na_rep="pending",
    )
    styler = style_map(styler, signed_color, labels)
    styler = style_map(styler, sentiment_color, ["AI"])
    st.dataframe(
        styler,
        hide_index=True,
        height=min(38 + 35 * len(df), 380),
        **STRETCH,
    )


# ---- Dedicated Right-Column Panel (Upcoming Events) -------------------------
def render_upcoming_events_panel(name, yf_sym, gemini_key, groq_key):
    st.subheader("🗓️ Upcoming Events")
    tf_label = st.session_state.get("chart_tf", "1h · 3M")
    period, interval = CHART_TIMEFRAMES.get(tf_label, ("3mo", "1h"))
    _, tz = load_ohlc(yf_sym, period, interval)
    ctx = load_symbol_context(yf_sym)
    now_local = pd.Timestamp.now(tz=tz).tz_localize(None)

    events, event_error = collect_events(yf_sym, ctx, tz)
    if event_error:
        st.warning(event_error)
    if not events:
        st.caption(f"No high/medium-impact events in the next {EVENT_HORIZON_DAYS} days.")
        return

    if gemini_key or groq_key:
        for e in events:
            e["when"] = event_when(e)
        items = tuple(
            (e["kind"], e["label"], e["when"], e["forecast"], e["previous"], e["detail"])
            for e in events
        )
        try:
            scored, _ = cached_score_events(
                items, name, event_context(ctx), EVENT_SCORING_VERSION, gemini_key, groq_key
            )
            for e, s in zip(events, scored):
                e.update(s)
                resolve_event(e)
        except Exception:
            pass

    def num(e, key):
        return f"{e[key]:+d}" if key in e else "—"

    table = pd.DataFrame([
        {
            "When": event_when(e),
            "Event": e["label"],
            "Fcst": e.get("forecast") or "—",
            "Act": e.get("actual") or "—",
            "Exp": num(e, "expected_score"),
            "Above": num(e, "score_if_above"),
            "Below": num(e, "score_if_below"),
        }
        for e in events
    ])

    def score_color(v):
        if not isinstance(v, str) or v == "—":
            return "color:#94a3b8"
        return "color:#10b981" if v.startswith("+") else (
            "color:#ef4444" if v.startswith("-") else "color:#f59e0b"
        )

    styler = style_map(table.style, score_color, ["Exp", "Above", "Below"])
    st.dataframe(
        styler,
        hide_index=True,
        height=min(38 + 35 * len(table), 420),
        **STRETCH,
    )


# ---- AI trade idea ----------------------------------------------------------
IDEA_SCHEMA = {
    "type": "ARRAY",
    "items": {
        "type": "OBJECT",
        "properties": {
            "bias": {"type": "STRING", "enum": ["Long", "Short", "No trade"]},
            "conviction": {"type": "INTEGER"},
            "entry_mode": {"type": "STRING", "enum": ["market", "pullback", "breakout"]},
            "stop_atr": {"type": "NUMBER"},
            "target_rr": {"type": "NUMBER"},
            "thesis": {"type": "STRING"},
            "risks": {"type": "STRING"},
            "invalidation": {"type": "STRING"},
        },
        "required": [
            "bias", "conviction", "entry_mode", "stop_atr", "target_rr",
            "thesis", "risks", "invalidation",
        ],
    },
}


def build_briefing(name, yf_sym, interval, bars, ctx, funda, levels, hist, events,
                   macro_quotes, flow_table, now_local, atr):
    close = bars["Close"]
    last = float(close.iloc[-1])
    lines = [
        f"INSTRUMENT: {name} ({yf_sym}); chart timeframe {interval}; last price {last:,.2f};"
        f" ATR(14) on this timeframe {atr:,.2f} ({atr / last * 100:.2f}% of price)."
    ]
    parts = []
    for n in (5, 20, 50):
        if len(close) > n:
            parts.append(f"{(last / float(close.iloc[-1 - n]) - 1) * 100:+.1f}% over {n} bars")
    for n in (20, 50):
        if len(close) >= n:
            sma = float(close.rolling(n).mean().iloc[-1])
            parts.append(f"{(last / sma - 1) * 100:+.1f}% vs {n}-bar average")
    hi, lo = float(bars["High"].tail(60).max()), float(bars["Low"].tail(60).min())
    parts.append(f"60-bar range {lo:,.2f} to {hi:,.2f}")
    lines.append("TREND/CHART: " + "; ".join(parts) + ".")
    recent = bars.tail(10)
    lines.append("LAST 10 BARS (O/H/L/C): " + "; ".join(
        f"{ts:%d %b %H:%M} {o:,.2f}/{h:,.2f}/{l:,.2f}/{c:,.2f}"
        for ts, o, h, l, c in zip(recent.index, recent["Open"], recent["High"],
                                  recent["Low"], recent["Close"])))
    if ctx.get("ok"):
        bits = [f"1D {ctx['pct']:+.2f}%"]
        if ctx.get("rsi") is not None:
            bits.append(f"RSI(14) {ctx['rsi']:.0f}")
        if ctx.get("dist50") is not None:
            bits.append(f"{ctx['dist50']:+.1f}% vs 50D MA")
        if ctx.get("dist200") is not None:
            bits.append(f"{ctx['dist200']:+.1f}% vs 200D MA")
        if ctx.get("rel_vol") is not None:
            bits.append(f"volume {ctx['rel_vol']:.2f}x its 20D average")
        lines.append("DAILY CONTEXT: " + "; ".join(bits) + ".")
    if funda:
        lines.append("FUNDAMENTALS: " + "; ".join(
            f"{k}={v:.3g}" if isinstance(v, float) else f"{k}={v}" for k, v in funda.items()) + ".")
    near = sorted(levels, key=lambda l: abs(l["price"] - last))[:4]
    if near:
        lines.append("NEARBY LEVELS (daily swing clusters): " + "; ".join(
            f"{l['kind']} {l['price']:,.2f} ({l['touches']} touches)" for l in near) + ".")

    recs, cutoff = [], time.time() - 48 * 3600
    if hist is not None and not hist.empty:
        for r in hist.to_dict("records"):
            ts = r.get("published_ts")
            ts = ts if ts is not None and pd.notna(ts) else r.get("logged_at")
            if ts is not None and pd.notna(ts) and ts >= cutoff:
                recs.append({**r, "ts": float(ts)})
    news_keys = []
    if recs:
        s = summarize(recs)
        lines.append(
            f"NEWS (last 48h, AI-scored for {name}): {len(recs)} headlines, {s['bulls']} bullish /"
            f" {s['bears']} bearish, weighted score {s['weighted']:+.2f} of 5.")
        for r in sorted(recs, key=lambda r: abs(r.get("score") or 0) * item_weight(r),
                        reverse=True)[:6]:
            news_keys.append(f"{r.get('title')}|{r.get('score')}")
            lines.append(
                f"- [{r.get('score'):+d} {r.get('impact')} {r.get('relevance')}, {time_ago(r['ts'])}]"
                f" {r.get('title')} ({r.get('rationale') or 'no rationale'})")

    event_keys = []
    if events:
        lines.append("UPCOMING / RECENT RELEASES:")
        for e in events[:8]:
            txt = f"- {e['label']} ({event_status(e, now_local)})"
            if e.get("forecast"):
                txt += f", forecast {e['forecast']}"
            if e.get("actual"):
                txt += f", ACTUAL {e['actual']}"
            lines.append(txt)
            event_keys.append(f"{e['label']}|{e.get('actual')}")
    if macro_quotes:
        lines.append("MACRO: " + "; ".join(
            f"{label} {q['last']:,.2f} ({q['pct']:+.1f}%)"
            for label, sym, *_ in MACRO if (q := macro_quotes.get(sym))) + ".")
    flow_keys = []
    if flow_table is not None and not flow_table.empty:
        summ = rotation_summary(flow_table)
        lines.append(f"MONEY FLOW: into {summ['into']}; out of {summ['out']}. {summ['regime']}")
        flow_keys = flow_table["Ticker"].head(3).tolist() + flow_table["Ticker"].tail(3).tolist()
    fingerprint = hashlib.md5(
        "|".join(news_keys + event_keys + flow_keys).encode()).hexdigest()[:10]
    return "\n".join(lines), fingerprint


def build_idea_prompt(name, interval, briefing, json_shape_hint=False):
    shape = ""
    if json_shape_hint:
        shape = (
            "\nReturn exactly one JSON object in this shape:\n"
            '{"results":[{"bias":"Long","conviction":3,"entry_mode":"pullback","stop_atr":1.5,'
            '"target_rr":2.5,"thesis":"...","risks":"...","invalidation":"..."}]}\n'
        )
    return f"""You are a disciplined market analyst. Using ONLY the briefing below, decide whether
there is a reasonable trade setup on {name} on the {interval} chart. Return exactly one
result.
{shape}
Fields:
- bias: "Long", "Short" or "No trade".
- conviction: 1 to 5.
- entry_mode: "market", "pullback" or "breakout".
- stop_atr: stop distance in ATR multiples, 0.8 to 3.
- target_rr: target reward-to-risk multiple, 1.5 to 4.
- thesis: at most two sentences citing specific inputs from the briefing.
- risks: one sentence.
- invalidation: one sentence on what would show the idea is wrong.

BRIEFING:
{briefing}
"""


def normalize_idea(parsed):
    if isinstance(parsed, dict):
        parsed = [parsed]
    if not isinstance(parsed, list) or not parsed or not isinstance(parsed[0], dict):
        raise ValueError("AI did not return a trade idea object.")
    p = parsed[0]
    bias = {"long": "Long", "short": "Short"}.get(str(p.get("bias", "")).strip().lower(), "No trade")
    mode = str(p.get("entry_mode", "market")).strip().lower()
    if mode not in ("market", "pullback", "breakout"):
        mode = "market"

    def num(value, lo, hi, default):
        try:
            x = float(value)
        except (TypeError, ValueError):
            x = default
        return max(lo, min(hi, x))

    return {
        "bias": bias,
        "conviction": int(num(p.get("conviction"), 1, 5, 1)),
        "entry_mode": mode,
        "stop_atr": num(p.get("stop_atr"), 0.8, 3, 1.5),
        "target_rr": num(p.get("target_rr"), 1.5, 4, 2.0),
        "thesis": str(p.get("thesis", "")).strip(),
        "risks": str(p.get("risks", "")).strip(),
        "invalidation": str(p.get("invalidation", "")).strip(),
    }


def build_trade_plan(idea, price, atr, levels):
    if idea["bias"] == "No trade" or not atr or atr <= 0:
        return None
    d = 1 if idea["bias"] == "Long" else -1
    supports = sorted((l["price"] for l in levels if l["kind"] == "Support"), reverse=True)
    resist = sorted(l["price"] for l in levels if l["kind"] == "Resistance")
    own, against = (supports, resist) if d > 0 else (resist, supports)

    mode = idea["entry_mode"]
    if mode == "pullback":
        cands = [p for p in own if 0.3 * atr <= abs(price - p) <= 3 * atr]
        entry, otype = (cands[0] if cands else price - d * 0.5 * atr), "limit"
    elif mode == "breakout":
        cands = [p for p in against if 0.1 * atr <= abs(p - price) <= 3 * atr]
        entry, otype = (cands[0] + d * 0.1 * atr if cands else price + d * 0.5 * atr), "stop"
    else:
        entry, otype = price, "market"

    sl = entry - d * idea["stop_atr"] * atr
    behind = [p for p in own if 0.8 * atr <= (entry - p) * d <= 3 * atr]
    structural = False
    if behind:
        sl, structural = behind[0] - d * 0.15 * atr, True
    risk = abs(entry - sl)
    rr = idea["target_rr"]
    tp = entry + d * rr * risk
    ahead = [p for p in against if (p - entry) * d > 0.5 * risk]
    capped = False
    if ahead and 1.2 * risk <= (ahead[0] - entry) * d < rr * risk:
        tp, capped = ahead[0] - d * 0.1 * atr, True
    return {
        "d": d, "entry": entry, "sl": sl, "tp": tp, "otype": otype, "risk": risk,
        "rr": abs(tp - entry) / risk, "structural_stop": structural, "target_capped": capped,
    }


@st.cache_data(ttl=IDEA_TTL_SEC, show_spinner=False, max_entries=60)
def cached_trade_idea(symbol, interval, fingerprint, nonce, bucket, version,
                      _briefing, _snap, _gemini_key, _groq_key):
    attempts = []
    if _gemini_key:
        attempts.append(("Gemini", lambda: _gemini_json(
            build_idea_prompt(_snap["name"], interval, _briefing), IDEA_SCHEMA, _gemini_key)))
    if _groq_key:
        attempts.append(("Groq (fallback)" if _gemini_key else "Groq", lambda: _groq_json(
            build_idea_prompt(_snap["name"], interval, _briefing, json_shape_hint=True),
            _groq_key, max_tokens=900)))
    errors = []
    for label, call in attempts:
        try:
            idea = normalize_idea(call())
            break
        except Exception as exc:
            errors.append(f"{label}: {type(exc).__name__}: {exc}")
    else:
        raise RuntimeError(" | ".join(errors) or "No AI provider configured.")
    return {
        "idea": idea,
        "plan": build_trade_plan(idea, _snap["price"], _snap["atr"], _snap["levels"]),
        "provider": label, "issued_at": time.time(), "price": _snap["price"],
    }


def plan_status(plan, bars, tz, interval, issued_at):
    issued = pd.to_datetime(issued_at, unit="s", utc=True).tz_convert(tz).tz_localize(None)
    sub = bars[bars.index + INTERVAL_DELTA[interval] > issued]
    d, entry, sl, tp = plan["d"], plan["entry"], plan["sl"], plan["tp"]
    state = "open" if plan["otype"] == "market" else "waiting"
    first = True
    for hi, lo in zip(sub["High"], sub["Low"]):
        if state == "waiting":
            hit = (lo <= entry) if (plan["otype"] == "limit") == (d > 0) else (hi >= entry)
            if hit:
                state = "open"
            first = False
            continue
        if state == "open" and not first:
            stopped = lo <= sl if d > 0 else hi >= sl
            target = hi >= tp if d > 0 else lo <= tp
            if stopped:
                return "stopped", -1.0
            if target:
                return "target", plan["rr"]
        first = False
    if state == "waiting":
        return "waiting", None
    last = float(bars["Close"].iloc[-1])
    return "open", (last - entry) * d / plan["risk"]


def add_trade_overlay(fig, plan, idea, bars, x_end):
    d, entry, sl, tp = plan["d"], plan["entry"], plan["sl"], plan["tp"]
    x0, x1 = ts_str(bars.index[-1]), ts_str(x_end)
    color = "#10b981" if d > 0 else "#ef4444"
    for y0, y1, fill in ((entry, tp, "rgba(16,185,129,0.14)"), (entry, sl, "rgba(239,68,68,0.14)")):
        fig.add_shape(type="rect", xref="x", yref="y", x0=x0, x1=x1, y0=y0, y1=y1,
                      fillcolor=fill, line=dict(width=0), layer="below")
    for y, col, label in (
        (entry, "#e2e8f0", f"ENTRY ({plan['otype']}) {entry:,.2f}"),
        (sl, "#ef4444", f"SL {sl:,.2f}"),
        (tp, "#10b981", f"TP {tp:,.2f} · {plan['rr']:.1f}R"),
    ):
        fig.add_shape(type="line", xref="x", yref="y", x0=x0, x1=x1, y0=y, y1=y,
                      line=dict(color=col, width=1.5), layer="below")
        fig.add_annotation(xref="x", yref="y", x=x1, y=y, xanchor="right", yanchor="bottom",
                           text=label, showarrow=False, font=dict(size=11, color=col),
                           bgcolor="rgba(11,14,20,0.75)")
    fig.add_annotation(
        xref="x", yref="y", x=x0, y=entry, ax=0, ay=80 * d, axref="pixel", ayref="pixel",
        text=f"<b>{'▲ LONG' if d > 0 else '▼ SHORT'} · {idea['conviction']}/5</b>",
        showarrow=True, arrowhead=2, arrowsize=1.8, arrowwidth=5, arrowcolor=color,
        font=dict(size=15, color=color), bgcolor="rgba(11,14,20,0.85)", bordercolor=color,
    )
    hover = (f"<b>AI {idea['bias'].upper()} idea ({idea['conviction']}/5)</b><br>"
             f"{_wrap(idea['thesis'])}<br><i>Invalidation: {_wrap(idea['invalidation'])}</i>")
    fig.add_trace(go.Scatter(
        x=[ts_str(bars.index[-1])] * 3, y=[tp, entry, sl], mode="markers", showlegend=False,
        marker=dict(size=7, color=["#10b981", "#e2e8f0", "#ef4444"]),
        hovertext=[hover] * 3, hovertemplate="%{hovertext}<extra></extra>"), row=1, col=1)


def render_idea_card(res, err, bars, tz, interval):
    if err:
        st.caption(f"🎯 AI trade idea unavailable: {err}")
    if not res:
        return
    idea, plan = res["idea"], res["plan"]
    issued = pd.to_datetime(res["issued_at"], unit="s", utc=True).tz_convert(tz)
    head = (f"{idea['bias'].upper()} · conviction {idea['conviction']}/5"
            if plan else "NO TRADE")
    st.markdown(
        f"**🎯 AI trade idea — {head}**  \n<small>issued {issued:%H:%M} ({tz}) at"
        f" {res['price']:,.2f} · {time_ago(res['issued_at'])} · {res['provider']}</small>",
        unsafe_allow_html=True)
    if plan:
        status, r_mult = plan_status(plan, bars, tz, interval, res["issued_at"])
        label = {
            "waiting": "⏳ Waiting for entry",
            "open": f"🟢 In trade ({r_mult:+.2f}R)" if r_mult is not None else "🟢 In trade",
            "target": f"✅ Target hit (+{plan['rr']:.1f}R)", "stopped": "❌ Stopped out (−1R)",
        }[status]
        c1, c2, c3, c4 = st.columns(4)
        c1.markdown(metric_card(f"ENTRY ({plan['otype']})", f"{plan['entry']:,.2f}", label),
                    unsafe_allow_html=True)
        c2.markdown(metric_card("STOP LOSS", f"{plan['sl']:,.2f}",
                                f"{(plan['sl'] / plan['entry'] - 1) * 100:+.2f}%", "#ef4444"),
                    unsafe_allow_html=True)
        c3.markdown(metric_card("TAKE PROFIT", f"{plan['tp']:,.2f}",
                                f"{(plan['tp'] / plan['entry'] - 1) * 100:+.2f}%", "#10b981"),
                    unsafe_allow_html=True)
        c4.markdown(metric_card("REWARD : RISK", f"{plan['rr']:.1f} : 1",
                                "low R:R" if plan["rr"] < 1.2 else ""),
                    unsafe_allow_html=True)
    st.markdown(f"**Why:** {html.escape(idea['thesis'])}  \n**Risk:** {html.escape(idea['risks'])}"
                f"  \n**Invalid if:** {html.escape(idea['invalidation'])}")
    if plan:
        notes = [f"Entry type: {idea['entry_mode']}."]
        notes.append("Stop sits just beyond the nearest support/resistance." if plan["structural_stop"]
                     else f"Stop = {idea['stop_atr']:.1f} × ATR.")
        if plan["target_capped"]:
            notes.append("Target capped just before the next level.")
        st.caption(" ".join(notes))


@auto_fragment(CHART_REFRESH_EVERY)
def render_chart_panel(name, yf_sym, sent_filter, gemini_key, groq_key):
    """Center Column: Plotly Chart + AI Trade Card + Money Flow & Rotation directly below."""
    c1, c2, c3, c4 = st.columns([1.25, 1, 1, 1])
    tf_label = c1.selectbox("Timeframe", list(CHART_TIMEFRAMES), index=2, key="chart_tf")
    show_levels = c2.checkbox("Support / resistance", value=True, key="chart_sr")
    show_events = c3.checkbox("Upcoming events", value=True, key="chart_ev")
    show_idea = c4.checkbox("AI trade idea", value=True, key="chart_idea")
    period, interval = CHART_TIMEFRAMES[tf_label]

    bars, tz = load_ohlc(yf_sym, period, interval)
    if bars is None or len(bars) < 2:
        st.warning(
            f"No {interval} price data from Yahoo Finance for {yf_sym}."
            " Try a longer timeframe or check the symbol."
        )
        return

    ctx = load_symbol_context(yf_sym)
    delta = INTERVAL_DELTA[interval]
    now_local = pd.Timestamp.now(tz=tz).tz_localize(None)

    daily, _ = load_ohlc(yf_sym, "1y", "1d")
    all_levels = compute_levels(daily)
    levels = all_levels if show_levels else []

    events, _ = collect_events(yf_sym, ctx, tz)
    if events and (gemini_key or groq_key):
        for e in events:
            e["when"] = event_when(e)
        items = tuple(
            (e["kind"], e["label"], e["when"], e["forecast"], e["previous"], e["detail"])
            for e in events
        )
        try:
            scored, _ = cached_score_events(
                items, name, event_context(ctx), EVENT_SCORING_VERSION, gemini_key, groq_key
            )
            for e, s in zip(events, scored):
                e.update(s)
                resolve_event(e)
        except Exception:
            pass

    chart_events = []
    if show_events:
        limit = now_local + EVENT_LOOKAHEAD[interval]
        chart_events = [e for e in events if e["dt"] <= limit]

    x_end = bars.index[-1] + delta * (6 if interval == "1d" else 10)
    if chart_events:
        x_end = max(x_end, max(e["dt"] for e in chart_events) + delta * 2)

    try:
        hist = load_history(yf_sym)
    except Exception:
        hist = None
    news_rows = compute_news_rows(hist, bars, tz, interval, sent_filter == "All")

    idea_res, idea_err = None, None
    if show_idea and (gemini_key or groq_key):
        funda = load_fundamentals(yf_sym)
        macro_quotes = load_quotes(tuple(m[1] for m in MACRO))
        flow_table, _ = load_flow()
        atr_val = atr_of(bars)
        briefing, fp = build_briefing(
            name, yf_sym, interval, bars, ctx, funda, all_levels, hist, events,
            macro_quotes, flow_table, now_local, atr_val,
        )
        snap = {
            "name": name,
            "price": float(bars["Close"].iloc[-1]),
            "atr": atr_val,
            "levels": all_levels,
        }
        bucket = int(time.time() // IDEA_BUCKET_SEC)
        try:
            idea_res = cached_trade_idea(
                yf_sym, interval, fp, 0, bucket, IDEA_VERSION,
                briefing, snap, gemini_key, groq_key,
            )
        except Exception as exc:
            idea_err = f"{type(exc).__name__}: {exc}"

    fig = build_chart(
        bars, interval, news_rows, levels, chart_events, x_end, name,
        revision=f"{yf_sym}-{interval}",
    )
    if show_idea and idea_res and idea_res.get("plan"):
        add_trade_overlay(fig, idea_res["plan"], idea_res["idea"], bars, x_end)

    show_plotly(fig, key="price_chart")
    st.caption(
        "▲/▼ AI-scored headlines (hover any arrow for headline, score & rationale) • "
        "🎯 AI position overlay (Entry / SL / TP) • dashed lines = support/resistance • "
        "◆ upcoming event. Scroll to pan horizontally."
    )

    if show_idea:
        render_idea_card(idea_res, idea_err, bars, tz, interval)

    st.divider()
    render_price_and_indicators(ctx)
    st.divider()
    render_money_flow()


# =============================================================================
# 14. Main 3-column Single-Page Bento Layout (Zero Tabs/Toggles)
# =============================================================================
col_watch, col_chart, col_ai = st.columns([0.85, 1.75, 1.05])

with col_ai:
    render_ai_panel(
        active_symbol,
        active_name,
        headline_count,
        sentiment_filter,
        gemini_api_key,
        groq_api_key,
        finnhub_api_key,
    )
    st.divider()
    render_upcoming_events_panel(active_name, active_yf, gemini_api_key, groq_api_key)

with col_watch:
    st.subheader("📋 Watchlists & Momentum")
    render_watchlist()
    render_macro()
    st.divider()
    render_fundamentals_panel(active_yf)
    st.divider()
    render_news_impact_panel(active_yf, sentiment_filter)

with col_chart:
    render_chart_panel(
        active_name, active_yf, sentiment_filter, gemini_api_key, groq_api_key
    )