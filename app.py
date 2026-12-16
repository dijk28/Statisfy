import streamlit as st
import requests
import pandas as pd
import numpy as np
from scipy.stats import poisson
import time
from itertools import combinations

# Pagina configuratie
st.set_page_config(
    page_title="Statisfy - Betting Assistant",
    page_icon="⚽",
    layout="wide"
)

# Custom CSS voor mobiel en zichtbare header
st.markdown("""
    <style>
        #MainMenu {visibility: hidden;}
        footer {visibility: hidden;}
        header {visibility: visible !important;}
        [data-testid="stHeader"] { background-color: transparent; }
        .block-container {
            padding-top: 1rem;
            padding-bottom: 2rem;
            padding-left: 1rem;
            padding-right: 1rem;
        }
        @media (max-width: 768px) {
            .block-container {
                padding-top: 0.5rem;
                padding-left: 0.5rem;
                padding-right: 0.5rem;
            }
            h1 { font-size: 1.5rem !important; }
            h2 { font-size: 1.3rem !important; }
            h3 { font-size: 1.1rem !important; }
        }
    </style>
""", unsafe_allow_html=True)

# --- STATISFY LOGO ---
logo_html = """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 500 150" width="100%" height="100%">
  <defs>
    <linearGradient id="grad" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" style="stop-color:#2ECC71;stop-opacity:1" />
      <stop offset="100%" style="stop-color:#3498DB;stop-opacity:1" />
    </linearGradient>
  </defs>
  <rect width="500" height="150" rx="20" fill="#0E1117"/>
  <g transform="translate(30, 25)">
    <circle cx="50" cy="50" r="45" fill="none" stroke="url(#grad)" stroke-width="5" opacity="0.25"/>
    <rect x="30" y="55" width="10" height="20" rx="3" fill="#2ECC71"/>
    <rect x="45" y="35" width="10" height="40" rx="3" fill="#3498DB"/>
    <rect x="60" y="20" width="10" height="55" rx="3" fill="#2ECC71"/>
    <polyline points="35,50 50,30 65,15" fill="none" stroke="#FFFFFF" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>
    <circle cx="65" cy="15" r="4" fill="#FFFFFF"/>
  </g>
  <text x="145" y="92" font-family="system-ui, -apple-system, sans-serif" font-size="52" font-weight="800" fill="#FFFFFF">Stat<tspan fill="#2ECC71">isfy</tspan></text>
  <text x="148" y="118" font-family="system-ui, -apple-system, sans-serif" font-size="13" font-weight="500" fill="#8892B0" letter-spacing="2.5">DATA-DRIVEN BETTING</text>
</svg>
"""
st.markdown(logo_html, unsafe_allow_html=True)
st.markdown("---")

# --- ZIJBALK ---
st.sidebar.header("⚙️ Instellingen")
api_key_input = st.sidebar.text_input("Football-Data.org API Key", type="password", value="ccd41811b56d4cf6bb944d2a5d5286f7")
apifootball_key_input = st.sidebar.text_input("API-Football Key (Schoten)", type="password", value="")
apifootball_provider = st.sidebar.selectbox(
    "API-Football Provider",
    ["API-Sports direct (api-sports.io)", "RapidAPI"]
)
apifootball_season = st.sidebar.selectbox("Seizoen (API-Football)", [2026, 2025, 2024], index=0)

LEAGUES = {
    "Premier League": {"fd": "PL", "af": 39},
    "Championship": {"fd": "ELC", "af": 40},
    "Eredivisie": {"fd": "DED", "af": 88},
    "Bundesliga 1": {"fd": "BL1", "af": 78},
    "Bundesliga 2": {"fd": "BL2", "af": 79},
    "La Liga": {"fd": "PD", "af": 140},
    "Serie A": {"fd": "SA", "af": 135},
    "Swiss Super League": {"fd": "SSL", "af": 207},
    "Champions League": {"fd": "CL", "af": 2},
    "Europa League": {"fd": "EL", "af": 3}
}

st.sidebar.markdown("---")
st.sidebar.subheader("🎯 Selecteer Competitie")
selected_league_name = st.sidebar.selectbox("Kies competitie", list(LEAGUES.keys()))
league_code = LEAGUES[selected_league_name]["fd"]
apifootball_league_id = LEAGUES[selected_league_name]["af"]

# --- SESSION STATE INITIALISATIE ---
if "master_shortlist" not in st.session_state:
    st.session_state.master_shortlist = []
if "evaluation_results" not in st.session_state:
    st.session_state.evaluation_results = []
if "league_top_players" not in st.session_state:
    st.session_state.league_top_players = {}
if "analyzed_league" not in st.session_state:
    st.session_state.analyzed_league = None
if "player_shots_cache" not in st.session_state:
    st.session_state.player_shots_cache = {}

