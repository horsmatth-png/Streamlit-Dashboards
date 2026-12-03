import html
import json
import os
import re
import xml.etree.ElementTree as ET
import requests
import pandas as pd
import streamlit as st
from groq import Groq

st.set_page_config(
    page_title="FPL Fixture & Transfer Hub",
    page_icon="⚽",
    layout="wide",
    initial_sidebar_state="expanded",
)

BASE_URL = "https://fantasy.premierleague.com/api"
NEWS_RSS_URL = "https://feeds.bbci.co.uk/sport/football/rss.xml"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
}

CLUB_COLORS = {
    "ARS": ("#EF0107", "#FFFFFF"),
    "AVL": ("#670E36", "#95BFE5"),
    "BOU": ("#DA291C", "#000000"),
    "BRE": ("#E30613", "#FFFFFF"),
    "BHA": ("#0057B8", "#FFFFFF"),
    "BUR": ("#6C1D45", "#99D6EA"),
    "CHE": ("#034694", "#FFFFFF"),
    "CRY": ("#1B458F", "#C4122E"),
    "EVE": ("#003399", "#FFFFFF"),
    "FUL": ("#FFFFFF", "#111111"),
    "IPS": ("#0057B8", "#FFFFFF"),
    "LEI": ("#003090", "#FDBE11"),
    "LEE": ("#FFCD00", "#1D428A"),
    "LIV": ("#C8102E", "#FFFFFF"),
    "MCI": ("#6CABDD", "#FFFFFF"),
    "MUN": ("#DA291C", "#FFFFFF"),
    "NEW": ("#241F20", "#FFFFFF"),
    "NFO": ("#DD0000", "#FFFFFF"),
    "SHU": ("#EE2737", "#FFFFFF"),
    "SOU": ("#D71920", "#FFFFFF"),
    "SUN": ("#EB172B", "#FFFFFF"),
    "TOT": ("#FFFFFF", "#132257"),
    "WHU": ("#7A263A", "#1BB1E7"),
    "WOL": ("#FDB913", "#231F20"),
}

FDR_COLORS = {
    1: ("#1F9D55", "#FFFFFF"),
    2: ("#8EDC6E", "#0B1B3A"),
    3: ("#E8EAEE", "#0B1B3A"),
    4: ("#F5A25D", "#0B1B3A"),
    5: ("#E5484D", "#FFFFFF"),
}

FALLBACK_GROQ_MODELS = [
    "llama-3.1-8b-instant",
    "openai/gpt-oss-20b",
    "openai/gpt-oss-120b",
]

VALID_FORMATIONS = [
    (3, 4, 3),
    (3, 5, 2),
    (4, 3, 3),
    (4, 4, 2),
    (4, 5, 1),
    (5, 3, 2),
    (5, 4, 1),
]

SQUAD_QUOTAS = {"GKP": 2, "DEF": 5, "MID": 5, "FWD": 3}

THEME_CSS = """
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');
:root {
  --navy: #0B1B3A;
  --navy-2: #12295A;
  --green: #00B86B;
  --green-dark: #009A59;
  --bg: #FFFFFF;
  --panel: #F5F7FA;
  --border: #E3E8EF;
  --muted: #64748B;
}
html, body, .stApp, [class*="css"] { font-family: 'Inter', -apple-system, 'Segoe UI', sans-serif; }
.stApp { background: var(--bg); color: var(--navy); }
#MainMenu, footer, [data-testid="stDecoration"] { display: none !important; visibility: hidden; }

header[data-testid="stHeader"] {
  background: rgba(255, 255, 255, 0.95) !important;
  backdrop-filter: blur(6px);
  z-index: 99 !important;
  visibility: visible !important;
}
[data-testid="stSidebarCollapsedControl"],
[data-testid="stSidebarCollapseButton"],
button[data-testid="stBaseButton-header"],
button[data-testid="stBaseButton-headerNoPadding"] {
  display: flex !important;
  visibility: visible !important;
  opacity: 1 !important;
  z-index: 100 !important;
  color: #0B1B3A !important;
  background: #FFFFFF !important;
  border: 1px solid #E3E8EF !important;
  border-radius: 999px !important;
  box-shadow: 0 2px 8px rgba(11, 27, 58, 0.14) !important;
}

.block-container { max-width: 1280px; padding-top: 2.2rem; padding-bottom: 4rem; }
h1, h2, h3, h4 { color: var(--navy); letter-spacing: -0.02em; font-weight: 800; }
h3 { font-size: 1.35rem !important; margin-top: 1.4rem; }
[data-testid="stCaptionContainer"] { color: var(--muted); }
[data-testid="stSidebar"] { background: var(--panel); border-right: 1px solid var(--border); z-index: 98 !important; }
[data-testid="stSidebar"] h2, [data-testid="stSidebar"] h3 { font-size: 1.05rem !important; font-weight: 800; }
.stTabs [data-baseweb="tab-list"] { gap: 6px; border-bottom: 1px solid var(--border); }
.stTabs [data-baseweb="tab"] { font-weight: 600; color: var(--muted); padding: 12px 18px; height: auto; }
.stTabs [aria-selected="true"] { color: var(--navy); }
.stTabs [data-baseweb="tab-highlight"] { background: var(--green); height: 3px; }
.stTabs [data-baseweb="tab-border"] { background: transparent; }
button[data-testid="stBaseButton-primary"], .stButton button[kind="primary"] {
  background: var(--green); border: none; color: #fff; border-radius: 999px; font-weight: 700; padding: 0.55rem 1.2rem;
}
button[data-testid="stBaseButton-primary"]:hover, .stButton button[kind="primary"]:hover { background: var(--green-dark); color: #fff; }
[data-testid="stDataFrame"] { border: 1px solid var(--border); border-radius: 12px; overflow: hidden; }
[data-testid="stVerticalBlockBorderWrapper"] { border-radius: 14px; border-color: var(--border); }
.ffh-nav { display: flex; align-items: center; justify-content: space-between; padding: 14px 4px; border-bottom: 1px solid var(--border); margin-bottom: 18px; }
.ffh-brand { display: flex; align-items: center; gap: 10px; font-weight: 800; font-size: 18px; color: var(--navy); letter-spacing: -0.02em; }
.ffh-mark { width: 34px; height: 34px; border-radius: 10px; background: var(--navy); color: var(--green); display: flex; align-items: center; justify-content: center; font-weight: 800; font-size: 14px; }
.ffh-links { display: flex; gap: 22px; font-weight: 600; font-size: 14px; color: var(--muted); }
.ffh-links .on { color: var(--navy); box-shadow: inset 0 -3px 0 var(--green); padding-bottom: 6px; }
.ffh-cta { display: flex; gap: 10px; align-items: center; }
.ffh-pill { padding: 8px 16px; border-radius: 999px; font-weight: 700; font-size: 13px; }
.ffh-pill.ghost { border: 1px solid var(--border); color: var(--navy); }
.ffh-pill.solid { background: var(--green); color: #fff; }
.ffh-hero { background: linear-gradient(120deg, var(--navy) 0%, var(--navy-2) 60%, #0F3B6E 100%); color: #fff; border-radius: 20px; padding: 34px 38px; margin-bottom: 22px; position: relative; overflow: hidden; }
.ffh-hero:after { content: ''; position: absolute; right: -60px; top: -60px; width: 280px; height: 280px; border-radius: 50%; background: radial-gradient(circle, rgba(0,184,107,0.45), rgba(0,184,107,0) 70%); }
.ffh-eyebrow { color: var(--green); font-weight: 800; font-size: 12px; letter-spacing: 0.12em; text-transform: uppercase; margin-bottom: 10px; }
.ffh-hero h1 { color: #fff; font-size: 38px; line-height: 1.1; margin: 0 0 10px 0; padding: 0; }
.ffh-hero p { color: #CBD5E1; font-size: 16px; margin: 0; max-width: 560px; }
.ffh-stats { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; margin: 6px 0 22px 0; }
.ffh-stat { background: #fff; border: 1px solid var(--border); border-radius: 14px; padding: 16px 18px; box-shadow: 0 1px 2px rgba(11,27,58,0.04); }
.ffh-stat-label { font-size: 12px; font-weight: 700; color: var(--muted); text-transform: uppercase; letter-spacing: 0.06em; }
.ffh-stat-value { font-size: 28px; font-weight: 800; color: var(--navy); margin-top: 4px; }
.ffh-stat-sub { font-size: 12px; color: var(--muted); margin-top: 2px; }
.ffh-section { display: flex; align-items: baseline; gap: 12px; margin: 26px 0 10px 0; }
.ffh-section h3 { margin: 0; }
.ffh-section span { color: var(--muted); font-size: 14px; }
.ffh-ticker-wrap { overflow-x: auto; border: 1px solid var(--border); border-radius: 14px; background: #fff; }
.ffh-ticker { border-collapse: separate; border-spacing: 3px; width: 100%; font-size: 12px; }
.ffh-ticker th { font-weight: 700; color: var(--muted); padding: 8px 6px; text-align: center; font-size: 11px; text-transform: uppercase; letter-spacing: 0.05em; }
.ffh-ticker td.team { font-weight: 800; color: var(--navy); padding: 6px 10px; white-space: nowrap; text-align: left; }
.ffh-ticker td.team small { color: var(--muted); font-weight: 500; margin-left: 6px; }
.ffh-ticker td.fx { text-align: center; padding: 0; min-width: 78px; }
.ffh-cell { display: flex; flex-direction: column; justify-content: center; gap: 2px; }
.ffh-chip { padding: 8px 6px; border-radius: 6px; font-weight: 700; white-space: nowrap; }
.ffh-chip.blank { background: #F1F5F9; color: #94A3B8; }
.ffh-legend { display: flex; gap: 8px; align-items: center; margin: 10px 0 0 2px; font-size: 12px; color: var(--muted); }
.ffh-legend .sw { padding: 3px 10px; border-radius: 6px; font-weight: 700; }
.ffh-rating { display: grid; grid-template-columns: 250px minmax(0, 1fr); gap: 28px; background: #fff; border: 1px solid var(--border); border-radius: 16px; padding: 22px 26px; margin-bottom: 22px; box-shadow: 0 1px 2px rgba(11,27,58,0.04); }
.ffh-gauge { text-align: center; }
.ffh-grade { font-weight: 800; font-size: 15px; margin-top: -4px; }
.ffh-proj { font-weight: 700; color: var(--green-dark); font-size: 13px; margin-top: 6px; }
.ffh-proj.muted { color: var(--muted); font-weight: 600; }
.ffh-gauge-sub { font-size: 12px; color: var(--muted); margin-top: 8px; line-height: 1.5; }
.ffh-impact-title { font-weight: 800; font-size: 15px; margin-bottom: 8px; }
.ffh-row { display: flex; align-items: center; gap: 14px; margin: 10px 0; }
.ffh-row-label { flex: 0 0 36%; min-width: 0; display: flex; flex-direction: column; }
.ffh-row-label b { font-size: 13px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.ffh-row-label small { font-size: 11px; color: var(--muted); }
.ffh-track { flex: 1; height: 18px; background: #EEF2F6; border-radius: 999px; display: flex; overflow: hidden; }
.ffh-fill { background: var(--navy); height: 100%; }
.ffh-gain { background: var(--green); height: 100%; min-width: 3px; }
.ffh-row-val { flex: 0 0 88px; font-weight: 800; font-size: 14px; text-align: right; }
.ffh-row-val em { font-style: normal; color: var(--green-dark); font-size: 12px; margin-left: 6px; }
.ffh-row.total { border-top: 1px dashed var(--border); padding-top: 12px; margin-top: 14px; }
.ffh-row.total .ffh-row-label b { color: var(--green-dark); }
.ffh-foot { font-size: 11px; color: var(--muted); margin-top: 14px; line-height: 1.5; }
.ffh-news-card { background: #fff; border: 1px solid var(--border); border-radius: 12px; padding: 12px 16px; margin-bottom: 10px; }
.ffh-news-title { font-weight: 700; font-size: 14px; color: var(--navy); }
.ffh-news-meta { font-size: 12px; color: var(--muted); margin-top: 3px; }
@media (max-width: 900px) { .ffh-rating { grid-template-columns: 1fr; } .ffh-stats { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 768px) {
  .ffh-nav { flex-wrap: wrap; gap: 10px; }
  .ffh-links { gap: 12px; font-size: 13px; flex-wrap: wrap; }
  .ffh-hero { padding: 24px 20px; }
  .ffh-hero h1 { font-size: 28px; }
}
"""


def get_default_groq_key() -> str:
    try:
        val = st.secrets.get("GROQ_API_KEY", "")
        if val:
            return str(val).strip()
    except Exception:
        pass
    return os.environ.get("GROQ_API_KEY", "").strip()


def compact_html(html_str: str) -> str:
    return re.sub(r">\s+<", "><", html_str).strip()


def inject_theme():
    css = re.sub(r"\s+", " ", THEME_CSS).strip()
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)


def fdr_style(fdr) -> tuple:
    try:
        return FDR_COLORS.get(int(fdr), FDR_COLORS[3])
    except (TypeError, ValueError):
        return FDR_COLORS[3]


def render_nav(gw: int, league_mode: str = "Chasing") -> str:
    mode_badge = "Catch-Up Mode" if league_mode == "Chasing" else "Protect Lead"
    return compact_html(
        f"""
<div class="ffh-nav">
  <div class="ffh-brand"><div class="ffh-mark">FPL</div>Fixture &amp; Transfer Hub</div>
  <div class="ffh-links">
    <span class="on">My Team</span><span>Fixture Ticker</span><span>Player Explorer</span>
  </div>
  <div class="ffh-cta"><span class="ffh-pill ghost">GW{gw}</span><span class="ffh-pill solid">{html.escape(mode_badge)}</span></div>
</div>
"""
    )


