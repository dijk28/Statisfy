import streamlit as st
import requests
import pandas as pd
import numpy as np
from scipy.stats import poisson
import time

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

LEAGUES = {
    "Premier League": "PL",
    "Championship": "ELC",
    "Eredivisie": "DED",
    "Bundesliga 1": "BL1",
    "Bundesliga 2": "BL2",
    "La Liga": "PD",
    "Serie A": "SA",
    "Swiss Super League": "SSL",
    "Champions League": "CL",
    "Europa League": "EL"
}

st.sidebar.markdown("---")
st.sidebar.subheader("🎯 Selecteer Competitie")
selected_league_name = st.sidebar.selectbox("Kies competitie", list(LEAGUES.keys()))
league_code = LEAGUES[selected_league_name]

# --- SESSION STATE INITIALISATIE ---
if "master_shortlist" not in st.session_state:
    st.session_state.master_shortlist = []
if "evaluation_results" not in st.session_state:
    st.session_state.evaluation_results = []
if "league_top_players" not in st.session_state:
    st.session_state.league_top_players = {}
if "analyzed_league" not in st.session_state:
    st.session_state.analyzed_league = None

# --- HULPFUNCTIE VOOR VERTAKKENDE STAMBOOM (TOT 6X VERDUBBELD) ---
def build_branching_tree(base_stake=20.0, odd=2.0, max_doubles=6, skim_threshold=40.0, skim_amount=20.0, win_rate_sim=1.0):
    """
    Bouwt een vertakkende stamboom waarbij:
    - Elke tak start met `base_stake` (standaard €20).
    - Bij winst op `odd` groeit de tak.
    - Zodra de tak >= `skim_threshold` bereikt (bijv. €40), wordt `skim_amount` (€20) afgeroomd
      en vormt dat een nieuwe zijtak (nieuwe €20-start).
    - De hoofdtak (en zijtakken) kan tot `max_doubles` (standaard 6) verdubbelingen doorgroeien.
    """
    branches = []
    queue = [{
        "branch_id": "Tak #1 (Hoofdtak)",
        "parent": "Startkapitaal",
        "start_stake": base_stake,
        "current_stake": base_stake,
        "doubles_achieved": 0,
        "skimmed_total": 0.0,
        "steps": [],
        "status": "Actief"
    }]
    branch_counter = 2

    while queue and len(branches) < 12:
        b = queue.pop(0)
        stake = b["current_stake"]
        doubles = b["doubles_achieved"]

        while doubles < max_doubles:
            step_num = doubles + 1
            payout = round(stake * odd, 2)
            won = (step_num == 1) or (win_rate_sim >= 1.0)

            if not won:
                b["steps"].append({
                    "stap": step_num,
                    "inzet": round(stake, 2),
                    "odd": odd,
                    "uitbetaling": 0.0,
                    "afgeroomd": 0.0,
                    "nieuwe_tak": "-",
                    "rest_inzet": 0.0,
                    "uitslag": "Verloren (simulatie)"
                })
                b["current_stake"] = 0.0
                b["status"] = "Gestopt op stap"
                break

            skimmed_now = 0.0
            spawned_name = "-"
            # Room €20 af zodra uitbetaling >= skim_threshold (€40) en er genoeg overblijft
            if payout >= skim_threshold and (payout - skim_amount) >= base_stake and len(branches) + len(queue) + 1 < 12:
                skimmed_now = skim_amount
                stake = round(payout - skimmed_now, 2)
                b["skimmed_total"] = round(b["skimmed_total"] + skimmed_now, 2)
                spawned_name = f"Tak #{branch_counter}"
                queue.append({
                    "branch_id": spawned_name,
                    "parent": b["branch_id"],
                    "start_stake": base_stake,
                    "current_stake": base_stake,
                    "doubles_achieved": 0,
                    "skimmed_total": 0.0,
                    "steps": [],
                    "status": "Nieuwe tak uit afroom"
                })
                branch_counter += 1
            else:
                stake = payout

            doubles += 1
            b["doubles_achieved"] = doubles
            b["current_stake"] = stake
            b["steps"].append({
                "stap": step_num,
                "inzet": round(payout / odd, 2),
                "odd": odd,
                "uitbetaling": payout,
                "afgeroomd": skimmed_now,
                "nieuwe_tak": spawned_name,
                "rest_inzet": stake,
                "uitslag": "✅ Winst"
            })

        if b["status"] == "Actief":
            b["status"] = f"🎯 Doel bereikt ({b['doubles_achieved']}x)"
        branches.append(b)

    return branches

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

                            # --- BAYESIAN SHRINKAGE VOOR CL & EL ---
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

    # --- RENDER TABS (ALTIJD BESCHIKBAAR, OOK VOOR DE STAMBOOM) ---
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
        st.header("🌳 Vertakkende Stamboom: Van €20 naar 6x Verdubbeld")
        st.markdown(
            "Start met **€20 basisinzet**, speel door op een **verdubbelaar**, en room **€20** af zodra je op **€40+** komt om een **nieuwe €20-tak** te starten. "
            "Zo groeit de hoofdtak richting **6 verdubbelingen** terwijl zijtakken automatisch meevertakken."
        )

        # Instellingen voor de stamboom
        c1, c2, c3, c4 = st.columns(4)
        base_stake = c1.number_input("Basisinzet per tak (€)", min_value=5.0, max_value=500.0, value=20.0, step=5.0)
        skim_threshold = c2.number_input("Afroomgrens (€)", min_value=10.0, max_value=1000.0, value=40.0, step=5.0)
        skim_amount = c3.number_input("Af te romen voor nieuwe tak (€)", min_value=5.0, max_value=500.0, value=20.0, step=5.0)
        target_doubles = c4.slider("Max verdubbelingen per tak", min_value=2, max_value=8, value=6)

        # Beste picks uit huidige shortlist halen (indien beschikbaar)
        shortlist_for_tree = st.session_state.master_shortlist if (
            st.session_state.analyzed_league == selected_league_name and st.session_state.master_shortlist
        ) else []

        st.markdown("---")
        st.subheader("🎯 Beste Model-Picks voor je Verdubbelaars")

        selected_odd = 2.00
        chosen_pick_label = "Standaard Verdubbelaar (Odd 2.00)"

        if shortlist_for_tree:
            df_tree_picks = pd.DataFrame(shortlist_for_tree).sort_values(by="Prob_Val", ascending=False).copy()
            # Filter bij voorkeur picks met faire odd tussen 1.45 en 2.50, anders beste kansen
            doublers = df_tree_picks[(df_tree_picks["Fair Odd"] >= 1.45) & (df_tree_picks["Fair Odd"] <= 2.50)]
            display_picks = doublers if not doublers.empty else df_tree_picks

            pick_options = [
                f"{row['Wedstrijd']} — {row['Categorie']} (Kans: {int(row['Prob_Val']*100)}%, Fair Odd: {row['Fair Odd']})"
                for _, row in display_picks.head(8).iterrows()
            ]
            pick_odds = [float(row["Fair Odd"]) for _, row in display_picks.head(8).iterrows()]

            col_p1, col_p2 = st.columns([3, 1])
            chosen_pick_label = col_p1.selectbox("Kies beste pick uit shortlist", pick_options)
            default_idx = pick_options.index(chosen_pick_label)
            suggested_odd = max(1.10, min(5.00, pick_odds[default_idx]))
            selected_odd = col_p2.number_input("Gebruikte Odd", min_value=1.10, max_value=10.0, value=round(suggested_odd, 2), step=0.05)

            st.dataframe(
                display_picks[["Wedstrijd", "Categorie", "Indicatie / Model", "Fair Odd", "Data Basis"]].head(6),
                use_container_width=True
            )
        else:
            st.info("Nog geen geanalyseerde shortlist voor deze competitie. Je kunt hieronder direct met de odd testen of eerst links op **🚀 Start Analyse** klikken.")
            selected_odd = st.number_input("Test-odd voor verdubbelaar", min_value=1.10, max_value=10.0, value=2.00, step=0.05)

        st.markdown("---")
        st.subheader("🌿 Visuele Stamboom & Vertakkingen")
        st.caption(f"Actieve route: **{chosen_pick_label}** | Odd: **{selected_odd:.2f}**")

        branches = build_branching_tree(
            base_stake=base_stake,
            odd=selected_odd,
            max_doubles=target_doubles,
            skim_threshold=skim_threshold,
            skim_amount=skim_amount,
            win_rate_sim=1.0
        )

        # Samenvattende metrics over alle takken
        total_branches = len(branches)
        total_skimmed = sum(b["skimmed_total"] for b in branches)
        main_final_stake = branches[0]["current_stake"] if branches else 0.0
        total_open_value = sum(b["current_stake"] for b in branches) + total_skimmed

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Aantal Takken (incl. zijtakken)", total_branches)
        m2.metric("Hoofdtak Eindbedrag", f"€{main_final_stake:.2f}")
        m3.metric("Totaal Afgeroomd (€20-potten)", f"€{total_skimmed:.2f}")
        m4.metric("Totale Waarde Boom + Afroom", f"€{total_open_value:.2f}")

        # Visuele boom per tak weergeven
        for b in branches:
            with st.expander(
                f"🌿 {b['branch_id']}  |  Bron: {b['parent']}  |  Verdubbelingen: {b['doubles_achieved']}/{target_doubles}  |  Eindstand tak: €{b['current_stake']:.2f}  |  Afgeroomd: €{b['skimmed_total']:.2f}",
                expanded=(b["branch_id"].startswith("Tak #1"))
            ):
                if b["steps"]:
                    tree_lines = []
                    for s in b["steps"]:
                        branch_note = f"  ↳ **NIEUWE TAK GESTART:** `{s['nieuwe_tak']}` (€{s['afgeroomd']:.2f} afgeroomd)" if s["nieuwe_tak"] != "-" else ""
                        tree_lines.append(
                            f"**Stap {s['stap']}** ({s['uitslag']}): Inzet **€{s['inzet']:.2f}** × odd **{s['odd']:.2f}** = **€{s['uitbetaling']:.2f}** → door met **€{s['rest_inzet']:.2f}**{branch_note}"
                        )
                    st.markdown("\n\n".join(tree_lines))
                    st.dataframe(pd.DataFrame(b["steps"]), use_container_width=True)
                else:
                    st.write(f"Startklaar met **€{b['start_stake']:.2f}** zodra deze tak wordt geactiveerd.")