# --- CACHED API-FOOTBALL FUNCTIE (24 UUR CACHE) ---
@st.cache_data(ttl=86400, show_spinner=False)
def fetch_apifootball_player_shots(league_id, season, api_football_key, provider, max_pages=2):
    """
    Haalt spelerstatistieken (schoten & schoten op doel) op via API-Football v3
    met 24 uur caching (ttl=86400) om het gratis daglimiet te sparen.
    """
    clean_key = (api_football_key or "").strip()
    if not clean_key:
        return {"error": "Vul eerst links in de zijbalk bij 'API-Football Key (Schoten)' je sleutel in."}
    if not league_id:
        return {"error": "Geen competitie-ID beschikbaar voor API-Football."}

    if provider == "RapidAPI":
        url = "https://api-football-v1.p.rapidapi.com/v3/players"
        headers = {
            "x-rapidapi-key": clean_key,
            "x-rapidapi-host": "api-football-v1.p.rapidapi.com"
        }
    else:
        url = "https://v3.football.api-sports.io/players"
        headers = {
            "x-apisports-key": clean_key
        }

    rows = []

    for page in range(1, max_pages + 1):
        params = {"league": league_id, "season": season, "page": page}
        try:
            resp = requests.get(url, headers=headers, params=params, timeout=12)
            if resp.status_code != 200:
                return {"error": f"API-Football HTTP {resp.status_code} op pagina {page}: {resp.text[:180]}"}
            payload = resp.json()
            errors = payload.get("errors")
            if errors:
                err_msg = str(errors) if not isinstance(errors, dict) else ", ".join(f"{k}: {v}" for k, v in errors.items())
                return {"error": f"API-Football fout: {err_msg}"}

            response_items = payload.get("response", [])
            if not response_items:
                break

            for item in response_items:
                player_obj = item.get("player", {})
                stats_list = item.get("statistics", [])
                if not stats_list:
                    continue
                st_block = stats_list[0]
                team_name = st_block.get("team", {}).get("name", "-")
                games_played = st_block.get("games", {}).get("appearences") or 0
                goals = st_block.get("goals", {}).get("total") or 0
                assists = st_block.get("goals", {}).get("assists") or 0
                shots_obj = st_block.get("shots", {}) or {}
                shots_total = shots_obj.get("total") or 0
                shots_on = shots_obj.get("on") or 0

                per_match = round(shots_total / games_played, 2) if games_played > 0 else 0.0
                on_target_per_match = round(shots_on / games_played, 2) if games_played > 0 else 0.0

                rows.append({
                    "Speler": player_obj.get("name", "Onbekend"),
                    "Team": team_name,
                    "Duels": int(games_played),
                    "Goals": int(goals),
                    "Assists": int(assists),
                    "Schoten": int(shots_total),
                    "Schoten op Doel": int(shots_on),
                    "Schoten / Duel": per_match,
                    "Op Doel / Duel": on_target_per_match
                })

            paging = payload.get("paging", {})
            total_pages = paging.get("total", 1)
            if page >= total_pages:
                break
        except Exception as exc:
            return {"error": f"Verbindingsfout met API-Football: {exc}"}

    if not rows:
        return {"error": f"Geen speler-schotdata gevonden voor seizoen {season} (probeer een ander seizoen in de zijbalk)."}

    df_shots = pd.DataFrame(rows).sort_values(
        by=["Schoten op Doel", "Schoten"], ascending=[False, False]
    ).reset_index(drop=True)
    return {"data": df_shots}

# --- HULPFUNCTIE VOOR +- X2 PICKS & DUBBEL-COMBINATIES ---
def get_x2_candidates(shortlist, min_odd=1.90, max_odd=2.15):
    candidates = []
    if not shortlist:
        return candidates

    df_s = pd.DataFrame(shortlist).sort_values(by="Prob_Val", ascending=False).reset_index(drop=True)

    for _, r in df_s.iterrows():
        odd_val = float(r["Fair Odd"])
        if min_odd <= odd_val <= max_odd:
            candidates.append({
                "Type": "Single",
                "Wedstrijd": r["Wedstrijd"],
                "Pick": r["Categorie"],
                "Kans": int(round(float(r["Prob_Val"]) * 100)),
                "Odd": round(odd_val, 2)
            })

    top_pool = df_s.head(20).to_dict("records")
    for r1, r2 in combinations(top_pool, 2):
        if r1["Wedstrijd"] == r2["Wedstrijd"]:
            continue
        combo_odd = float(r1["Fair Odd"]) * float(r2["Fair Odd"])
        if min_odd <= combo_odd <= max_odd:
            combo_prob = float(r1["Prob_Val"]) * float(r2["Prob_Val"])
            candidates.append({
                "Type": "Combo (2)",
                "Wedstrijd": f"{r1['Wedstrijd']} + {r2['Wedstrijd']}",
                "Pick": f"{r1['Categorie']} + {r2['Categorie']}",
                "Kans": int(round(combo_prob * 100)),
                "Odd": round(combo_odd, 2)
            })

    candidates.sort(key=lambda x: (abs(x["Odd"] - 2.00), -x["Kans"]))
    return candidates