def render_hero(gw: int, deadline_text: str) -> str:
    dl = f" · Deadline {deadline_text}" if deadline_text else ""
    return compact_html(
        f"""
<div class="ffh-hero">
  <div class="ffh-eyebrow">Gameweek {gw}{dl}</div>
  <h1>Rate your team. Make the right transfer.</h1>
  <p>Best XI, formation, captaincy picks, mini-league differentials and AI coach advice.</p>
</div>
"""
    )


def render_stats(items: list) -> str:
    cells = "".join(
        f'<div class="ffh-stat"><div class="ffh-stat-label">{label}</div>'
        f'<div class="ffh-stat-value">{value}</div><div class="ffh-stat-sub">{sub}</div></div>'
        for label, value, sub in items
    )
    return f'<div class="ffh-stats">{cells}</div>'


def section_title(title: str, sub: str = ""):
    sub_html = f"<span>{sub}</span>" if sub else ""
    st.markdown(f'<div class="ffh-section"><h3>{title}</h3>{sub_html}</div>', unsafe_allow_html=True)


MIN_XP_GAIN_PER_GW = 0.3


def is_flagged(status, news) -> bool:
    if news is None or (isinstance(news, float) and pd.isna(news)):
        news = ""
    return str(status if status is not None else "a") != "a" or bool(str(news).strip())


def availability_factor(status, chance) -> float:
    try:
        if chance is not None and not pd.isna(chance):
            return max(0.0, min(1.0, float(chance) / 100.0))
    except (TypeError, ValueError):
        pass
    return {"a": 1.0, "d": 0.75}.get(str(status), 0.0)


def calc_gw_xp_for_row(row, gw_num: int) -> float:
    fixtures = row.get("Fixture List")
    if not isinstance(fixtures, list) or not fixtures:
        return 0.0
    base = 0.5 * float(row["form_num"]) + 0.5 * float(row["ppg_num"])
    reliability = 0.3 + 0.7 * float(row["minutes_share"])
    avail = availability_factor(row.get("status", "a"), row.get("chance_of_playing_next_round"))
    total = 0.0
    for gw, fdr in fixtures:
        if gw != gw_num:
            continue
        fixture_adj = 1.0 + 0.12 * (3 - int(fdr))
        total += base * reliability * fixture_adj * avail
    return round(total, 1)


def get_gw_fixture_summary(row, gw_num: int) -> tuple:
    fixtures = row.get("Fixture List")
    if not isinstance(fixtures, list) or not fixtures:
        return "—", 3, 0
    matched = [(gw, int(fdr)) for gw, fdr in fixtures if gw == gw_num]
    if not matched:
        return "Blank", 3, 0
    fdrs = [fdr for _, fdr in matched]
    label = f"DGW ({len(matched)}x)" if len(matched) > 1 else f"FDR {fdrs[0]}"
    return label, min(fdrs), len(matched)


def get_gw_opponent_summary(row, gw_num: int, id_to_short: dict, fixtures: list) -> tuple:
    team_id = row.get("team")
    matched = []
    for fx in fixtures:
        if fx.get("event") != gw_num:
            continue
        if fx.get("team_h") == team_id:
            opp_short = id_to_short.get(fx.get("team_a"), "?")
            matched.append((f"{opp_short.upper()} (H)", int(fx.get("team_h_difficulty", 3))))
        elif fx.get("team_a") == team_id:
            opp_short = id_to_short.get(fx.get("team_h"), "?")
            matched.append((f"{opp_short.lower()} (A)", int(fx.get("team_a_difficulty", 3))))

    if not matched:
        return "Blank", 3, 0
    opp_str = ", ".join(lbl for lbl, _ in matched)
    min_fdr = min(fdr for _, fdr in matched)
    return opp_str, min_fdr, len(matched)


def next_gw_xp(row) -> float:
    fixtures = row.get("Fixture List")
    if not isinstance(fixtures, list) or not fixtures:
        return 0.0
    first_gw = fixtures[0][0]
    return calc_gw_xp_for_row(row, first_gw)


def project_points(row) -> float:
    fixtures = row.get("Fixture List")
    if not isinstance(fixtures, list) or not fixtures:
        return 0.0
    base = 0.5 * float(row["form_num"]) + 0.5 * float(row["ppg_num"])
    reliability = 0.3 + 0.7 * float(row["minutes_share"])
    avail = availability_factor(row.get("status", "a"), row.get("chance_of_playing_next_round"))
    first_gw = fixtures[0][0]
    total = 0.0
    for gw, fdr in fixtures:
        fixture_adj = 1.0 + 0.12 * (3 - int(fdr))
        play_factor = avail if gw == first_gw else 1.0 - 0.5 * (1.0 - avail)
        total += base * reliability * fixture_adj * play_factor
    return round(total, 1)


def pick_best_xi_and_captain(squad_df: pd.DataFrame, league_mode: str = "Chasing", rival_ids: set = None) -> dict:
    rival_ids = rival_ids or set()
    df = squad_df.copy()
    df["gw_xp_num"] = pd.to_numeric(df["Next GW xP"], errors="coerce").fillna(0.0)
    df["xp_num"] = pd.to_numeric(df["xP"], errors="coerce").fillna(0.0)
    df["is_rival_core"] = df["id"].isin(rival_ids)

    if league_mode == "Chasing":
        df["sel_score"] = (
            0.65 * df["gw_xp_num"]
            + 0.35 * df["xp_num"]
            + df["is_rival_core"].map(lambda r: -0.25 if r else 0.35)
        )
    else:
        df["sel_score"] = (
            0.75 * df["gw_xp_num"]
            + 0.25 * df["xp_num"]
            + 0.8 * df["minutes_share"]
            + df["is_rival_core"].map(lambda r: 0.35 if r else 0.0)
        )

    by_pos = {
        pos: df[df["Position"] == pos].sort_values(["sel_score", "form_num"], ascending=[False, False])
        for pos in ("GKP", "DEF", "MID", "FWD")
    }

    best_choice = None
    for d_cnt, m_cnt, f_cnt in VALID_FORMATIONS:
        if (
            len(by_pos["GKP"]) < 1
            or len(by_pos["DEF"]) < d_cnt
            or len(by_pos["MID"]) < m_cnt
            or len(by_pos["FWD"]) < f_cnt
        ):
            continue
        xi_parts = [
            by_pos["GKP"].iloc[:1],
            by_pos["DEF"].iloc[:d_cnt],
            by_pos["MID"].iloc[:m_cnt],
            by_pos["FWD"].iloc[:f_cnt],
        ]
        xi_df = pd.concat(xi_parts, ignore_index=False)
        xi_ids = set(xi_df["id"].tolist())
        bench_df = df[~df["id"].isin(xi_ids)].sort_values(["sel_score", "form_num"], ascending=[False, False])
        score_sum = float(xi_df["sel_score"].sum())
        if best_choice is None or score_sum > best_choice["score_sum"]:
            best_choice = {
                "formation": f"{d_cnt}-{m_cnt}-{f_cnt}",
                "xi_df": xi_df,
                "bench_df": bench_df,
                "score_sum": score_sum,
            }

    if best_choice is None:
        xi_df = df.iloc[:11]
        bench_df = df.iloc[11:]
        formation = "Custom"
    else:
        xi_df = best_choice["xi_df"]
        bench_df = best_choice["bench_df"]
        formation = best_choice["formation"]

    cap_df = xi_df.copy()
    if league_mode == "Chasing":
        cap_df["cap_score"] = (
            cap_df["gw_xp_num"]
            + 0.15 * cap_df["xp_num"]
            + cap_df["is_rival_core"].map(lambda r: 0.0 if r else 0.4)
        )
    else:
        cap_df["cap_score"] = (
            cap_df["gw_xp_num"]
            + 0.1 * cap_df["xp_num"]
            + cap_df["is_rival_core"].map(lambda r: 0.35 if r else 0.0)
        )

    cap_ranked = cap_df.sort_values(["cap_score", "form_num", "ict_num"], ascending=[False, False, False])
    cap_row = cap_ranked.iloc[0]
    vc_row = cap_ranked.iloc[1] if len(cap_ranked) > 1 else cap_row

    ordered_xi = pd.concat(
        [
            xi_df[xi_df["Position"] == "GKP"],
            xi_df[xi_df["Position"] == "DEF"],
            xi_df[xi_df["Position"] == "MID"],
            xi_df[xi_df["Position"] == "FWD"],
        ],
        ignore_index=False,
    )

    return {
        "formation": formation,
        "starting_xi": ordered_xi,
        "bench_xi": bench_df,
        "captain": cap_row,
        "vice_captain": vc_row,
        "cap_candidates": cap_ranked.head(3),
    }


def _select_optimal_15_squad(
    pool_df: pd.DataFrame,
    budget_m: float,
    max_per_club: int,
    score_col: str,
    league_mode: str = "Chasing",
    rival_ids: set = None,
) -> pd.DataFrame:
    rival_ids = rival_ids or set()
    df = pool_df[pool_df["status"].fillna("a") == "a"].copy()
    if df.empty:
        return pd.DataFrame()

    df["_val"] = pd.to_numeric(df[score_col], errors="coerce").fillna(0.0)
    if league_mode == "Chasing":
        df["_rank"] = df["_val"] + df["id"].map(lambda pid: -0.25 if int(pid) in rival_ids else 0.35)
    else:
        df["_rank"] = df["_val"] + df["id"].map(lambda pid: 0.35 if int(pid) in rival_ids else 0.0) + 0.4 * df["minutes_share"]

    remaining_slots = dict(SQUAD_QUOTAS)
    clubs = {}
    spent = 0.0
    chosen_rows = []
    chosen_ids = set()

    for _ in range(15):
        needed_pos = [p for p, cnt in remaining_slots.items() if cnt > 0]
        if not needed_pos:
            break
        slots_left_after = sum(remaining_slots.values()) - 1
        min_reserve = slots_left_after * 3.8
        max_price_now = budget_m - spent - min_reserve

        sub = df[
            (df["Position"].isin(needed_pos))
            & (~df["id"].isin(chosen_ids))
            & (df["Price (£m)"] <= max_price_now + 1e-9)
        ]
        if sub.empty:
            sub = df[
                (df["Position"].isin(needed_pos))
                & (~df["id"].isin(chosen_ids))
                & (df["Price (£m)"] <= budget_m - spent + 1e-9)
            ]
        if sub.empty:
            break

        sub = sub.assign(_ppm=sub["_rank"] / sub["Price (£m)"].clip(lower=3.5))
        best_pick = None
        for _, cand in sub.sort_values(["_ppm", "_rank"], ascending=[False, False]).head(25).iterrows():
            tid = cand["team"]
            if clubs.get(tid, 0) < max_per_club:
                best_pick = cand
                break

        if best_pick is None:
            fallback = sub[sub["team"].map(lambda t: clubs.get(t, 0) < max_per_club)].sort_values("_rank", ascending=False)
            if fallback.empty:
                break
            best_pick = fallback.iloc[0]

        pos = best_pick["Position"]
        chosen_rows.append(best_pick)
        chosen_ids.add(int(best_pick["id"]))
        remaining_slots[pos] -= 1
        clubs[best_pick["team"]] = clubs.get(best_pick["team"], 0) + 1
        spent += float(best_pick["Price (£m)"])

    if not chosen_rows:
        return pd.DataFrame()

    for _ in range(25):
        upgraded = False
        spare = round(budget_m - spent, 2)
        if spare < 0.1:
            break
        for i, cur_row in enumerate(chosen_rows):
            cur_p = cur_row["Position"]
            cur_price = float(cur_row["Price (£m)"])
            cur_rank = float(cur_row["_rank"])
            max_allow = cur_price + spare

            cands = df[
                (df["Position"] == cur_p)
                & (~df["id"].isin(chosen_ids))
                & (df["Price (£m)"] <= max_allow + 1e-9)
                & (df["_rank"] > cur_rank + 0.15)
            ]
            if cands.empty:
                continue
            for _, up in cands.sort_values("_rank", ascending=False).iterrows():
                tid = up["team"]
                club_after = clubs.get(tid, 0) - (1 if tid == cur_row["team"] else 0)
                if club_after < max_per_club:
                    clubs[cur_row["team"]] -= 1
                    clubs[tid] = clubs.get(tid, 0) + 1
                    chosen_ids.remove(int(cur_row["id"]))
                    chosen_ids.add(int(up["id"]))
                    spent = round(spent - cur_price + float(up["Price (£m)"]), 2)
                    chosen_rows[i] = up
                    upgraded = True
                    break
            if upgraded:
                break
        if not upgraded:
            break

    squad_out = pd.DataFrame(chosen_rows).reset_index(drop=True)
    squad_out["slot"] = range(1, len(squad_out) + 1)
    return squad_out