# --- HULPFUNCTIE VOOR VERTAKKENDE STAMBOOM WAARBIJ 1 SPECIFIEKE TAK AFSTERFT ---
def build_branching_tree_with_picks(
    step_picks,
    target_doubles=6,
    base_stake=20.0,
    skim_threshold=40.0,
    skim_amount=20.0,
    skim_mode="Sweetspot (1x na stap 1 + 1x na stap 3)",
    failing_branch_id=None,
    failing_step_num=None,
    max_branches=6
):
    branches = []
    queue = [{
        "id": 1,
        "label": "Tak 1",
        "parent": None,
        "parent_step": None,
        "start_pick_idx": 0,
        "start_stake": base_stake,
        "current_stake": base_stake,
        "doubles_achieved": 0,
        "skimmed_total": 0.0,
        "steps": [],
        "status": "Actief"
    }]
    next_id = 2
    next_pick_cursor = 0

    while queue and len(branches) < max_branches:
        b = queue.pop(0)
        stake = b["current_stake"]
        doubles = b["doubles_achieved"]
        branch_max_steps = max(1, target_doubles - b["start_pick_idx"])

        while doubles < branch_max_steps:
            step_num = doubles + 1
            pick_info = step_picks[next_pick_cursor % len(step_picks)]
            next_pick_cursor += 1
            step_odd = float(pick_info["Odd"])
            pick_num = int(pick_info["Pick #"])

            is_this_branch_failing = (
                failing_branch_id is not None
                and failing_step_num is not None
                and b["id"] == failing_branch_id
                and step_num == failing_step_num
            )

            if is_this_branch_failing:
                b["steps"].append({
                    "stap": step_num,
                    "pick_num": pick_num,
                    "inzet": round(stake, 2),
                    "odd": step_odd,
                    "uitbetaling": 0.0,
                    "afgeroomd": 0.0,
                    "nieuwe_tak_id": None,
                    "rest_inzet": 0.0,
                    "lost": True
                })
                stake = 0.0
                b["status"] = f"Afgestorven op stap {step_num} (Pick #{pick_num})"
                break

            payout = round(stake * step_odd, 2)
            skimmed_now = 0.0
            spawned_id = None

            if skim_mode == "1x na stap 1 (Inleg veilig)":
                should_skim = (step_num == 1)
            elif skim_mode == "Sweetspot (1x na stap 1 + 1x na stap 3)":
                should_skim = (step_num in [1, 3])
            else:
                should_skim = True

            can_spawn = (
                should_skim
                and payout >= skim_threshold
                and (payout - skim_amount) >= base_stake
                and (b["start_pick_idx"] + step_num) < target_doubles
                and (len(branches) + len(queue) + 1) <= max_branches
            )

            if can_spawn:
                skimmed_now = skim_amount
                stake = round(payout - skimmed_now, 2)
                b["skimmed_total"] = round(b["skimmed_total"] + skimmed_now, 2)
                spawned_id = next_id
                queue.append({
                    "id": spawned_id,
                    "label": f"Tak {spawned_id}",
                    "parent": b["id"],
                    "parent_step": step_num,
                    "start_pick_idx": b["start_pick_idx"] + step_num,
                    "start_stake": base_stake,
                    "current_stake": base_stake,
                    "doubles_achieved": 0,
                    "skimmed_total": 0.0,
                    "steps": [],
                    "status": "Actief"
                })
                next_id += 1
            else:
                stake = payout

            doubles += 1
            b["doubles_achieved"] = doubles
            b["steps"].append({
                "stap": step_num,
                "pick_num": pick_num,
                "inzet": round(payout / step_odd, 2),
                "odd": step_odd,
                "uitbetaling": payout,
                "afgeroomd": skimmed_now,
                "nieuwe_tak_id": spawned_id,
                "rest_inzet": stake,
                "lost": False
            })

        b["current_stake"] = stake
        if b["status"] == "Actief":
            b["status"] = f"In leven ({b['doubles_achieved']} stappen voltooid)"
        branches.append(b)

    return branches

def render_tree_graphviz_with_picks(branches):
    lines = [
        "digraph Stamboom {",
        "  rankdir=LR;",
        '  bgcolor="#0E1117";',
        '  node [shape=box, style="rounded,filled", fontname="Sans-Serif", fontsize=10, fontcolor="#FFFFFF", color="#2ECC71", fillcolor="#161B22", penwidth=1.5];',
        '  edge [fontname="Sans-Serif", fontsize=9, fontcolor="#A0AEC0", color="#4A5568", penwidth=1.4];'
    ]

    for b in branches:
        bid = b["id"]
        prev_node = None
        for idx, s in enumerate(b["steps"]):
            node_id = f"b{bid}_s{s['stap']}"
            is_lost = bool(s.get("lost", False))
            is_final = (idx == len(b["steps"]) - 1) and not is_lost

            if is_lost:
                fill = "#4A151B"
                border = "#EF4444"
                label_txt = (
                    f"Tak {bid} | Stap {s['stap']} (Pick #{s['pick_num']}) MISLUKT\\n"
                    f"Verlies: -€{s['inzet']:.2f} @ {s['odd']:.2f}\\n"
                    f"Deze tak sterft af"
                )
            else:
                fill = "#1B4332" if is_final else "#161B22"
                border = "#2ECC71" if is_final else "#3498DB"
                label_txt = (
                    f"Tak {bid} | Stap {s['stap']} (Pick #{s['pick_num']})\\n"
                    f"Inzet €{s['inzet']:.2f} x {s['odd']:.2f} = €{s['uitbetaling']:.2f}\\n"
                    f"Door: €{s['rest_inzet']:.2f}"
                )

            lines.append(f'  {node_id} [label="{label_txt}", fillcolor="{fill}", color="{border}"];')

            edge_color = "#EF4444" if is_lost else "#A0AEC0"
            edge_font_color = "#F87171" if is_lost else "#A0AEC0"

            if idx == 0:
                if b["parent"] is not None:
                    parent_step_node = f"b{b['parent']}_s{b['parent_step']}"
                    lines.append(
                        f'  {parent_step_node} -> {node_id} '
                        f'[label=" -€{s["inzet"]:.0f} afgeroomd -> Pick #{s["pick_num"]} @ {s["odd"]:.2f}", '
                        f'style="dashed", color="#2ECC71", fontcolor="#2ECC71"];'
                    )
                else:
                    lines.append(
                        f'  start_root [label="Start\\n€{b["start_stake"]:.2f}", '
                        f'shape=ellipse, fillcolor="#1F2937", color="#2ECC71"];'
                    )
                    lines.append(
                        f'  start_root -> {node_id} '
                        f'[label=" Pick #{s["pick_num"]} @ {s["odd"]:.2f}", color="{edge_color}", fontcolor="{edge_font_color}"];'
                    )
            else:
                lines.append(
                    f'  {prev_node} -> {node_id} '
                    f'[label=" Pick #{s["pick_num"]} @ {s["odd"]:.2f}", color="{edge_color}", fontcolor="{edge_font_color}"];'
                )

            prev_node = node_id

    lines.append("}")
    return "\n".join(lines)

if not api_key_input:
    st.warning("⚠️ Voer je API-key in via de zijbalk aan de linkerkant om de analyse te starten.")
else:
    BASE_URL = "https://api.football-data.org/v4/"

    @st.cache_data(ttl=3600, show_spinner=False)
    def get_api_data_cached(endpoint, api_key):
        url = f"{BASE_URL}{endpoint}"
        resp_headers = {"X-Auth-Token": api_key}
        try:
            response = requests.get(url, headers=resp_headers, timeout=10)
            time.sleep(0.3)
            if response.status_code == 200:
                return response.json()
            elif response.status_code == 429:
                return "RATE_LIMIT"
        except requests.exceptions.Timeout:
            return "TIMEOUT"
        except Exception:
            return None
        return None

    if st.sidebar.button("🚀 Start Analyse"):
        with st.spinner(f"🔄 Bezig met berekenen en ophalen van data voor {selected_league_name}... Even geduld aub."):
            master_shortlist = []
            evaluation_results = []
            league_top_players = {}

            # 1. Spelerstatistieken ophalen
            scorers_data = get_api_data_cached(f"competitions/{league_code}/scorers?limit=3", api_key_input)
            if scorers_data == "RATE_LIMIT":
                st.error("⚠️ Te veel verzoeken naar de API tegelijk. Wacht even een minuutje en probeer opnieuw.")
                st.stop()
            elif scorers_data == "TIMEOUT":
                st.error("⚠️ De verbinding met de server duurde te lang. Probeer het zo nog eens.")
                st.stop()
            
            if scorers_data and isinstance(scorers_data, dict) and "scorers" in scorers_data and scorers_data["scorers"]:
                top_p = []
                for scorer in scorers_data["scorers"]:
                    top_p.append({
                        "Speler": scorer["player"]["name"],
                        "Team": scorer["team"]["name"],
                        "Goals": scorer.get("goals", 0),
                        "Assists": scorer.get("assists", 0)
                    })
                league_top_players[selected_league_name] = top_p

            # 2. Wedstrijddata ophalen
            match_data = get_api_data_cached(f"competitions/{league_code}/matches", api_key_input)
            if match_data == "RATE_LIMIT":
                st.error("⚠️ Te veel verzoeken naar de API tegelijk. Wacht even een minuutje en probeer opnieuw.")
                st.stop()
            elif match_data == "TIMEOUT":
                st.error("⚠️ De verbinding met de server duurde te lang. Probeer het zo nog eens.")
                st.stop()
            
            if not match_data or not isinstance(match_data, dict) or "matches" not in match_data:
                st.error(f"⚠️ Kon geen wedstrijddata ophalen voor {selected_league_name}.")
            else:
                matches = match_data["matches"]
                finished_matches = [m for m in matches if m["status"] == "FINISHED"]
                scheduled = [m for m in matches if m["status"] in ["SCHEDULED", "TIMED"]]
                
                if finished_matches:
                    finished_sorted = sorted(finished_matches, key=lambda x: x["utcDate"])

                    season_stats = {}
                    team_match_history = {}

                    for idx, m in enumerate(finished_sorted):
                        home = m["homeTeam"]["name"]
                        away = m["awayTeam"]["name"]
                        date = m["utcDate"][:10]
                        ft = m["score"]["fullTime"]
                        hg, ag = ft["home"], ft["away"]
                        if hg is None or ag is None: 
                            continue

                        h_stat = season_stats.get(home)
                        a_stat = season_stats.get(away)
                        min_games = 1 if league_code in ["CL", "EL"] else 3

                        if h_stat and a_stat and h_stat["played"] >= min_games and a_stat["played"] >= min_games:
                            raw_lam_h = max(0.5, ((h_stat["gf"] / h_stat["played"]) + (h_stat["ga"] / h_stat["played"])) / 2)
                            raw_lam_a = max(0.5, ((a_stat["gf"] / a_stat["played"]) + (a_stat["ga"] / a_stat["played"])) / 2)

                            if league_code in ["CL", "EL"]:
                                baseline_lambda = 1.35
                                weight_h = min(1.0, h_stat["played"] / 4.0)
                                weight_a = min(1.0, a_stat["played"] / 4.0)
                                season_lam_h = (weight_h * raw_lam_h) + ((1 - weight_h) * baseline_lambda)
                                season_lam_a = (weight_a * raw_lam_a) + ((1 - weight_a) * baseline_lambda)
                            else:
                                season_lam_h = raw_lam_h
                                season_lam_a = raw_lam_a

                            h_history = team_match_history.get(home, [])[-5:]
                            a_history = team_match_history.get(away, [])[-5:]
                            
                            if len(h_history) > 0 and len(a_history) > 0:
                                h_form_gf = sum([x["scored"] for x in h_history]) / len(h_history)
                                h_form_ga = sum([x["conceded"] for x in h_history]) / len(h_history)
                                a_form_gf = sum([x["scored"] for x in a_history]) / len(a_history)
                                a_form_ga = sum([x["conceded"] for x in a_history]) / len(a_history)
                                
                                form_lam_h = max(0.5, (h_form_gf + a_form_ga) / 2)
                                form_lam_a = max(0.5, (a_form_gf + h_form_ga) / 2)
                            else:
                                form_lam_h, form_lam_a = season_lam_h, season_lam_h

                            lam_h = (0.6 * form_lam_h) + (0.4 * season_lam_h)
                            lam_a = (0.6 * form_lam_a) + (0.4 * season_lam_a)
                            
                            max_g = 6
                            matrix = np.outer([poisson.pmf(i, lam_h) for i in range(max_g)], [poisson.pmf(j, lam_a) for j in range(max_g)])
                            
                            p_home_win = sum(matrix[i, j] for i in range(max_g) for j in range(max_g) if i > j)
                            p_away_win = sum(matrix[i, j] for i in range(max_g) for j in range(max_g) if i < j)
                            p_draw = sum(matrix[i, j] for i in range(max_g) for j in range(max_g) if i == j)
                            
                            p_over_15 = sum(matrix[i, j] for i in range(max_g) for j in range(max_g) if (i + j) > 1.5)
                            p_over_25 = sum(matrix[i, j] for i in range(max_g) for j in range(max_g) if (i + j) > 2.5)
                            p_under_25 = 1 - p_over_25
                            p_under_35 = sum(matrix[i, j] for i in range(max_g) for j in range(max_g) if (i + j) < 3.5)
                            
                            p_btts = sum(matrix[i, j] for i in range(1, max_g) for j in range(1, max_g))
                            p_dc_1x = p_home_win + p_draw
                            p_dc_x2 = p_away_win + p_draw

                            actual_total_goals = hg + ag
                            actual_home_win = 1 if hg > ag else 0
                            actual_away_win = 1 if hg < ag else 0
                            actual_btts = 1 if (hg > 0 and ag > 0) else 0

                            evals_to_check = [
                                ("⚽ BTTS", p_btts, actual_btts == 1),
                                ("🔥 Over 2.5", p_over_25, actual_total_goals > 2.5),
                                ("⚡ Over 1.5", p_over_15, actual_total_goals > 1.5),
                                ("🏠 Thuiswinst", p_home_win, actual_home_win == 1),
                                ("✈️ Uitwinst", p_away_win, actual_away_win == 1),
                                ("🛡️ Under 2.5", p_under_25, actual_total_goals < 2.5),
                                ("🛡️ Under 3.5", p_under_35, actual_total_goals < 3.5),
                                ("🤝 Dubbele Kans (1X)", p_dc_1x, hg >= ag),
                                ("🤝 Dubbele Kans (X2)", p_dc_x2, hg <= ag)
                            ]

                            for cat, prob, did_win in evals_to_check:
                                if prob >= 0.60:
                                    evaluation_results.append({
                                        "Competitie": selected_league_name,
                                        "Datum": date,
                                        "Wedstrijd": f"{home} vs {away}",
                                        "Categorie": cat,
                                        "Model Kans": f"{int(prob*100)}%",
                                        "Echte Uitslag": f"{hg} - {ag}",
                                        "Status": "✅ GOED" if did_win else "❌ FOUT",
                                        "Win_Bool": did_win
                                    })

                        for team, scored, conceded in [(home, hg, ag), (away, ag, hg)]:
                            if team not in season_stats:
                                season_stats[team] = {"played": 0, "gf": 0, "ga": 0}
                            season_stats[team]["played"] += 1
                            season_stats[team]["gf"] += scored
                            season_stats[team]["ga"] += conceded

                        if home not in team_match_history: 
                            team_match_history[home] = []
                        if away not in team_match_history: 
                            team_match_history[away] = []
                        team_match_history[home].append({"scored": hg, "conceded": ag})
                        team_match_history[away].append({"scored": ag, "conceded": hg})

                # 3. Komende wedstrijden analyseren
                if scheduled:
                    next_matchday = scheduled[0]["matchday"]
                    next_round = [m for m in scheduled if m["matchday"] == next_matchday]

                    for m in next_round:
                        h = m["homeTeam"]["name"]
                        a = m["awayTeam"]["name"]
                        date = m["utcDate"][:10]
                        
                        h_stat = season_stats.get(h)
                        a_stat = season_stats.get(a)
                        min_games = 1 if league_code in ["CL", "EL"] else 3
                        
                        if not h_stat or not a_stat or h_stat["played"] < min_games or a_stat["played"] < min_games:
                            continue
                            
                        raw_lam_h = max(0.5, ((h_stat["gf"] / h_stat["played"]) + (h_stat["ga"] / h_stat["played"])) / 2)
                        raw_lam_a = max(0.5, ((a_stat["gf"] / a_stat["played"]) + (a_stat["ga"] / a_stat["played"])) / 2)

                        if league_code in ["CL", "EL"]:
                            baseline_lambda = 1.35
                            weight_h = min(1.0, h_stat["played"] / 4.0)
                            weight_a = min(1.0, a_stat["played"] / 4.0)
                            season_lam_h = (weight_h * raw_lam_h) + ((1 - weight_h) * baseline_lambda)
                            season_lam_a = (weight_a * raw_lam_a) + ((1 - weight_a) * baseline_lambda)
                        else:
                            season_lam_h = raw_lam_h
                            season_lam_a = raw_lam_a

                        h_history = team_match_history.get(h, [])[-5:]
                        a_history = team_match_history.get(a, [])[-5:]
                        
                        if len(h_history) > 0 and len(a_history) > 0:
                            h_form_gf = sum([x["scored"] for x in h_history]) / len(h_history)
                            h_form_ga = sum([x["conceded"] for x in h_history]) / len(h_history)
                            a_form_gf = sum([x["scored"] for x in a_history]) / len(a_history)
                            a_form_ga = sum([x["conceded"] for x in a_history]) / len(a_history)
                            
                            form_lam_h = max(0.5, (h_form_gf + a_form_ga) / 2)
                            form_lam_a = max(0.5, (a_form_gf + h_form_ga) / 2)
                        else:
                            form_lam_h, form_lam_a = season_lam_h, season_lam_h

                        lam_h = (0.6 * form_lam_h) + (0.4 * season_lam_h)
                        lam_a = (0.6 * form_lam_a) + (0.4 * season_lam_a)
                        total_lam = lam_h + lam_a
                        
                        max_g = 6
                        matrix = np.outer([poisson.pmf(i, lam_h) for i in range(max_g)], [poisson.pmf(j, lam_a) for j in range(max_g)])
                        
                        p_home_win = sum(matrix[i, j] for i in range(max_g) for j in range(max_g) if i > j)
                        p_away_win = sum(matrix[i, j] for i in range(max_g) for j in range(max_g) if i < j)
                        p_draw = sum(matrix[i, j] for i in range(max_g) for j in range(max_g) if i == j)
                        
                        p_over_15 = sum(matrix[i, j] for i in range(max_g) for j in range(max_g) if (i + j) > 1.5)
                        p_over_25 = sum(matrix[i, j] for i in range(max_g) for j in range(max_g) if (i + j) > 2.5)
                        p_under_25 = 1 - p_over_25
                        p_under_35 = sum(matrix[i, j] for i in range(max_g) for j in range(max_g) if (i + j) < 3.5)
                        
                        p_btts = sum(matrix[i, j] for i in range(1, max_g) for j in range(1, max_g))
                        p_dc_1x = p_home_win + p_draw
                        p_dc_x2 = p_away_win + p_draw

                        form_sample_h = len(h_history)
                        if league_code in ["CL", "EL"]:
                            data_label = f"🇪🇺 Europa (Spelers: {h_stat['played']}d)"
                        else:
                            data_label = f"Vorm ({form_sample_h}v/{h_stat['played']}s duels)"

                        if p_btts >= 0.60:
                            master_shortlist.append({
                                "Competitie": selected_league_name,
                                "Categorie": "⚽ BTTS (Beide Teams Scoren)",
                                "Datum": date,
                                "Wedstrijd": f"{h} vs {a}",
                                "Indicatie / Model": f"Kans op doelpunten beide kanten: {int(p_btts*100)}%",
                                "Fair Odd": round(1 / p_btts, 2),
                                "Data Basis": data_label,
                                "Prob_Val": p_btts
                            })
                        if p_over_25 >= 0.60:
                            master_shortlist.append({
                                "Competitie": selected_league_name,
                                "Categorie": "🔥 Doelpunten (Over 2.5)",
                                "Datum": date,
                                "Wedstrijd": f"{h} vs {a}",
                                "Indicatie / Model": f"Verwacht: {round(total_lam, 2)} goals (Kans: {int(p_over_25*100)}%)",
                                "Fair Odd": round(1 / p_over_25, 2),
                                "Data Basis": data_label,
                                "Prob_Val": p_over_25
                            })
                        if p_over_15 >= 0.60:
                            master_shortlist.append({
                                "Competitie": selected_league_name,
                                "Categorie": "⚡ Doelpunten (Over 1.5)",
                                "Datum": date,
                                "Wedstrijd": f"{h} vs {a}",
                                "Indicatie / Model": f"Verwacht: {round(total_lam, 2)} goals (Over 1.5 kans: {int(p_over_15*100)}%)",
                                "Fair Odd": round(1 / p_over_15, 2),
                                "Data Basis": data_label,
                                "Prob_Val": p_over_15
                            })
                        if p_home_win >= 0.60:
                            master_shortlist.append({
                                "Competitie": selected_league_name,
                                "Categorie": "🏠 Sterke Thuiswinst",
                                "Datum": date,
                                "Wedstrijd": f"{h} vs {a}",
                                "Indicatie / Model": f"Thuiswinst kans: {int(p_home_win*100)}%",
                                "Fair Odd": round(1 / p_home_win, 2),
                                "Data Basis": data_label,
                                "Prob_Val": p_home_win
                            })
                        if p_away_win >= 0.60:
                            master_shortlist.append({
                                "Competitie": selected_league_name,
                                "Categorie": "✈️ Sterke Uitwinst",
                                "Datum": date,
                                "Wedstrijd": f"{h} vs {a}",
                                "Indicatie / Model": f"Uitwinst kans: {int(p_away_win*100)}%",
                                "Fair Odd": round(1 / p_away_win, 2),
                                "Data Basis": data_label,
                                "Prob_Val": p_away_win
                            })
                        if p_under_25 >= 0.60:
                            master_shortlist.append({
                                "Competitie": selected_league_name,
                                "Categorie": "🛡️ Weinig Goals (Under 2.5)",
                                "Datum": date,
                                "Wedstrijd": f"{h} vs {a}",
                                "Indicatie / Model": f"Verwacht: {round(total_lam, 2)} goals (Under kans: {int(p_under_25*100)}%)",
                                "Fair Odd": round(1 / p_under_25, 2),
                                "Data Basis": data_label,
                                "Prob_Val": p_under_25
                            })
                        if p_under_35 >= 0.60:
                            master_shortlist.append({
                                "Competitie": selected_league_name,
                                "Categorie": "🛡️ Veilige Goals (Under 3.5)",
                                "Datum": date,
                                "Wedstrijd": f"{h} vs {a}",
                                "Indicatie / Model": f"Verwacht: {round(total_lam, 2)} goals (Under 3.5 kans: {int(p_under_35*100)}%)",
                                "Fair Odd": round(1 / p_under_35, 2),
                                "Data Basis": data_label,
                                "Prob_Val": p_under_35
                            })
                        if p_dc_1x >= 0.65:
                            master_shortlist.append({
                                "Competitie": selected_league_name,
                                "Categorie": "🤝 Dubbele Kans (1X)",
                                "Datum": date,
                                "Wedstrijd": f"{h} vs {a}",
                                "Indicatie / Model": f"Thuis of Gelijk kans: {int(p_dc_1x*100)}%",
                                "Fair Odd": round(1 / p_dc_1x, 2),
                                "Data Basis": data_label,
                                "Prob_Val": p_dc_1x
                            })
                        if p_dc_x2 >= 0.65:
                            master_shortlist.append({
                                "Competitie": selected_league_name,
                                "Categorie": "🤝 Dubbele Kans (X2)",
                                "Datum": date,
                                "Wedstrijd": f"{h} vs {a}",
                                "Indicatie / Model": f"Uit of Gelijk kans: {int(p_dc_x2*100)}%",
                                "Fair Odd": round(1 / p_dc_x2, 2),
                                "Data Basis": data_label,
                                "Prob_Val": p_dc_x2
                            })

            # Resultaten opslaan in session state
            st.session_state.master_shortlist = master_shortlist
            st.session_state.evaluation_results = evaluation_results
            st.session_state.league_top_players = league_top_players
            st.session_state.analyzed_league = selected_league_name
            st.success("Analyse succesvol voltooid!")

    # --- RENDER TABS ---
    tab1, tab2, tab3 = st.tabs([
        "🎯 Shortlist (Komende Speelronde)",
        "📈 Track Record & Evaluatie (Goed/Fout)",
        "🌳 Stamboom & Ladder (6x Verdubbelen)"
    ])

    with tab1:
        st.header(f"🏆 Shortlist: {selected_league_name} (>= 60% Kans)")
        if st.session_state.analyzed_league == selected_league_name and st.session_state.master_shortlist:
            df_shortlist = pd.DataFrame(st.session_state.master_shortlist)
            df_shortlist = df_shortlist.sort_values(by="Prob_Val", ascending=False)
            df_display = df_shortlist.drop(columns=["Prob_Val"])
            st.dataframe(df_display, use_container_width=True)
        elif st.session_state.analyzed_league == selected_league_name:
            st.info(f"Geen wedstrijden gevonden voor {selected_league_name} die aan de strenge criteria van >= 60% kans voldoen.")
        else:
            st.info("Klik links in de zijbalk op **🚀 Start Analyse** om de shortlist voor deze competitie te laden.")

        st.markdown("---")
        st.header(f"⚽ Top Spelers: {selected_league_name}")
        if st.session_state.analyzed_league == selected_league_name and st.session_state.league_top_players:
            for comp_name, players in st.session_state.league_top_players.items():
                with st.expander(f"📊 Bekijk topscorers van {comp_name}"):
                    df_p = pd.DataFrame(players)
                    st.dataframe(df_p, use_container_width=True)
        else:
            st.info("Geen topscorersdata beschikbaar.")

        st.markdown("---")
        st.header(f"🎯 Schoten & Schoten op Doel (API-Football): {selected_league_name}")
        st.caption("Resultaten worden 24 uur gecached om het gratis daglimiet van API-Football te sparen.")

        shots_cache_key = f"{apifootball_league_id}_{apifootball_season}_{apifootball_provider}"
        col_btn, col_pages = st.columns([2, 1])
        max_pages_to_fetch = col_pages.selectbox("Aantal API-pagina's (20 spelers/pagina)", [1, 2, 3], index=1)

        if col_btn.button("🎯 Laad Schoten & Schoten op Doel"):
            with st.spinner("Schoten en schoten op doel ophalen via API-Football..."):
                result = fetch_apifootball_player_shots(
                    league_id=apifootball_league_id,
                    season=apifootball_season,
                    api_football_key=apifootball_key_input,
                    provider=apifootball_provider,
                    max_pages=max_pages_to_fetch
                )
                st.session_state.player_shots_cache[shots_cache_key] = result

        cached_shots = st.session_state.player_shots_cache.get(shots_cache_key)
        if cached_shots:
            if "error" in cached_shots:
                st.warning(cached_shots["error"])
            else:
                st.dataframe(cached_shots["data"], use_container_width=True, hide_index=True)
        elif not (apifootball_key_input or "").strip():
            st.info("Vul links in de zijbalk bij **API-Football Key (Schoten)** je sleutel in (druk daarna op **Enter**) en klik op **🎯 Laad Schoten & Schoten op Doel**.")

    with tab2:
        st.header(f"📊 Historische Evaluatie: {selected_league_name}")
        st.markdown(f"Hier zie je per reeds gespeelde wedstrijd in {selected_league_name} of de voorspelling van het model daadwerkelijk uitkwam.")

        if st.session_state.analyzed_league == selected_league_name and st.session_state.evaluation_results:
            df_eval = pd.DataFrame(st.session_state.evaluation_results)

            total_preds = len(df_eval)
            correct_preds = df_eval["Win_Bool"].sum()
            hitrate = (correct_preds / total_preds) * 100 if total_preds > 0 else 0

            col1, col2, col3 = st.columns(3)
            col1.metric("Totaal Geteste Picks", total_preds)
            col2.metric("Aantal Goed", int(correct_preds))
            col3.metric("Nauwkeurigheid (Hitrate)", f"{round(hitrate, 1)}%")

            st.markdown("---")
            df_eval_display = df_eval.drop(columns=["Win_Bool"])
            df_eval_display = df_eval_display.sort_values(by="Datum", ascending=False)
            st.dataframe(df_eval_display, use_container_width=True)
        else:
            st.info("Nog niet genoeg historische data beschikbaar om te evalueren. Start eerst een analyse.")

    with tab3:
        st.header("🌳 Stamboom, Genummerde +- x2 Picks & Tak-Simulatie")

        c1, c2, c3, c4 = st.columns(4)
        base_stake = c1.number_input("Basisinzet (€)", min_value=5.0, max_value=500.0, value=20.0, step=5.0)
        skim_threshold = c2.number_input("Afroomgrens (€)", min_value=10.0, max_value=1000.0, value=40.0, step=5.0)
        skim_amount = c3.number_input("Afroombedrag nieuwe tak (€)", min_value=5.0, max_value=500.0, value=20.0, step=5.0)
        target_doubles = c4.slider("Aantal verdubbelingen", min_value=2, max_value=6, value=6)

        r1, r2, r3 = st.columns([2, 1, 1])
        skim_mode = r1.selectbox(
            "Afroom-strategie (Sweetspot)",
            [
                "Sweetspot (1x na stap 1 + 1x na stap 3)",
                "1x na stap 1 (Inleg veilig)",
                "Elke stap (indien >= grens)"
            ]
        )
        min_x2_odd = r2.number_input("Min. odd +- x2", min_value=1.20, max_value=3.00, value=1.90, step=0.05)
        max_x2_odd = r3.number_input("Max. odd +- x2", min_value=1.50, max_value=4.00, value=2.15, step=0.05)

        f1, f2 = st.columns(2)
        fail_branch_choice = f1.selectbox(
            "Simuleer: welke tak sterft af?",
            ["Geen (alle takken blijven in leven)", "Tak 1", "Tak 2", "Tak 3", "Tak 4"]
        )
        fail_step_choice = f2.slider(
            "Op welke stap van die tak gaat het mis?",
            min_value=1,
            max_value=target_doubles,
            value=min(4, target_doubles),
            disabled=(fail_branch_choice == "Geen (alle takken blijven in leven)")
        )

        failing_branch_id = int(fail_branch_choice.replace("Tak ", "")) if fail_branch_choice.startswith("Tak ") else None
        failing_step_num = fail_step_choice if failing_branch_id is not None else None

        shortlist_for_tree = st.session_state.master_shortlist if (
            st.session_state.analyzed_league == selected_league_name and st.session_state.master_shortlist
        ) else []

        st.markdown("---")
        st.subheader("📋 Genummerde Picks (Gespreid over de takken)")

        x2_candidates = get_x2_candidates(shortlist_for_tree, min_odd=min_x2_odd, max_odd=max_x2_odd)
        pool_size = max(target_doubles + 4, min(12, len(x2_candidates))) if x2_candidates else target_doubles

        initial_pick_rows = []
        for i in range(pool_size):
            if i < len(x2_candidates):
                cand = x2_candidates[i]
                initial_pick_rows.append({
                    "Pick #": i + 1,
                    "Vorm": cand["Type"],
                    "Wedstrijd(en)": cand["Wedstrijd"],
                    "Pick(s)": cand["Pick"],
                    "Kans": f"{cand['Kans']}%",
                    "Odd": float(cand["Odd"])
                })
            else:
                initial_pick_rows.append({
                    "Pick #": i + 1,
                    "Vorm": "Standaard x2",
                    "Wedstrijd(en)": f"Reserve #{i + 1} (geen shortlist-kandidaat)",
                    "Pick(s)": "Verdubbelaar",
                    "Kans": "50%",
                    "Odd": 2.00
                })

        df_picks_input = pd.DataFrame(initial_pick_rows)
        edited_picks_df = st.data_editor(
            df_picks_input,
            use_container_width=True,
            hide_index=True,
            disabled=["Pick #", "Vorm", "Wedstrijd(en)", "Pick(s)", "Kans"],
            column_config={
                "Odd": st.column_config.NumberColumn(
                    "Odd (bijgewerkt)",
                    min_value=1.10,
                    max_value=10.00,
                    step=0.05,
                    format="%.2f"
                )
            }
        )

        step_picks_list = edited_picks_df.to_dict("records")

        branches = build_branching_tree_with_picks(
            step_picks=step_picks_list,
            target_doubles=target_doubles,
            base_stake=base_stake,
            skim_threshold=skim_threshold,
            skim_amount=skim_amount,
            skim_mode=skim_mode,
            failing_branch_id=failing_branch_id,
            failing_step_num=failing_step_num,
            max_branches=6
        )

        total_skimmed = sum(b["skimmed_total"] for b in branches)
        active_branches_value = sum(b["current_stake"] for b in branches)
        surviving_branches = sum(1 for b in branches if b["current_stake"] > 0)

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Takken in Boom", len(branches))
        m2.metric("Overlevende Takken", f"{surviving_branches}/{len(branches)}")
        m3.metric("Openstaande Waarde Takken", f"€{active_branches_value:.2f}")
        m4.metric("Totaal Afgeroomd", f"€{total_skimmed:.2f}")

        st.markdown("---")
        st.subheader("🌿 Visuele Stamboom")
        dot_source = render_tree_graphviz_with_picks(branches)
        st.graphviz_chart(dot_source, use_container_width=True)