def find_best_triple_captain(
    active_squad: pd.DataFrame,
    start_gw: int,
    horizon: int,
    league_mode: str = "Chasing",
    rival_ids: set = None,
) -> dict:
    rival_ids = rival_ids or set()
    gws = list(range(start_gw, start_gw + horizon))
    gw_evaluations = []

    for gw_num in gws:
        scored = []
        for _, r in active_squad.iterrows():
            gw_xp = calc_gw_xp_for_row(r, gw_num)
            fx_lbl, _, fx_cnt = get_gw_fixture_summary(r, gw_num)
            is_core = int(r["id"]) in rival_ids
            tc_bonus = gw_xp * (
                1.0
                + (
                    0.08
                    if (league_mode == "Chasing" and not is_core)
                    else (0.06 if (league_mode != "Chasing" and is_core) else 0.0)
                )
            )
            scored.append({
                "id": int(r["id"]),
                "player": r["web_name"],
                "pos": r["Position"],
                "club": r["Short"],
                "gw": gw_num,
                "gw_xp": gw_xp,
                "tc_extra_pts": round(gw_xp, 1),
                "tc_total_pts": round(gw_xp * 3.0, 1),
                "fx_label": fx_lbl,
                "fx_cnt": fx_cnt,
                "score": round(tc_bonus, 2),
            })
        scored.sort(key=lambda x: (x["score"], x["gw_xp"]), reverse=True)
        best_p = scored[0] if scored else {"player": "—", "club": "—", "gw_xp": 0.0, "fx_label": "—", "score": 0.0}
        gw_evaluations.append({
            "GW": f"GW{gw_num}",
            "gw_num": gw_num,
            "Best TC Pick": f"{best_p['player']} ({best_p['club']})",
            "Fixture": best_p["fx_label"],
            "Player xP": best_p["gw_xp"],
            "3x Cap Pts": round(float(best_p["gw_xp"]) * 3.0, 1),
            "Extra vs 2x": round(float(best_p["gw_xp"]), 1),
            "TC Score": best_p["score"],
            "top_picks": scored[:3],
        })

    eval_df = pd.DataFrame(gw_evaluations).sort_values("TC Score", ascending=False).reset_index(drop=True)
    best_row = eval_df.iloc[0].to_dict() if not eval_df.empty else {}
    return {
        "best": best_row,
        "table": eval_df[["GW", "Best TC Pick", "Fixture", "Player xP", "3x Cap Pts", "Extra vs 2x", "TC Score"]] if not eval_df.empty else pd.DataFrame(),
    }


def find_best_bench_boost(
    active_squad: pd.DataFrame,
    best_xi_info: dict,
    start_gw: int,
    horizon: int,
) -> dict:
    bench_ids = set(best_xi_info["bench_xi"]["id"].astype(int).tolist()) if not best_xi_info["bench_xi"].empty else set()
    gws = list(range(start_gw, start_gw + horizon))
    gw_rows = []

    for gw_num in gws:
        bench_xp_sum = 0.0
        bench_details = []
        avail_bench = 0
        for _, r in active_squad.iterrows():
            if int(r["id"]) not in bench_ids:
                continue
            b_xp = calc_gw_xp_for_row(r, gw_num)
            fx_lbl, _, fx_cnt = get_gw_fixture_summary(r, gw_num)
            bench_xp_sum += b_xp
            if fx_cnt > 0 and availability_factor(r.get("status", "a"), r.get("chance_of_playing_next_round")) >= 0.5:
                avail_bench += 1
            bench_details.append(f"{r['web_name']} ({b_xp}, {fx_lbl})")

        bb_score = round(bench_xp_sum + 0.5 * avail_bench, 1)
        gw_rows.append({
            "GW": f"GW{gw_num}",
            "gw_num": gw_num,
            "Bench xP": round(bench_xp_sum, 1),
            "Active Bench": f"{avail_bench}/4",
            "BB Score": bb_score,
            "Bench Breakdown": " · ".join(bench_details) if bench_details else "—",
        })

    bb_df = pd.DataFrame(gw_rows).sort_values("BB Score", ascending=False).reset_index(drop=True)
    best_row = bb_df.iloc[0].to_dict() if not bb_df.empty else {}
    return {
        "best": best_row,
        "table": bb_df[["GW", "Bench xP", "Active Bench", "BB Score", "Bench Breakdown"]] if not bb_df.empty else pd.DataFrame(),
    }


def suggest_free_hit_for_gw(
    players_df: pd.DataFrame,
    target_chip_gw: int,
    budget_m: float,
    max_per_club: int,
    id_to_short: dict,
    fixtures: list,
    league_mode: str = "Chasing",
    rival_ids: set = None,
) -> dict:
    pool = players_df.copy()
    pool["Chip GW xP"] = pool.apply(lambda r: calc_gw_xp_for_row(r, target_chip_gw), axis=1)
    fx_info = pool.apply(lambda r: get_gw_opponent_summary(r, target_chip_gw, id_to_short, fixtures), axis=1)
    pool["Next Fixture"] = [x[0] for x in fx_info]
    pool["Next FDR"] = [x[1] for x in fx_info]
    pool["Next GW xP"] = pool["Chip GW xP"]

    squad_15 = _select_optimal_15_squad(
        pool_df=pool,
        budget_m=budget_m,
        max_per_club=max_per_club,
        score_col="Chip GW xP",
        league_mode=league_mode,
        rival_ids=rival_ids,
    )
    if squad_15.empty:
        return {"squad_15": pd.DataFrame(), "xi_info": None, "total_cost": 0.0, "xi_xp": 0.0}

    xi_info = pick_best_xi_and_captain(squad_15, league_mode=league_mode, rival_ids=rival_ids)
    total_cost = round(float(squad_15["Price (£m)"].sum()), 1)
    xi_xp = round(float(xi_info["starting_xi"]["Next GW xP"].sum()), 1)
    return {
        "squad_15": squad_15,
        "xi_info": xi_info,
        "total_cost": total_cost,
        "xi_xp": xi_xp,
    }


def find_best_wildcard_plan(
    active_squad: pd.DataFrame,
    players_df: pd.DataFrame,
    start_gw: int,
    horizon: int,
    budget_m: float,
    max_per_club: int,
    id_to_short: dict,
    fixtures: list,
    league_mode: str = "Chasing",
    rival_ids: set = None,
) -> dict:
    gws = list(range(start_gw, start_gw + horizon))
    current_squad_horizon_xp = round(float(active_squad["xP"].sum()), 1)
    gw_rows = []
    squads_by_gw = {}

    for gw_num in gws:
        pool = players_df.copy()
        pool[f"_gw_{gw_num}_xp"] = pool.apply(lambda r: calc_gw_xp_for_row(r, gw_num), axis=1)
        pool["_wc_rank"] = 0.45 * pool[f"_gw_{gw_num}_xp"] + 0.55 * pool["xP"]
        wc_15 = _select_optimal_15_squad(
            pool_df=pool,
            budget_m=budget_m,
            max_per_club=max_per_club,
            score_col="_wc_rank",
            league_mode=league_mode,
            rival_ids=rival_ids,
        )
        wc_horizon_xp = round(float(wc_15["xP"].sum()), 1) if not wc_15.empty else current_squad_horizon_xp
        wc_gw_xp = round(float(wc_15[f"_gw_{gw_num}_xp"].sum()), 1) if not wc_15.empty else 0.0
        net_gain = round(wc_horizon_xp - current_squad_horizon_xp, 1)

        squads_by_gw[gw_num] = wc_15
        gw_rows.append({
            "GW": f"GW{gw_num}",
            "gw_num": gw_num,
            "WC 15-Man GW xP": wc_gw_xp,
            "WC 15-Man Horizon xP": wc_horizon_xp,
            "Your Squad Horizon xP": current_squad_horizon_xp,
            "Horizon Gain": net_gain,
        })

    wc_df = pd.DataFrame(gw_rows).sort_values("Horizon Gain", ascending=False).reset_index(drop=True)
    best_meta = wc_df.iloc[0].to_dict() if not wc_df.empty else {"gw_num": start_gw, "GW": f"GW{start_gw}", "Horizon Gain": 0.0}
    best_gw_num = int(best_meta.get("gw_num", start_gw))
    best_15 = squads_by_gw.get(best_gw_num, pd.DataFrame()).copy()

    if not best_15.empty:
        fx_info = best_15.apply(lambda r: get_gw_opponent_summary(r, best_gw_num, id_to_short, fixtures), axis=1)
        best_15["Next Fixture"] = [x[0] for x in fx_info]
        best_15["Next FDR"] = [x[1] for x in fx_info]
        best_15["Next GW xP"] = best_15.apply(lambda r: calc_gw_xp_for_row(r, best_gw_num), axis=1)
        xi_info = pick_best_xi_and_captain(best_15, league_mode=league_mode, rival_ids=rival_ids)
    else:
        xi_info = None

    return {
        "best_gw": best_gw_num,
        "best_meta": best_meta,
        "squad_15": best_15,
        "xi_info": xi_info,
        "total_cost": round(float(best_15["Price (£m)"].sum()), 1) if not best_15.empty else 0.0,
        "table": wc_df[["GW", "WC 15-Man GW xP", "WC 15-Man Horizon xP", "Your Squad Horizon xP", "Horizon Gain"]] if not wc_df.empty else pd.DataFrame(),
    }


def apply_manual_transfers(
    base_squad_df: pd.DataFrame,
    all_players_df: pd.DataFrame,
    manual_pairs: list,
    bank_m: float,
) -> tuple:
    updated_df = base_squad_df.copy()
    bank = float(bank_m)
    records = []

    for out_id, in_id in manual_pairs:
        if not out_id or not in_id or out_id == in_id:
            continue
        out_matches = updated_df[updated_df["id"] == out_id]
        in_matches = all_players_df[all_players_df["id"] == in_id]
        if out_matches.empty or in_matches.empty:
            continue

        out_row = out_matches.iloc[0]
        in_row = in_matches.iloc[0].copy()
        in_row["slot"] = out_row["slot"]

        out_price = float(out_row["Price (£m)"])
        in_price = float(in_row["Price (£m)"])
        bank_delta = round(out_price - in_price, 2)
        bank = round(bank + bank_delta, 2)

        updated_df = updated_df[updated_df["id"] != out_id]
        updated_df = pd.concat([updated_df, pd.DataFrame([in_row])], ignore_index=True).sort_values("slot")

        records.append({
            "sell": f"{out_row['web_name']} ({out_row['Short']})",
            "buy": f"{in_row['web_name']} ({in_row['Short']})",
            "pos": in_row["Position"],
            "sell_price": out_price,
            "buy_price": in_price,
            "bank_delta": bank_delta,
            "xp_delta": round(float(in_row["xP"]) - float(out_row["xP"]), 1),
            "gw_xp_delta": round(float(in_row["Next GW xP"]) - float(out_row["Next GW xP"]), 1),
            "in_flagged": is_flagged(in_row.get("status", "a"), in_row.get("news", "")),
        })

    return updated_df, bank, records


@st.cache_data(ttl=900)
def fetch_football_headlines(squad_names: tuple, squad_clubs: tuple) -> list:
    keywords = {k.lower() for k in (*squad_names, *squad_clubs) if k and len(str(k)) >= 3}
    if not keywords:
        return []
    try:
        resp = requests.get(NEWS_RSS_URL, headers=HEADERS, timeout=10)
        resp.raise_for_status()
        root = ET.fromstring(resp.content)
        matched = []
        for item in root.findall(".//item"):
            title = (item.findtext("title") or "").strip()
            desc = re.sub(r"<[^>]+>", "", (item.findtext("description") or "")).strip()
            pub_date = (item.findtext("pubDate") or "").strip()
            haystack = f"{title} {desc}".lower()
            hits = sorted({k for k in keywords if re.search(rf"\b{re.escape(k)}\b", haystack)})
            if hits:
                matched.append({
                    "title": title,
                    "hits": ", ".join(h.upper() if len(h) == 3 else h.title() for h in hits[:3]),
                    "published": pub_date[:16],
                })
        return matched[:6]
    except Exception:
        return []


def squad_to_entries(squad_df: pd.DataFrame) -> list:
    entries = []
    for _, r in squad_df.iterrows():
        entries.append({
            "id": int(r["id"]),
            "slot": int(r["slot"]),
            "name": str(r["web_name"]),
            "short": str(r["Short"]),
            "team": r["team"],
            "pos": r["Position"],
            "price": float(r["Price (£m)"]),
            "xp": float(r["xP"]),
            "flagged": is_flagged(r.get("status", "a"), r.get("news", "")),
        })
    return entries


def compute_ceiling(all_players_df: pd.DataFrame, entries: list) -> float:
    xi = [e for e in entries if e["slot"] <= 11]
    pool = all_players_df[all_players_df["status"].fillna("a") == "a"]
    total = 0.0
    best = 0.0
    for pos in ("GKP", "DEF", "MID", "FWD"):
        n = sum(1 for e in xi if e["pos"] == pos)
        top = pool[pool["Position"] == pos]["xP"].nlargest(n)
        total += float(top.sum())
        if len(top):
            best = max(best, float(top.iloc[0]))
    return total + best


def compute_team_rating(entries: list, cap_slot=None, ceiling: float = 0.0) -> dict:
    xi = [e for e in entries if e["slot"] <= 11]
    bench = [e for e in entries if e["slot"] > 11]
    team_xp = sum((2.0 if e["slot"] == cap_slot else 1.0) * e["xp"] for e in xi)
    bench_xp = sum(e["xp"] for e in bench)
    rating = max(0.0, min(100.0, 100.0 * team_xp / ceiling)) if ceiling > 0 else 0.0
    return {
        "rating": rating,
        "team_xp": team_xp,
        "bench_xp": bench_xp,
        "ceiling": ceiling,
        "flagged": sum(1 for e in xi if e["flagged"]),
    }


def build_transfer_plan(
    entries: list,
    candidates_df: pd.DataFrame,
    all_players_df: pd.DataFrame,
    bank_m: float,
    max_per_club: int,
    horizon: int,
    cap_slot=None,
    max_moves: int = 3,
    league_mode: str = "Chasing",
    rival_ids: set = None,
) -> dict:
    rival_ids = rival_ids or set()
    squad = [dict(e) for e in entries]
    ceiling = compute_ceiling(all_players_df, squad)
    base = compute_team_rating(squad, cap_slot, ceiling)
    current = base["rating"]
    current_info = base
    min_xp_gain = (0.15 if league_mode == "Chasing" else MIN_XP_GAIN_PER_GW) * horizon

    clubs = {}
    for e in squad:
        clubs[e["team"]] = clubs.get(e["team"], 0) + 1

    pool = candidates_df[candidates_df["status"].fillna("a") == "a"].copy()
    pool["_flag"] = [is_flagged(s, n) for s, n in zip(pool["status"], pool["news"])]

    used_ids = {e["id"] for e in squad}
    locked = set()
    bank = float(bank_m)
    moves = []

    for _ in range(max_moves):
        best = None
        for idx, e in enumerate(squad):
            if e["id"] in locked:
                continue
            max_buy = e["price"] + bank
            min_buy = 0.0 if e["flagged"] else max(3.5, e["price"] - 2.2)
            cand = pool[
                (pool["Position"] == e["pos"])
                & (~pool["id"].isin(used_ids))
                & (pool["Price (£m)"] <= max_buy + 1e-9)
                & (pool["Price (£m)"] >= min_buy)
                & (pool["xP"] >= e["xp"] + min_xp_gain)
            ]
            if cand.empty:
                continue
            cap_ok = cand["team"].map(lambda t: clubs.get(t, 0) - (1 if t == e["team"] else 0) < max_per_club)
            cand = cand[cap_ok]
            if cand.empty:
                continue

            if league_mode == "Chasing":
                pick = cand.assign(
                    _rank=cand["xP"] + cand["id"].map(lambda pid: -0.6 if pid in rival_ids else 0.8)
                ).sort_values(["_rank", "xP"], ascending=[False, False]).iloc[0]
            else:
                pick = cand.assign(
                    _rank=cand["xP"] + cand["id"].map(lambda pid: 0.7 if pid in rival_ids else 0.0)
                ).sort_values(["_rank", "xP"], ascending=[False, False]).iloc[0]

            trial = [dict(x) for x in squad]
            trial[idx].update(
                id=int(pick["id"]),
                name=str(pick["web_name"]),
                short=str(pick["Short"]),
                team=pick["team"],
                price=float(pick["Price (£m)"]),
                xp=float(pick["xP"]),
                flagged=bool(pick["_flag"]),
            )
            info = compute_team_rating(trial, cap_slot, ceiling)
            gain = info["rating"] - current
            if gain > 0.05 and (best is None or gain > best["gain"]):
                best = {"idx": idx, "gain": gain, "info": info, "entry": trial[idx]}

        if best is None:
            break

        out_e = squad[best["idx"]]
        in_e = best["entry"]
        moves.append({
            "sell": out_e["name"],
            "sell_short": out_e["short"],
            "sell_price": out_e["price"],
            "sell_xp": out_e["xp"],
            "buy": in_e["name"],
            "buy_short": in_e["short"],
            "buy_price": in_e["price"],
            "buy_xp": in_e["xp"],
            "pos": out_e["pos"],
            "before": current,
            "after": best["info"]["rating"],
            "delta": best["gain"],
            "in_flagged": in_e["flagged"],
            "is_rival_core": int(in_e["id"]) in rival_ids,
        })
        clubs[out_e["team"]] -= 1
        clubs[in_e["team"]] = clubs.get(in_e["team"], 0) + 1
        bank += out_e["price"] - in_e["price"]
        used_ids.add(in_e["id"])
        locked.add(in_e["id"])
        squad[best["idx"]] = in_e
        current = best["info"]["rating"]
        current_info = best["info"]

    return {
        "base": base,
        "moves": moves,
        "final_rating": current,
        "final_xp": current_info["team_xp"],
        "final_bank": bank,
        "horizon": horizon,
    }


def rating_band(rating: float) -> tuple:
    if rating >= 75:
        return "Elite", "#00B86B"
    if rating >= 60:
        return "Strong", "#22A06B"
    if rating >= 45:
        return "Average", "#F59E0B"
    return "Needs work", "#E5484D"


def render_rating_panel(res: dict) -> str:
    base = res["base"]
    rating = base["rating"]
    final = res["final_rating"]
    moves = res["moves"]
    horizon = res["horizon"]
    band_label, band_color = rating_band(rating)

    circ = 339.292
    cur_dash = circ * rating / 100.0
    proj_dash = circ * max(final, rating) / 100.0

    n_moves = len(moves)
    move_word = "move" if n_moves == 1 else "moves"
    if moves:
        proj_html = f'<div class="ffh-proj">→ {final:.1f} after {n_moves} {move_word}</div>'
    else:
        proj_html = '<div class="ffh-proj muted">No upgrades above your threshold</div>'

    flagged_txt = ""
    if base["flagged"]:
        plural = "s" if base["flagged"] != 1 else ""
        flagged_txt = f' · {base["flagged"]} flagged starter{plural}'

    gauge = (
        f'<svg viewBox="0 0 140 140" width="170" height="170">'
        f'<circle cx="70" cy="70" r="54" fill="none" stroke="#E8EDF3" stroke-width="12"/>'
        f'<circle cx="70" cy="70" r="54" fill="none" stroke="#BFEBD3" stroke-width="12" stroke-linecap="round" '
        f'stroke-dasharray="{proj_dash:.1f} {circ}" transform="rotate(-90 70 70)"/>'
        f'<circle cx="70" cy="70" r="54" fill="none" stroke="{band_color}" stroke-width="12" stroke-linecap="round" '
        f'stroke-dasharray="{cur_dash:.1f} {circ}" transform="rotate(-90 70 70)"/>'
        f'<text x="70" y="70" text-anchor="middle" font-size="34" font-weight="800" fill="#0B1B3A">{rating:.1f}</text>'
        f'<text x="70" y="90" text-anchor="middle" font-size="12" fill="#64748B">out of 100</text>'
        f'</svg>'
    )

    def row(label_html: str, sub: str, start: float, end: float, cls: str = "") -> str:
        gain = max(0.0, end - start)
        gain_bar = f'<div class="ffh-gain" style="width:{gain:.1f}%"></div>' if gain > 0 else ""
        delta = f"<em>+{gain:.1f}</em>" if gain > 0 else ""
        return (
            f'<div class="ffh-row {cls}">'
            f'<div class="ffh-row-label"><b>{label_html}</b><small>{sub}</small></div>'
            f'<div class="ffh-track"><div class="ffh-fill" style="width:{start:.1f}%"></div>{gain_bar}</div>'
            f'<div class="ffh-row-val">{end:.1f}{delta}</div>'
            f'</div>'
        )

    rows = [row("Current squad", f"{base['team_xp']:.0f} projected pts (XI, captain x2)", rating, rating)]
    for i, m in enumerate(moves, start=1):
        label = f"{i}. {html.escape(m['sell'])} → {html.escape(m['buy'])}"
        sub = f"{m['pos']} · £{m['sell_price']:.1f}m → £{m['buy_price']:.1f}m · {m['buy_xp'] - m['sell_xp']:+.1f} pts"
        if m.get("is_rival_core"):
            sub += " · covers rival core"
        elif m["in_flagged"]:
            sub += " · check news"
        rows.append(row(label, sub, m["before"], m["after"]))
    if moves:
        rows.append(
            row(
                "Projected squad",
                f"{res['final_xp']:.0f} pts · £{res['final_bank']:.1f}m left in the bank",
                rating,
                final,
                "total",
            )
        )
    else:
        rows.append('<div class="ffh-foot">Nothing adds enough projected points, so holding looks fine on these numbers.</div>')

    title = "How transfers lift your rating" if moves else "Transfer impact"
    foot = (
        f'<div class="ffh-foot">Rating = your starting XI\'s projected points over the next {horizon} gameweeks '
        f'(captain counts double) as a share of an all-star XI in the same formation with no budget limit '
        f'({base["ceiling"]:.0f} pts). Projections use points per game and recent form, scaled for minutes played, '
        f'fixture difficulty, number of fixtures (doubles and blanks) and availability.</div>'
    )

    return compact_html(
        f'<div class="ffh-rating">'
        f'<div class="ffh-gauge">{gauge}<div class="ffh-grade" style="color:{band_color};">{band_label}</div>'
        f'{proj_html}<div class="ffh-gauge-sub">{base["team_xp"]:.0f} of {base["ceiling"]:.0f} pts{flagged_txt}</div></div>'
        f'<div class="ffh-impact"><div class="ffh-impact-title">{title}</div>{"".join(rows)}{foot}</div>'
        f'</div>'
    )


def get_next_deadline_text(events: list) -> str:
    try:
        for ev in events:
            if ev.get("is_next") and ev.get("deadline_time"):
                ts = pd.to_datetime(ev["deadline_time"], utc=True).tz_convert("Europe/London")
                return ts.strftime("%a %d %b, %H:%M")
    except Exception:
        pass
    return ""


@st.cache_data(ttl=600)
def fetch_available_groq_models(api_key: str) -> list:
    if not api_key.strip():
        return FALLBACK_GROQ_MODELS
    try:
        client = Groq(api_key=api_key.strip())
        models_resp = client.models.list()
        skip_terms = ("whisper", "guard", "tts", "embed", "moderation")
        ids = [
            m.id
            for m in models_resp.data
            if getattr(m, "active", True) and not any(t in m.id.lower() for t in skip_terms)
        ]
        preferred = [m for m in FALLBACK_GROQ_MODELS if m in ids]
        others = sorted([m for m in ids if m not in preferred])
        return preferred + others if (preferred or others) else FALLBACK_GROQ_MODELS
    except Exception:
        return FALLBACK_GROQ_MODELS


@st.cache_data(ttl=900)
def load_fpl_data():
    bootstrap = requests.get(f"{BASE_URL}/bootstrap-static/", headers=HEADERS, timeout=15).json()
    fixtures = requests.get(f"{BASE_URL}/fixtures/", headers=HEADERS, timeout=15).json()
    return bootstrap, fixtures


def load_user_picks_with_fallback(manager_id: int, preferred_gw: int):
    last_status = None
    for gw in range(preferred_gw, 0, -1):
        url = f"{BASE_URL}/entry/{manager_id}/event/{gw}/picks/"
        resp = requests.get(url, headers=HEADERS, timeout=15)
        last_status = resp.status_code
        if resp.status_code == 200:
            data = resp.json()
            if isinstance(data, dict) and "picks" in data:
                return data, gw, None
    return None, preferred_gw, f"API returned status {last_status} across GW1–GW{preferred_gw}."


def get_active_or_latest_gw(events: list) -> int:
    current_id = None
    next_id = None
    latest_finished_id = None

    for ev in events:
        if ev.get("is_current"):
            current_id = ev["id"]
        if ev.get("is_next"):
            next_id = ev["id"]
        if ev.get("finished"):
            latest_finished_id = ev["id"]

    return next_id or current_id or latest_finished_id or 1


def build_fixture_swing_df(teams_df: pd.DataFrame, fixtures: list, start_gw: int, horizon: int) -> pd.DataFrame:
    target_gws = list(range(start_gw, start_gw + horizon))
    team_fixtures = {tid: [] for tid in teams_df["id"]}
    next_fx_map = {tid: "—" for tid in teams_df["id"]}
    next_fdr_map = {tid: 3 for tid in teams_df["id"]}

    for fx in fixtures:
        gw = fx.get("event")
        if gw is None:
            continue
        h_id, a_id = fx["team_h"], fx["team_a"]
        h_fdr, a_fdr = fx["team_h_difficulty"], fx["team_a_difficulty"]

        if gw in target_gws:
            team_fixtures[h_id].append((gw, a_id, True, h_fdr))
            team_fixtures[a_id].append((gw, h_id, False, a_fdr))

    id_to_short = dict(zip(teams_df["id"], teams_df["short_name"]))
    rows = []

    for _, team in teams_df.iterrows():
        tid = team["id"]
        fxs = sorted(team_fixtures[tid], key=lambda x: x[0])

        if fxs:
            first_gw, first_opp, first_home, first_fdr = fxs[0]
            opp_lbl = id_to_short[first_opp].upper() if first_home else id_to_short[first_opp].lower()
            next_fx_map[tid] = f"{opp_lbl} ({'H' if first_home else 'A'})"
            next_fdr_map[tid] = first_fdr

        weighted_ease = 0.0
        weight_sum = 0.0
        raw_fdr_sum = 0
        labels = []

        for idx, (gw, opp_id, is_home, fdr) in enumerate(fxs):
            decay = 1.0 / (1.0 + 0.15 * idx)
            ease = (6 - fdr) / 5.0
            weighted_ease += ease * decay
            weight_sum += decay
            raw_fdr_sum += fdr
            venue = "H" if is_home else "A"
            labels.append(f"GW{gw}: {id_to_short[opp_id]} ({venue}, FDR {fdr})")

        missing = max(0, horizon - len(fxs))
        avg_ease = (weighted_ease / weight_sum) if weight_sum > 0 else 0.0
        swing_score = round(avg_ease * 100 - (missing * 12), 1)

        rows.append({
            "team_id": tid,
            "Team": team["name"],
            "Short": team["short_name"],
            "Next Fixture": next_fx_map[tid],
            "Next FDR": next_fdr_map[tid],
            "Fixture Swing Score": swing_score,
            "Avg FDR": round(raw_fdr_sum / len(fxs), 2) if fxs else 5.0,
            "Upcoming Run": " | ".join(labels) if labels else "No upcoming fixtures",
            "Fixture List": [(gw, fdr) for gw, _, _, fdr in fxs],
        })

    return pd.DataFrame(rows).sort_values("Fixture Swing Score", ascending=False)


def build_ticker_html(teams_df: pd.DataFrame, fixtures: list, swing_df: pd.DataFrame, start_gw: int, horizon: int) -> str:
    target_gws = list(range(start_gw, start_gw + horizon))
    id_to_short = dict(zip(teams_df["id"], teams_df["short_name"]))
    grid = {tid: {gw: [] for gw in target_gws} for tid in teams_df["id"]}

    for fx in fixtures:
        gw = fx.get("event")
        if gw not in target_gws:
            continue
        h_id, a_id = fx["team_h"], fx["team_a"]
        grid[h_id][gw].append((id_to_short[a_id], "H", fx["team_h_difficulty"]))
        grid[a_id][gw].append((id_to_short[h_id], "A", fx["team_a_difficulty"]))

    head = "".join(f"<th>GW{gw}</th>" for gw in target_gws)
    body = []
    for _, t in swing_df.iterrows():
        tid = t["team_id"]
        cells = []
        for gw in target_gws:
            fxs = grid[tid][gw]
            if not fxs:
                inner = '<div class="ffh-chip blank">—</div>'
            else:
                chips = []
                for opp, venue, fdr in fxs:
                    bg, fg = fdr_style(fdr)
                    label = opp.upper() if venue == "H" else opp.lower()
                    chips.append(f'<div class="ffh-chip" style="background:{bg};color:{fg};">{label} ({venue})</div>')
                inner = "".join(chips)
            cells.append(f'<td class="fx"><div class="ffh-cell">{inner}</div></td>')
        body.append(
            f'<tr><td class="team">{t["Short"]}<small>{t["Team"]}</small></td>{"".join(cells)}</tr>'
        )

    legend = "".join(
        f'<span class="sw" style="background:{FDR_COLORS[k][0]};color:{FDR_COLORS[k][1]};">{k}</span>'
        for k in (1, 2, 3, 4, 5)
    )
    html_out = (
        f'<div class="ffh-ticker-wrap"><table class="ffh-ticker"><thead><tr><th></th>{head}</tr></thead>'
        f'<tbody>{"".join(body)}</tbody></table></div>'
        f'<div class="ffh-legend">Fixture difficulty: easy {legend} hard · UPPERCASE = home, lowercase = away</div>'
    )
    return compact_html(html_out)


def min_max_norm(series: pd.Series) -> pd.Series:
    span = series.max() - series.min()
    if span == 0:
        return pd.Series(50.0, index=series.index)
    return ((series - series.min()) / span) * 100.0


def build_differential_picks(
    candidates_df: pd.DataFrame,
    squad_df: pd.DataFrame,
    bank_m: float,
    max_per_club: int,
    my_clubs: dict,
    rival_ids: set,
    league_mode: str,
) -> pd.DataFrame:
    pool = candidates_df[candidates_df["status"].fillna("a") == "a"].copy()
    if pool.empty:
        return pd.DataFrame()

    pool["sel_num"] = pd.to_numeric(pool.get("selected_by_percent", 0.0), errors="coerce").fillna(0.0)
    pool["in_rival_core"] = pool["id"].isin(rival_ids)
    pool["low_own_pts"] = (25.0 - pool["sel_num"].clip(0.0, 25.0)) * 1.4
    pool["xp_norm"] = min_max_norm(pool["xP"])
    pool["gw_xp_norm"] = min_max_norm(pool["Next GW xP"])
    pool["fx_norm"] = min_max_norm(pool["Fixture Swing Score"].fillna(50.0))

    if league_mode == "Chasing":
        pool["Diff Score"] = (
            0.38 * pool["xp_norm"]
            + 0.22 * pool["gw_xp_norm"]
            + 0.20 * pool["fx_norm"]
            + 0.20 * pool["low_own_pts"]
            + pool["in_rival_core"].map(lambda r: -12.0 if r else 8.0)
        ).round(1)
        pool["Angle"] = pool.apply(
            lambda r: "Rival Core (Avoid for Diff)" if r["in_rival_core"] else ("True Diff (<10% Own)" if r["sel_num"] < 10 else "Pivot / Upside"),
            axis=1,
        )
    else:
        pool["Diff Score"] = (
            0.40 * pool["gw_xp_norm"]
            + 0.25 * pool["xp_norm"]
            + 0.15 * (pool["minutes_share"] * 100.0)
            + 0.10 * pool["fx_norm"]
            + pool["in_rival_core"].map(lambda r: 14.0 if r else 0.0)
        ).round(1)
        pool["Angle"] = pool.apply(
            lambda r: "Rival Core Cover" if r["in_rival_core"] else ("Safe Minutes + xP" if r["minutes_share"] >= 0.75 else "Upside Punt"),
            axis=1,
        )

    cheapest_by_pos = squad_df.groupby("Position")["Price (£m)"].max().to_dict()
    pool["Max Afford (£m)"] = pool["Position"].map(lambda p: round(float(cheapest_by_pos.get(p, 0.0)) + float(bank_m), 1))
    pool["Affordable Now"] = pool["Price (£m)"] <= pool["Max Afford (£m)"] + 1e-9

    return pool.sort_values("Diff Score", ascending=False)


def build_guarded_shortlist(
    squad_df: pd.DataFrame,
    candidates_df: pd.DataFrame,
    bank_m: float,
    max_per_club: int,
    my_clubs: dict,
    min_gain: float = 10.0,
    league_mode: str = "Chasing",
    rival_ids: set = None,
) -> list:
    rival_ids = rival_ids or set()
    effective_min_gain = max(5.0, min_gain - 3.0) if league_mode == "Chasing" else min_gain + 2.0
    shortlist = []

    for _, out_row in squad_df.sort_values("Transfer Score", ascending=True).iterrows():
        out_price = float(out_row["Price (£m)"])
        out_status = str(out_row.get("status", "a"))
        max_buy_price = out_price + bank_m

        flagged = is_flagged(out_status, out_row.get("news", ""))
        min_buy_price = 0.0 if flagged else max(3.5, out_price - 2.2)

        pos_cands = candidates_df[
            (candidates_df["Position"] == out_row["Position"])
            & (candidates_df["Price (£m)"] <= max_buy_price)
            & (candidates_df["Price (£m)"] >= min_buy_price)
            & (candidates_df["Transfer Score"] >= out_row["Transfer Score"] + effective_min_gain)
            & (candidates_df["status"].fillna("a") == "a")
        ].copy()

        valid_cands = []
        for _, c_row in pos_cands.iterrows():
            current_cnt = my_clubs.get(c_row["team"], 0)
            if c_row["team"] == out_row["team"]:
                current_cnt -= 1
            if current_cnt < max_per_club:
                row_copy = c_row.copy()
                if league_mode == "Chasing":
                    row_copy["_adj_score"] = float(c_row["Transfer Score"]) + (8.0 if int(c_row["id"]) not in rival_ids else -6.0)
                else:
                    row_copy["_adj_score"] = float(c_row["Transfer Score"]) + (8.0 if int(c_row["id"]) in rival_ids else 0.0)
                valid_cands.append(row_copy)

        if valid_cands:
            best_in = pd.DataFrame(valid_cands).sort_values("_adj_score", ascending=False).iloc[0]
            shortlist.append({
                "Sell": f"{out_row['web_name']} ({out_row['Short']}, £{out_price:.1f}m)",
                "Buy": f"{best_in['web_name']} ({best_in['Short']}, £{float(best_in['Price (£m)']):.1f}m)",
                "Pos": out_row["Position"],
                "Out Score": out_row["Transfer Score"],
                "In Score": best_in["Transfer Score"],
                "Score Gain": round(float(best_in["Transfer Score"]) - float(out_row["Transfer Score"]), 1),
                "Rival Tag": "Rival Core" if int(best_in["id"]) in rival_ids else "Differential",
                "In Status": best_in.get("status", "a"),
                "New Fixture Run": best_in["Upcoming Run"],
            })

    return sorted(shortlist, key=lambda x: x["Score Gain"], reverse=True)[:6]


def render_player_card(row: pd.Series, badge_tag: str = "") -> str:
    short = str(row.get("Short", ""))
    bg, fg = CLUB_COLORS.get(short, ("#1E293B", "#FFFFFF"))
    border = "1px solid rgba(11,27,58,0.25)" if bg.upper() == "#FFFFFF" else "1px solid rgba(255,255,255,0.35)"
    name = str(row["web_name"])
    fx_label = str(row.get("Next Fixture", "—"))
    xp = row.get("Next GW xP", row.get("xP", 0))
    price = row.get("Price (£m)", 0)
    fdr_bg, fdr_fg = fdr_style(row.get("Next FDR", 3))
    status = str(row.get("status", "a"))
    news = str(row.get("news", "") or "").strip()

    tag_html = f'<span class="fpl-badge">{badge_tag}</span>' if badge_tag else ""
    flag_html = ""
    if status != "a" or news:
        flag_color = "#E5484D" if status in ("i", "s", "u", "n") else "#F59E0B"
        flag_html = f'<span class="fpl-flag" style="background:{flag_color};" title="{html.escape(news)}">!</span>'

    return (
        f'<div class="fpl-player-card">'
        f'{tag_html}{flag_html}'
        f'<div class="fpl-shirt" style="background:{bg};color:{fg};border:{border};">{short}</div>'
        f'<div class="fpl-name">{html.escape(name)}</div>'
        f'<div class="fpl-meta">£{float(price):.1f}m · {xp} xP</div>'
        f'<div class="fpl-fx" style="background:{fdr_bg};color:{fdr_fg};">{html.escape(fx_label)}</div>'
        f'</div>'
    )


def render_pitch_html(starting_df: pd.DataFrame, bench_df: pd.DataFrame, cap_id: int, vc_id: int) -> str:
    def get_tag(pid):
        if pid == cap_id:
            return "C"
        if pid == vc_id:
            return "V"
        return ""

    gkps = starting_df[starting_df["Position"] == "GKP"]
    defs = starting_df[starting_df["Position"] == "DEF"]
    mids = starting_df[starting_df["Position"] == "MID"]
    fwds = starting_df[starting_df["Position"] == "FWD"]

    def row_html(df_slice):
        cards = "".join(render_player_card(r, get_tag(int(r["id"]))) for _, r in df_slice.iterrows())
        return f'<div class="fpl-pitch-row">{cards}</div>'

    bench_cards = "".join(render_player_card(r, "") for _, r in bench_df.iterrows())

    style_block = """
<style>
.fpl-pitch-wrap {
    position: relative;
    background: repeating-linear-gradient(180deg, #2fb15a 0px, #2fb15a 64px, #29a652 64px, #29a652 128px);
    border-radius: 18px;
    padding: 22px 14px;
    margin-bottom: 16px;
    overflow: hidden;
    box-shadow: 0 6px 20px rgba(11,27,58,0.12);
}
.fpl-pitch-wrap::before {
    content: '';
    position: absolute;
    top: 0; left: 50%;
    width: 46%; height: 70px;
    transform: translateX(-50%);
    border: 2px solid rgba(255,255,255,0.55);
    border-top: none;
    border-radius: 0 0 8px 8px;
}
.fpl-pitch-wrap::after {
    content: '';
    position: absolute;
    left: 14px; right: 14px; bottom: 0;
    height: 2px;
    background: rgba(255,255,255,0.55);
}
.fpl-pitch-row {
    position: relative;
    z-index: 1;
    display: flex;
    justify-content: center;
    flex-wrap: wrap;
    gap: 14px;
    margin: 14px 0;
}
.fpl-player-card {
    position: relative;
    width: 112px;
    text-align: center;
    background: #ffffff;
    border-radius: 12px;
    padding: 10px 6px 8px 6px;
    color: #0B1B3A;
    box-shadow: 0 2px 8px rgba(11,27,58,0.18);
}
.fpl-shirt {
    width: 50px;
    height: 44px;
    margin: 0 auto 6px auto;
    border-radius: 8px 8px 14px 14px;
    display: flex;
    align-items: center;
    justify-content: center;
    font-weight: 800;
    font-size: 12px;
    letter-spacing: 0.5px;
}
.fpl-name {
    font-weight: 800;
    font-size: 13px;
    line-height: 1.2;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    padding: 0 2px;
}
.fpl-meta {
    font-size: 11px;
    color: #64748B;
    margin: 2px 0 6px 0;
}
.fpl-fx {
    font-size: 11px;
    font-weight: 700;
    border-radius: 6px;
    padding: 4px 0;
}
.fpl-badge {
    position: absolute;
    top: -6px;
    right: -6px;
    background: #0B1B3A;
    color: #ffffff;
    font-size: 10px;
    font-weight: 800;
    width: 20px; height: 20px;
    line-height: 20px;
    border-radius: 50%;
    border: 2px solid #ffffff;
}
.fpl-flag {
    position: absolute;
    top: -6px;
    left: -6px;
    color: #ffffff;
    font-size: 11px;
    font-weight: 800;
    width: 20px; height: 20px;
    line-height: 20px;
    border-radius: 50%;
    border: 2px solid #ffffff;
}
.fpl-bench-box {
    background: #F5F7FA;
    border: 1px solid #E3E8EF;
    border-radius: 14px;
    padding: 12px 12px 6px 12px;
    margin-bottom: 18px;
}
.fpl-bench-title {
    font-weight: 800;
    font-size: 13px;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    color: #64748B;
    margin-bottom: 6px;
}
.fpl-bench-box .fpl-player-card { box-shadow: 0 1px 4px rgba(11,27,58,0.12); }
</style>
"""

    pitch_body = (
        f'<div class="fpl-pitch-wrap">'
        f'{row_html(gkps)}'
        f'{row_html(defs)}'
        f'{row_html(mids)}'
        f'{row_html(fwds)}'
        f'</div>'
        f'<div class="fpl-bench-box">'
        f'<div class="fpl-bench-title">Substitutes (in bench order)</div>'
        f'<div class="fpl-pitch-row" style="margin:6px 0;">{bench_cards}</div>'
        f'</div>'
    )

    return compact_html(style_block + pitch_body)


def _compact_player_list(df: pd.DataFrame) -> list:
    items = []
    for _, r in df.iterrows():
        entry = {
            "name": r["web_name"],
            "pos": r["Position"],
            "club": r["Short"],
            "price": r["Price (£m)"],
            "form": r["form_num"],
            "gw_xp": r.get("Next GW xP", 0.0),
            "xp": r["xP"],
            "own_pct": r.get("selected_by_percent", ""),
            "next_fx": r["Next Fixture"],
            "fx": r["Upcoming Run"],
        }
        if str(r.get("status", "a")) != "a":
            entry["status"] = r["status"]
        news_str = str(r.get("news", "") or "").strip()
        if news_str:
            entry["news"] = news_str[:70]
        items.append(entry)
    return items


def _extract_groq_text(completion) -> str:
    if not completion or not getattr(completion, "choices", None):
        return ""
    choice = completion.choices[0]
    msg = getattr(choice, "message", None)
    content = getattr(msg, "content", None)

    if isinstance(content, str) and content.strip():
        return content.strip()

    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict) and block.get("type") in ("text", "output_text"):
                parts.append(block.get("text", ""))
            elif hasattr(block, "text") and getattr(block, "text"):
                parts.append(block.text)
        joined = "\n".join(p for p in parts if p).strip()
        if joined:
            return joined

    finish_reason = getattr(choice, "finish_reason", "unknown")
    return f"Model returned no text (finish_reason: `{finish_reason}`). Try selecting `llama-3.1-8b-instant`."


def run_groq_coach_briefing(
    api_key: str,
    model_name: str,
    target_gw: int,
    horizon: int,
    bank_m: float,
    free_transfers: int,
    max_per_club: int,
    league_mode: str,
    rival_core_names: list,
    unowned_rival_threats: list,
    diff_candidates_df: pd.DataFrame,
    best_xi_info: dict,
    squad_df: pd.DataFrame,
    candidates_df: pd.DataFrame,
    guarded_shortlist: list,
    plan_moves: list,
    manual_moves: list,
    headlines: list,
    custom_focus: str,
) -> str:
    client = Groq(api_key=api_key.strip())

    top_cands_df = (
        candidates_df[candidates_df["status"].fillna("a") == "a"]
        .sort_values("xP", ascending=False)
        .head(10)
    )
    top_diff_df = diff_candidates_df.head(8) if not diff_candidates_df.empty else pd.DataFrame()
    flagged_squad = [
        {
            "name": r["web_name"],
            "club": r["Short"],
            "status": r["status"],
            "chance": r.get("chance_of_playing_next_round"),
            "news": str(r.get("news", "") or "")[:80],
        }
        for _, r in squad_df.iterrows()
        if is_flagged(r.get("status", "a"), r.get("news", ""))
    ]

    cap_name = best_xi_info["captain"]["web_name"]
    cap_club = best_xi_info["captain"]["Short"]
    cap_fx = best_xi_info["captain"]["Next Fixture"]
    vc_name = best_xi_info["vice_captain"]["web_name"]
    vc_club = best_xi_info["vice_captain"]["Short"]

    payload = {
        "gw": target_gw,
        "weeks": horizon,
        "league_mode": league_mode,
        "bank": bank_m,
        "free_transfers": free_transfers,
        "club_cap": max_per_club,
        "rival_core_players": rival_core_names[:20],
        "unowned_rival_threats": unowned_rival_threats[:12],
        "top_diff_targets": _compact_player_list(top_diff_df) if not top_diff_df.empty else [],
        "best_formation": best_xi_info["formation"],
        "suggested_cap": f"{cap_name} ({cap_club}, {cap_fx})",
        "suggested_vc": f"{vc_name} ({vc_club})",
        "best_xi": _compact_player_list(best_xi_info["starting_xi"]),
        "bench": _compact_player_list(best_xi_info["bench_xi"]),
        "flagged_players": flagged_squad,
        "headlines": [{"title": h["title"][:90], "hits": h["hits"]} for h in headlines[:4]],
        "manual_moves": manual_moves,
        "model_moves": plan_moves[:3],
        "shortlist": guarded_shortlist[:3],
        "top_ins": _compact_player_list(top_cands_df),
        "focus": custom_focus.strip()[:100],
    }

    mode_rule = (
        "User is CHASING in mini-leagues: emphasize high-upside differentials not in rival_core_players, "
        "controlled variance, and smart catch-up pivots without reckless hits."
        if league_mode == "Chasing"
        else "User is TOP OF MINI-LEAGUE: emphasize protecting the lead, covering dangerous unowned_rival_threats, "
        "and prioritizing reliable minutes/xP over high-risk punts."
    )

    system_prompt = (
        "You are a sharp, concise FPL mini-league strategist. Keep every point brief and grounded in the data. "
        f"{mode_rule} Respect free transfers, budget + bank, club cap, and injury/news flags."
    )

    user_prompt = (
        f"GW{target_gw} ({horizon}w) · Mode: {league_mode}. Give concise sections:\n"
        f"**Mini-League Posture & Rival Threats**: How {league_mode} shapes GW{target_gw} + biggest unowned rival threats.\n"
        f"**Best Differentials to Target**: Up to 3 specific differential/cover targets with why they fit {league_mode}.\n"
        f"**Captain & VC**: Best pick + 1 short sentence tailored to {league_mode}.\n"
        "**Best XI, News & Transfers**: Formation/lineup note, squad flags (or 'No major squad flags'), and manual/model transfer verdict.\n"
        + json.dumps(payload, separators=(",", ":"), default=str)
    )

    kwargs = {
        "model": model_name,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.2,
        "max_tokens": 2200,
    }
    if "gpt-oss" in model_name.lower():
        kwargs["reasoning_effort"] = "low"

    completion = client.chat.completions.create(**kwargs)
    return _extract_groq_text(completion)


def init_session_state(default_groq_key: str, default_gw: int = 1):
    defaults = {
        "manager_id_input": "",
        "gw_override": 0,
        "horizon": 5,
        "form_weight": 0.5,
        "bank_m": 0.5,
        "free_transfers": 1,
        "max_per_club": 3,
        "min_score_gain": 12.0,
        "league_mode": "Chasing",
        "rival_player_ids": [],
        "groq_api_key": default_groq_key,
        "groq_model": FALLBACK_GROQ_MODELS[0],
        "ai_focus": "",
        "num_manual_transfers": 1,
        "explorer_pos_filter": ["GKP", "DEF", "MID", "FWD"],
        "explorer_max_price": 16.0,
        "chip_target_gw": default_gw,
        "free_hit_budget": 100.0,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


inject_theme()

bootstrap, fixtures = load_fpl_data()
active_gw = get_active_or_latest_gw(bootstrap["events"])

teams_df = pd.DataFrame(bootstrap["teams"])
id_to_short_map = dict(zip(teams_df["id"], teams_df["short_name"]))
pos_map = {et["id"]: et["singular_name_short"] for et in bootstrap["element_types"]}
players_df = pd.DataFrame(bootstrap["elements"])

env_groq_key = get_default_groq_key()
init_session_state(env_groq_key, active_gw)

st.markdown(render_nav(active_gw, st.session_state["league_mode"]), unsafe_allow_html=True)
st.markdown(render_hero(active_gw, get_next_deadline_text(bootstrap["events"])), unsafe_allow_html=True)

with st.sidebar:
    st.header("Mini-League Strategy")
    st.radio(
        "League Position Mode",
        options=["Chasing", "Top of Mini-League"],
        key="league_mode",
        help="Chasing boosts differential upside to catch up; Top of Mini-League prioritizes covering rival threats and protecting your lead.",
    )

    st.divider()
    st.header("Your Team & Weights")
    st.text_input("FPL Manager ID", key="manager_id_input")
    st.number_input("Gameweek Override (0 = Next GW)", min_value=0, max_value=38, step=1, key="gw_override")
    st.slider("Lookahead Gameweeks", min_value=3, max_value=8, step=1, key="horizon")
    st.slider("Form Weight", 0.0, 1.0, step=0.05, key="form_weight")
    fixture_weight_sb = 1.0 - st.session_state["form_weight"]
    st.caption(f"Fixture Swing Weight: **{fixture_weight_sb:.2f}**")
    st.number_input("In-the-Bank (£m)", min_value=0.0, max_value=30.0, step=0.1, key="bank_m")
    st.slider("Free Transfers Available", min_value=0, max_value=5, step=1, key="free_transfers")
    st.selectbox("Max Players per Club", [3, 4, 5], key="max_per_club")
    st.slider("Min Metric Gain to Shortlist", min_value=5.0, max_value=30.0, step=1.0, key="min_score_gain")

    st.divider()
    st.header("Groq AI Analyst")
    st.text_input(
        "Groq API Key",
        type="password",
        key="groq_api_key",
        help="Paste your Groq API key (gsk_...) to enable AI captaincy, XI & transfer advice.",
    )
    if env_groq_key:
        st.caption("✅ Using GROQ_API_KEY from secrets / environment")
    available_models = fetch_available_groq_models(st.session_state["groq_api_key"])
    if st.session_state["groq_model"] not in available_models:
        st.session_state["groq_model"] = available_models[0]
    st.selectbox("Groq Model", available_models, key="groq_model")
    groq_model = st.session_state["groq_model"]
    st.text_input(
        "Optional Prompt Focus",
        placeholder="e.g. Differentials to gain 25 pts on leader",
        key="ai_focus",
    )

with st.expander("Quick Setup: Manager ID, League Mode, Bank & AI Key", expanded=not st.session_state["manager_id_input"].strip()):
    if "mobile_manager_id_sync" not in st.session_state:
        st.session_state["mobile_manager_id_sync"] = st.session_state["manager_id_input"]
    if "mobile_league_mode_sync" not in st.session_state:
        st.session_state["mobile_league_mode_sync"] = st.session_state["league_mode"]
    if "mobile_bank_sync" not in st.session_state:
        st.session_state["mobile_bank_sync"] = float(st.session_state["bank_m"])
    if "mobile_groq_sync" not in st.session_state:
        st.session_state["mobile_groq_sync"] = st.session_state["groq_api_key"]

    q1, q2, q3, q4 = st.columns([2, 1.5, 1, 2])
    with q1:
        st.text_input(
            "FPL Manager ID",
            key="mobile_manager_id_sync",
            on_change=lambda: st.session_state.update({"manager_id_input": st.session_state["mobile_manager_id_sync"]}),
        )
    with q2:
        st.selectbox(
            "League Mode",
            options=["Chasing", "Top of Mini-League"],
            key="mobile_league_mode_sync",
            on_change=lambda: st.session_state.update({"league_mode": st.session_state["mobile_league_mode_sync"]}),
        )
    with q3:
        st.number_input(
            "Bank (£m)",
            min_value=0.0,
            max_value=30.0,
            step=0.1,
            key="mobile_bank_sync",
            on_change=lambda: st.session_state.update({"bank_m": st.session_state["mobile_bank_sync"]}),
        )
    with q4:
        st.text_input(
            "Groq API Key",
            type="password",
            key="mobile_groq_sync",
            on_change=lambda: st.session_state.update({"groq_api_key": st.session_state["mobile_groq_sync"]}),
        )
    if env_groq_key:
        st.caption("✅ GROQ_API_KEY loaded from Streamlit Secrets")

manager_id_input = st.session_state["manager_id_input"]
gw_override = int(st.session_state["gw_override"])
horizon = int(st.session_state["horizon"])
form_weight = float(st.session_state["form_weight"])
fixture_weight = 1.0 - form_weight
bank_m = float(st.session_state["bank_m"])
free_transfers = int(st.session_state["free_transfers"])
max_per_club = int(st.session_state["max_per_club"])
min_score_gain = float(st.session_state["min_score_gain"])
league_mode = st.session_state["league_mode"]
groq_api_key = st.session_state["groq_api_key"]
ai_focus = st.session_state["ai_focus"]

target_gw = gw_override if gw_override > 0 else active_gw
swing_df = build_fixture_swing_df(teams_df, fixtures, target_gw, horizon)

players_df["Position"] = players_df["element_type"].map(pos_map)
players_df["Price (£m)"] = players_df["now_cost"] / 10.0
players_df["form_num"] = pd.to_numeric(players_df["form"], errors="coerce").fillna(0.0)
players_df["ict_num"] = pd.to_numeric(players_df["ict_index"], errors="coerce").fillna(0.0)
if "status" not in players_df.columns:
    players_df["status"] = "a"
if "news" not in players_df.columns:
    players_df["news"] = ""
if "chance_of_playing_next_round" not in players_df.columns:
    players_df["chance_of_playing_next_round"] = None

players_df = players_df.merge(
    swing_df[["team_id", "Short", "Next Fixture", "Next FDR", "Fixture Swing Score", "Avg FDR", "Upcoming Run", "Fixture List"]],
    left_on="team",
    right_on="team_id",
    how="left",
)

players_df["Form Score"] = min_max_norm(players_df["form_num"])
players_df["Transfer Score"] = (
    form_weight * players_df["Form Score"] + fixture_weight * players_df["Fixture Swing Score"].fillna(50.0)
).round(1)

finished_gws = max(1, sum(1 for ev in bootstrap["events"] if ev.get("finished")))
ppg_source = players_df["points_per_game"] if "points_per_game" in players_df.columns else players_df["form_num"]
players_df["ppg_num"] = pd.to_numeric(ppg_source, errors="coerce").fillna(0.0)
players_df["minutes_share"] = (pd.to_numeric(players_df["minutes"], errors="coerce").fillna(0.0) / (90.0 * finished_gws)).clip(0, 1)
players_df["Next GW xP"] = players_df.apply(next_gw_xp, axis=1)
players_df["xP"] = players_df.apply(project_points, axis=1)

player_lookup_df = players_df.sort_values(["total_points", "xP"], ascending=[False, False])
all_player_ids = player_lookup_df["id"].astype(int).tolist()
player_label_map = {
    int(r["id"]): f"{r['web_name']} ({r['Position']}, {r['Short']}, £{float(r['Price (£m)']):.1f}m)"
    for _, r in player_lookup_df.iterrows()
}

section_title("Mini-League Rivals & Strategy", f"Mode: {league_mode} · Add main players your mini-league rivals own")
with st.container(border=True):
    r_col1, r_col2 = st.columns([2, 1])
    with r_col1:
        valid_saved_ids = [pid for pid in st.session_state["rival_player_ids"] if pid in player_label_map]
        st.session_state["rival_player_ids"] = valid_saved_ids
        selected_rival_ids = st.multiselect(
            "Main Players Owned by Mini-League Rivals",
            options=all_player_ids,
            key="rival_player_ids",
            format_func=lambda pid: player_label_map.get(pid, str(pid)),
            placeholder="Search and select players your rivals own (e.g. Haaland, Saka, Palmer...)",
        )
    with r_col2:
        if "main_league_mode_radio" not in st.session_state:
            st.session_state["main_league_mode_radio"] = st.session_state["league_mode"]
        st.radio(
            "Decision Making Posture",
            options=["Chasing", "Top of Mini-League"],
            key="main_league_mode_radio",
            on_change=lambda: st.session_state.update(
                {"league_mode": st.session_state["main_league_mode_radio"]}
            ),
        )
        league_mode = st.session_state["league_mode"]
        if league_mode == "Chasing":
            st.caption("🎯 **Chasing:** Prioritizes differentials off rival core list + high upside to close the gap.")
        else:
            st.caption("🛡️ **Top of Mini-League:** Prioritizes high-minutes reliability + covering dangerous rival core picks.")

rival_ids_set = set(st.session_state["rival_player_ids"])
rival_core_names = [player_label_map[pid] for pid in st.session_state["rival_player_ids"] if pid in player_label_map]

tab1, tab2, tab3 = st.tabs(["My Team", "Fixture Ticker", "Player Explorer"])

with tab1:
    clean_id = manager_id_input.strip()
    if clean_id.isdigit():
        mgr_id = int(clean_id)
        picks_data, loaded_gw, err_msg = load_user_picks_with_fallback(mgr_id, target_gw)

        if picks_data and "picks" in picks_data:
            if loaded_gw != target_gw:
                st.info(f"GW{target_gw} picks aren't available yet—showing **GW{loaded_gw}** picks.")

            picks_list = picks_data["picks"]
            picked_ids = [p["element"] for p in picks_list]
            position_order = {p["element"]: p["position"] for p in picks_list}

            base_squad = players_df[players_df["id"].isin(picked_ids)].copy()
            base_squad["slot"] = base_squad["id"].map(position_order)
            base_squad = base_squad.sort_values("slot")

            cap_slot = next((p["position"] for p in picks_list if p.get("is_captain")), None)
            base_entries = squad_to_entries(base_squad)
            ceiling = compute_ceiling(players_df, base_entries)
            before_rating_info = compute_team_rating(base_entries, cap_slot, ceiling)
            before_rating = before_rating_info["rating"]

            section_title("Manual Transfer Simulator", "Enter up to 3 manual swaps and rate their impact on your team")
            with st.container(border=True):
                num_manual = int(
                    st.selectbox(
                        "Number of Manual Transfers",
                        [0, 1, 2, 3],
                        key="num_manual_transfers",
                    )
                )
                manual_pairs = []
                running_squad = base_squad.copy()

                for idx_m in range(num_manual):
                    c_out, c_in = st.columns(2)
                    sell_options = running_squad["id"].tolist()
                    sell_labels = {
                        int(r["id"]): f"{r['web_name']} ({r['Position']}, {r['Short']}, £{float(r['Price (£m)']):.1f}m)"
                        for _, r in running_squad.iterrows()
                    }
                    default_out_id = sell_options[0] if sell_options else None
                    for pid in sell_options:
                        if "mitchell" in str(running_squad[running_squad["id"] == pid]["web_name"].iloc[0]).lower():
                            default_out_id = pid
                            break

                    out_key = f"manual_out_{idx_m}"
                    if out_key not in st.session_state or st.session_state[out_key] not in sell_options:
                        st.session_state[out_key] = default_out_id

                    with c_out:
                        out_id = st.selectbox(
                            f"Transfer #{idx_m + 1} — Sell",
                            options=sell_options,
                            format_func=lambda pid: sell_labels.get(pid, str(pid)),
                            key=out_key,
                        )
                    out_pos = str(running_squad[running_squad["id"] == out_id]["Position"].iloc[0])
                    out_price = float(running_squad[running_squad["id"] == out_id]["Price (£m)"].iloc[0])

                    current_ids_set = set(running_squad["id"].tolist())
                    buy_pool = players_df[
                        (players_df["Position"] == out_pos) & (~players_df["id"].isin(current_ids_set))
                    ].sort_values(["Next GW xP", "xP"], ascending=[False, False])

                    buy_options = buy_pool["id"].tolist()
                    buy_labels = {
                        int(r["id"]): f"{r['web_name']} ({r['Short']}, £{float(r['Price (£m)']):.1f}m · {r['Next GW xP']} GW xP)"
                        for _, r in buy_pool.iterrows()
                    }
                    default_in_id = buy_options[0] if buy_options else None
                    for bid in buy_options:
                        b_name = str(buy_pool[buy_pool["id"] == bid]["web_name"].iloc[0]).lower()
                        if "jacquet" in b_name:
                            default_in_id = bid
                            break

                    in_key = f"manual_in_{idx_m}"
                    if in_key not in st.session_state or st.session_state[in_key] not in buy_options:
                        st.session_state[in_key] = default_in_id

                    with c_in:
                        in_id = st.selectbox(
                            f"Transfer #{idx_m + 1} — Buy ({out_pos}, max £{out_price + bank_m:.1f}m)",
                            options=buy_options,
                            format_func=lambda pid: buy_labels.get(pid, str(pid)),
                            key=in_key,
                        )

                    manual_pairs.append((int(out_id), int(in_id)))
                    running_squad, _, _ = apply_manual_transfers(running_squad, players_df, [(int(out_id), int(in_id))], bank_m)

            active_squad, updated_bank, manual_moves = apply_manual_transfers(
                base_squad, players_df, manual_pairs, bank_m
            )
            after_entries = squad_to_entries(active_squad)
            after_rating_info = compute_team_rating(after_entries, cap_slot, ceiling)
            after_rating = after_rating_info["rating"]
            rating_diff = after_rating - before_rating

            club_counts_after = active_squad["team"].value_counts().to_dict()
            over_club = [
                teams_df[teams_df["id"] == tid]["short_name"].iloc[0]
                for tid, cnt in club_counts_after.items()
                if cnt > max_per_club and not teams_df[teams_df["id"] == tid].empty
            ]
            if updated_bank < -1e-9:
                st.warning(f"Manual transfers put you **£{abs(updated_bank):.1f}m over budget** (remaining bank: £{updated_bank:.1f}m).")
            if over_club:
                st.warning(f"Manual transfers exceed the **{max_per_club}-per-club** limit for: {', '.join(over_club)}.")

            if manual_moves:
                st.markdown("**Manual Transfer Rating Breakdown**")
                for mv in manual_moves:
                    st.write(
                        f"- **Sell {mv['sell']} (£{mv['sell_price']:.1f}m) → Buy {mv['buy']} (£{mv['buy_price']:.1f}m)**: "
                        f"Bank `{mv['bank_delta']:+.1f}m`, Next GW xP `{mv['gw_xp_delta']:+.1f}`, Horizon xP `{mv['xp_delta']:+.1f}`."
                    )

            best_xi_info = pick_best_xi_and_captain(active_squad, league_mode=league_mode, rival_ids=rival_ids_set)
            best_xi = best_xi_info["starting_xi"]
            best_bench = best_xi_info["bench_xi"]
            cap_row = best_xi_info["captain"]
            vc_row = best_xi_info["vice_captain"]

            flagged_mask = (active_squad["status"] != "a") | (active_squad["news"].fillna("").astype(str).str.strip() != "")
            flagged_count = int(flagged_mask.sum())
            active_ids = set(active_squad["id"].astype(int).tolist())
            candidates = players_df[~players_df["id"].isin(active_ids)].copy()

            unowned_rival_df = players_df[
                (players_df["id"].isin(rival_ids_set)) & (~players_df["id"].isin(active_ids))
            ].sort_values(["Next GW xP", "xP"], ascending=[False, False])
            unowned_rival_threats = [
                f"{r['web_name']} ({r['Position']}, {r['Short']}, £{float(r['Price (£m)']):.1f}m · {r['Next GW xP']} GW xP)"
                for _, r in unowned_rival_df.iterrows()
            ]
            my_clubs = active_squad["team"].value_counts().to_dict()
            diff_df = build_differential_picks(
                candidates_df=candidates,
                squad_df=active_squad,
                bank_m=updated_bank,
                max_per_club=max_per_club,
                my_clubs=my_clubs,
                rival_ids=rival_ids_set,
                league_mode=league_mode,
            )

            plan_result = build_transfer_plan(
                after_entries,
                candidates,
                players_df,
                updated_bank,
                max_per_club,
                horizon,
                cap_slot,
                league_mode=league_mode,
                rival_ids=rival_ids_set,
            )
            plan_result["base"]["rating"] = after_rating
            plan_result["base"]["team_xp"] = after_rating_info["team_xp"]
            plan_result["base"]["flagged"] = after_rating_info["flagged"]

            rating_sub = (
                f"{rating_diff:+.1f} vs before manual moves (was {before_rating:.1f})"
                if manual_moves
                else (
                    f"{plan_result['final_rating'] - after_rating:+.1f} after {len(plan_result['moves'])} model move(s)"
                    if plan_result["moves"]
                    else "No upgrades above your threshold"
                )
            )

            section_title(f"Manager {mgr_id}", f"{league_mode} setup for GW{target_gw} (picks from GW{loaded_gw})")
            st.markdown(
                render_stats(
                    [
                        ("Best captain", f"{cap_row['web_name']}", f"{cap_row['Short']} {cap_row['Next Fixture']} · VC: {vc_row['web_name']}"),
                        ("Best formation", f"{best_xi_info['formation']}", f"XI xP: {best_xi['Next GW xP'].sum():.1f} GW{target_gw}"),
                        ("Team rating", f"{after_rating:.1f}/100", rating_sub),
                        ("Rival threats", f"{len(unowned_rival_threats)}", f"Of {len(rival_ids_set)} rival core · Bank £{updated_bank:.1f}m"),
                    ]
                ),
                unsafe_allow_html=True,
            )

            if unowned_rival_threats:
                st.warning(
                    "**Unowned Rival Core Threats:** " + " · ".join(unowned_rival_threats[:6])
                )

            section_title("Best XI & Captaincy", f"Recommended {best_xi_info['formation']} lineup ({league_mode} bias) for GW{target_gw}")
            st.markdown(
                render_pitch_html(best_xi, best_bench, int(cap_row["id"]), int(vc_row["id"])),
                unsafe_allow_html=True,
            )

            section_title("Chip Strategy Planner", f"Optimal GW & squad recommendations across GW{target_gw}–GW{target_gw + horizon - 1}")
            with st.container(border=True):
                squad_total_val = round(float(active_squad["Price (£m)"].sum()) + float(updated_bank), 1)
                avail_gws = list(range(target_gw, target_gw + horizon))
                if st.session_state["chip_target_gw"] not in avail_gws:
                    st.session_state["chip_target_gw"] = avail_gws[0]

                c_ctl1, c_ctl2 = st.columns([1.2, 1.8])
                with c_ctl1:
                    chip_gw = int(
                        st.selectbox(
                            "Free Hit Target Gameweek",
                            options=avail_gws,
                            format_func=lambda g: f"GW{g}",
                            key="chip_target_gw",
                        )
                    )
                with c_ctl2:
                    fh_budget = float(
                        st.number_input(
                            "Free Hit / Wildcard Squad Budget (£m)",
                            min_value=70.0,
                            max_value=130.0,
                            step=0.1,
                            key="free_hit_budget",
                        )
                    )
                st.caption(f"Tip: Standard FPL budget is **£100.0m** (your active squad + bank value is **£{squad_total_val:.1f}m**).")

                tc_res = find_best_triple_captain(
                    active_squad=active_squad,
                    start_gw=target_gw,
                    horizon=horizon,
                    league_mode=league_mode,
                    rival_ids=rival_ids_set,
                )
                bb_res = find_best_bench_boost(
                    active_squad=active_squad,
                    best_xi_info=best_xi_info,
                    start_gw=target_gw,
                    horizon=horizon,
                )
                fh_res = suggest_free_hit_for_gw(
                    players_df=players_df,
                    target_chip_gw=chip_gw,
                    budget_m=fh_budget,
                    max_per_club=max_per_club,
                    id_to_short=id_to_short_map,
                    fixtures=fixtures,
                    league_mode=league_mode,
                    rival_ids=rival_ids_set,
                )
                wc_res = find_best_wildcard_plan(
                    active_squad=active_squad,
                    players_df=players_df,
                    start_gw=target_gw,
                    horizon=horizon,
                    budget_m=fh_budget,
                    max_per_club=max_per_club,
                    id_to_short=id_to_short_map,
                    fixtures=fixtures,
                    league_mode=league_mode,
                    rival_ids=rival_ids_set,
                )

                tc_best = tc_res.get("best", {})
                bb_best = bb_res.get("best", {})
                wc_meta = wc_res.get("best_meta", {})

                st.markdown(
                    render_stats(
                        [
                            (
                                "Triple Captain",
                                f"{tc_best.get('GW', '—')} · {tc_best.get('Best TC Pick', '—')}",
                                f"+{tc_best.get('Extra vs 2x', 0.0)} extra pts ({tc_best.get('3x Cap Pts', 0.0)} 3x pts)",
                            ),
                            (
                                "Bench Boost",
                                f"{bb_best.get('GW', '—')}",
                                f"Bench xP: {bb_best.get('Bench xP', 0.0)} · {bb_best.get('Active Bench', '—')}",
                            ),
                            (
                                "Free Hit",
                                f"GW{chip_gw}",
                                f"XI xP: {fh_res.get('xi_xp', 0.0)} · Cost £{fh_res.get('total_cost', 0.0):.1f}m",
                            ),
                            (
                                "Wildcard",
                                f"{wc_meta.get('GW', '—')}",
                                f"Horizon gain: {wc_meta.get('Horizon Gain', 0.0):+.1f} pts · £{wc_res.get('total_cost', 0.0):.1f}m",
                            ),
                        ]
                    ),
                    unsafe_allow_html=True,
                )

                chip_tab_tc, chip_tab_bb, chip_tab_fh, chip_tab_wc = st.tabs(
                    ["Triple Captain", "Bench Boost", "Free Hit Squad", "Wildcard Plan"]
                )

                with chip_tab_tc:
                    st.markdown(
                        f"**Best Triple Captain Window:** **{tc_best.get('GW', '—')}** on **{tc_best.get('Best TC Pick', '—')}** "
                        f"({tc_best.get('Fixture', '—')}, projected **{tc_best.get('3x Cap Pts', 0.0)}** pts as 3x captain)."
                    )
                    if not tc_res["table"].empty:
                        st.dataframe(tc_res["table"], width="stretch", hide_index=True)

                with chip_tab_bb:
                    st.markdown(
                        f"**Best Bench Boost Week:** **{bb_best.get('GW', '—')}** — projected **{bb_best.get('Bench xP', 0.0)}** bench xP "
                        f"({bb_best.get('Bench Breakdown', '—')})."
                    )
                    if not bb_res["table"].empty:
                        st.dataframe(bb_res["table"], width="stretch", hide_index=True)

                with chip_tab_fh:
                    fh_squad = fh_res.get("squad_15", pd.DataFrame())
                    fh_xi = fh_res.get("xi_info")
                    if not fh_squad.empty and fh_xi is not None:
                        fh_cap = fh_xi["captain"]
                        fh_vc = fh_xi["vice_captain"]
                        st.markdown(
                            f"**Suggested Free Hit Squad (GW{chip_gw}):** Cost **£{fh_res['total_cost']:.1f}m / £{fh_budget:.1f}m** · "
                            f"Formation **{fh_xi['formation']}** · Captain **{fh_cap['web_name']} ({fh_cap['Short']})** · VC **{fh_vc['web_name']}**"
                        )
                        st.markdown(
                            render_pitch_html(
                                fh_xi["starting_xi"],
                                fh_xi["bench_xi"],
                                int(fh_cap["id"]),
                                int(fh_vc["id"]),
                            ),
                            unsafe_allow_html=True,
                        )
                        st.dataframe(
                            fh_squad[["Position", "web_name", "Short", "Price (£m)", "Next Fixture", "Next GW xP", "xP"]]
                            .rename(columns={"Position": "Pos", "web_name": "Player", "Short": "Club", "Next Fixture": "Opponent", "Next GW xP": f"GW{chip_gw} xP"}),
                            width="stretch",
                            hide_index=True,
                        )
                    else:
                        st.info("Could not assemble a Free Hit squad within the selected budget.")

                with chip_tab_wc:
                    wc_squad = wc_res.get("squad_15", pd.DataFrame())
                    wc_xi = wc_res.get("xi_info")
                    st.markdown(
                        f"**Best Wildcard Week:** **{wc_meta.get('GW', '—')}** "
                        f"(15-man horizon xP: **{wc_meta.get('WC 15-Man Horizon xP', 0.0)}** vs current squad **{wc_meta.get('Your Squad Horizon xP', 0.0)}**, "
                        f"net gain **{wc_meta.get('Horizon Gain', 0.0):+.1f}** pts · cost **£{wc_res.get('total_cost', 0.0):.1f}m / £{fh_budget:.1f}m**)."
                    )
                    if not wc_squad.empty and wc_xi is not None:
                        wc_cap = wc_xi["captain"]
                        wc_vc = wc_xi["vice_captain"]
                        st.markdown(
                            render_pitch_html(
                                wc_xi["starting_xi"],
                                wc_xi["bench_xi"],
                                int(wc_cap["id"]),
                                int(wc_vc["id"]),
                            ),
                            unsafe_allow_html=True,
                        )
                        st.dataframe(
                            wc_squad[["Position", "web_name", "Short", "Price (£m)", "Next Fixture", "Next GW xP", "xP"]]
                            .rename(columns={"Position": "Pos", "web_name": "Player", "Short": "Club", "Next Fixture": "Opponent", "Next GW xP": f"GW{wc_res['best_gw']} xP"}),
                            width="stretch",
                            hide_index=True,
                        )
                    if not wc_res["table"].empty:
                        st.dataframe(wc_res["table"], width="stretch", hide_index=True)

            section_title(
                "Mini-League Differentials & Targets",
                "Catch-up differentials off rival list" if league_mode == "Chasing" else "Lead-protection & rival cover picks",
            )
            if not diff_df.empty:
                st.dataframe(
                    diff_df[
                        [
                            "web_name",
                            "Position",
                            "Short",
                            "Price (£m)",
                            "selected_by_percent",
                            "Next GW xP",
                            "xP",
                            "Fixture Swing Score",
                            "Diff Score",
                            "Angle",
                            "Upcoming Run",
                        ]
                    ]
                    .rename(
                        columns={
                            "web_name": "Player",
                            "Short": "Club",
                            "selected_by_percent": "Own %",
                        }
                    )
                    .head(12),
                    width="stretch",
                    hide_index=True,
                )

            section_title("Squad news & availability", f"{flagged_count} flagged player(s) in squad")
            flagged_df = active_squad[flagged_mask]
            if not flagged_df.empty:
                st.dataframe(
                    flagged_df[["web_name", "Position", "Short", "status", "chance_of_playing_next_round", "news", "Next Fixture"]]
                    .rename(
                        columns={
                            "web_name": "Player",
                            "Short": "Club",
                            "status": "Status",
                            "chance_of_playing_next_round": "Chance %",
                            "news": "FPL News",
                        }
                    ),
                    width="stretch",
                    hide_index=True,
                )
            else:
                st.success("All 15 squad players are currently marked available (`a`) with no FPL injury/news flags.")

            headlines = fetch_football_headlines(
                tuple(active_squad["web_name"].tolist()),
                tuple(active_squad["Short"].unique().tolist()),
            )
            if headlines:
                with st.expander("Recent Football Headlines Matching Your Squad"):
                    for h in headlines:
                        st.markdown(
                            compact_html(
                                f'<div class="ffh-news-card">'
                                f'<div class="ffh-news-title">{html.escape(h["title"])}</div>'
                                f'<div class="ffh-news-meta">Matches: {html.escape(h["hits"])}'
                                f'{(" · " + html.escape(h["published"])) if h["published"] else ""}</div>'
                                f'</div>'
                            ),
                            unsafe_allow_html=True,
                        )

            section_title("Team rating", "Your updated squad out of 100, and what further transfers add")
            st.markdown(render_rating_panel(plan_result), unsafe_allow_html=True)

            section_title("Squad metrics & projections", "Weakest links first")
            squad_disp = active_squad.copy()
            squad_disp["Rival Core"] = squad_disp["id"].isin(rival_ids_set).map({True: "Yes", False: "No"})
            st.dataframe(
                squad_disp[
                    [
                        "web_name",
                        "Position",
                        "Short",
                        "Price (£m)",
                        "form_num",
                        "Fixture Swing Score",
                        "Transfer Score",
                        "Next GW xP",
                        "xP",
                        "Rival Core",
                        "status",
                        "Upcoming Run",
                    ]
                ]
                .rename(columns={"web_name": "Player", "Short": "Club", "form_num": "Form", "status": "Avail"})
                .sort_values("Transfer Score", ascending=True),
                width="stretch",
                hide_index=True,
            )

            shortlist = build_guarded_shortlist(
                squad_df=active_squad,
                candidates_df=candidates,
                bank_m=updated_bank,
                max_per_club=max_per_club,
                my_clubs=my_clubs,
                min_gain=min_score_gain,
                league_mode=league_mode,
                rival_ids=rival_ids_set,
            )

            section_title("Transfer targets", f"Guarded metric shortlist — {league_mode} mode")
            if shortlist:
                st.dataframe(
                    pd.DataFrame(shortlist)[["Sell", "Buy", "Pos", "Out Score", "In Score", "Score Gain", "Rival Tag", "New Fixture Run"]],
                    width="stretch",
                    hide_index=True,
                )
            else:
                st.success("No clear metric upgrades above your threshold—your current squad looks solid to hold.")

            section_title("AI Coach Briefing", f"Captaincy, Differentials, Squad News & Transfers ({league_mode})")
            with st.container(border=True):
                ai_col1, ai_col2 = st.columns([1, 3])
                with ai_col1:
                    run_ai = st.button("Generate AI Coach Briefing", type="primary", width="stretch")
                with ai_col2:
                    st.caption(f"Tailored to **{league_mode}** mode, your rival core list, unowned rival threats, and differential metrics.")

                if run_ai:
                    if not groq_api_key.strip():
                        st.warning("Enter your **Groq API Key** in the sidebar or Quick Setup box first.")
                    else:
                        with st.spinner(f"Running AI coach briefing with {groq_model}..."):
                            try:
                                briefing = run_groq_coach_briefing(
                                    api_key=groq_api_key,
                                    model_name=groq_model,
                                    target_gw=target_gw,
                                    horizon=horizon,
                                    bank_m=updated_bank,
                                    free_transfers=free_transfers,
                                    max_per_club=max_per_club,
                                    league_mode=league_mode,
                                    rival_core_names=rival_core_names,
                                    unowned_rival_threats=unowned_rival_threats,
                                    diff_candidates_df=diff_df,
                                    best_xi_info=best_xi_info,
                                    squad_df=active_squad,
                                    candidates_df=candidates,
                                    guarded_shortlist=shortlist,
                                    plan_moves=plan_result["moves"],
                                    manual_moves=manual_moves,
                                    headlines=headlines,
                                    custom_focus=ai_focus,
                                )
                                st.session_state["groq_briefing"] = briefing
                            except Exception as exc:
                                st.error(f"Groq API error: {exc}")

                if "groq_briefing" in st.session_state:
                    st.markdown(st.session_state["groq_briefing"])
        else:
            st.error(f"Could not pull picks for Manager ID `{mgr_id}`. {err_msg or ''}")
            st.caption("Tip: Check your ID in the FPL browser URL (it's the number after `/entry/`), and try setting **Gameweek Override** in the sidebar.")
    else:
        st.info("Enter your **FPL Manager ID** in the Quick Setup box above (or the sidebar) to pull your live squad, analyze mini-league differentials, and get your GW plan.")

with tab2:
    section_title("Fixture ticker", f"Next {horizon} gameweeks from GW{target_gw}, best fixture swing first")
    st.markdown(build_ticker_html(teams_df, fixtures, swing_df, target_gw, horizon), unsafe_allow_html=True)

    section_title("Fixture swing scores")
    st.dataframe(
        swing_df[["Team", "Next Fixture", "Fixture Swing Score", "Avg FDR", "Upcoming Run"]],
        width="stretch",
        hide_index=True,
    )

with tab3:
    section_title("Player explorer", "All players ranked by transfer score")
    f1, f2 = st.columns([2, 1])
    with f1:
        pos_filter = st.multiselect(
            "Filter Position",
            ["GKP", "DEF", "MID", "FWD"],
            key="explorer_pos_filter",
        )
    with f2:
        max_price = st.slider("Max Price (£m)", 3.5, 16.0, step=0.1, key="explorer_max_price")

    filtered = players_df[
        (players_df["Position"].isin(pos_filter)) & (players_df["Price (£m)"] <= max_price)
    ].sort_values("Transfer Score", ascending=False)

    st.dataframe(
        filtered[["web_name", "Position", "Short", "Price (£m)", "form_num", "ict_num", "Fixture Swing Score", "Transfer Score", "Next GW xP", "xP"]]
        .rename(columns={"web_name": "Player", "Short": "Club", "form_num": "Form", "ict_num": "ICT"})
        .head(40),
        width="stretch",
        hide_index=True,
    )
