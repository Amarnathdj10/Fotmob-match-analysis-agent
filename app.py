import re
import streamlit as st
from src.engine import (
    get_daily_matches,
    get_match_details,
    get_or_generate_overview,
    build_match_agent,
)

st.set_page_config(page_title="FotMob AI Analyst", page_icon="⚽", layout="wide")

# --- CUSTOM CSS (FOTMOB-INSPIRED DARK UI) ---
st.markdown("""
<style>
    /* Global spacing & clean typography */
    .block-container { padding-top: 2rem; max-width: 1100px; }

    /* Hero / Landing Page */
    .hero-box {
        background: linear-gradient(135deg, #131722 0%, #1a2234 100%);
        border: 1px solid #2a3245;
        border-radius: 16px;
        padding: 3rem 2rem;
        text-align: center;
        margin-bottom: 2rem;
    }
    .hero-badge {
        display: inline-block;
        background: rgba(0, 208, 132, 0.15);
        color: #00d084;
        font-weight: 600;
        font-size: 0.8rem;
        padding: 4px 12px;
        border-radius: 999px;
        letter-spacing: 0.5px;
        margin-bottom: 1rem;
    }
    .hero-title { font-size: 2.4rem; font-weight: 800; margin: 0 0 0.6rem 0; color: #ffffff; }
    .hero-sub { font-size: 1.05rem; color: #9ca3af; max-width: 620px; margin: 0 auto; }

    .feature-card {
        background: #141821;
        border: 1px solid #252b3b;
        border-radius: 12px;
        padding: 1.4rem;
        height: 100%;
    }
    .feature-card h4 { margin: 0 0 0.4rem 0; color: #f3f4f6; font-size: 1.05rem; }
    .feature-card p { margin: 0; color: #9ca3af; font-size: 0.9rem; line-height: 1.5; }

    /* Scoreboard Card */
    .scoreboard {
        background: linear-gradient(180deg, #161b26 0%, #11151e 100%);
        border: 1px solid #262d3d;
        border-radius: 16px;
        padding: 1.8rem 2rem;
        margin-bottom: 1.5rem;
        text-align: center;
    }
    .league-pill {
        display: inline-block;
        background: #1f2636;
        color: #00d084;
        font-size: 0.78rem;
        font-weight: 600;
        padding: 4px 14px;
        border-radius: 999px;
        text-transform: uppercase;
        letter-spacing: 0.8px;
        margin-bottom: 1.2rem;
    }
    .score-grid {
        display: flex;
        align-items: center;
        justify-content: center;
        gap: 2rem;
        margin-bottom: 1.2rem;
    }
    .team-name { font-size: 1.6rem; font-weight: 700; color: #f9fafb; flex: 1; }
    .team-home { text-align: right; }
    .team-away { text-align: left; }
    .score-pill {
        background: #1e2536;
        border: 1px solid #2f3952;
        border-radius: 12px;
        padding: 0.5rem 1.4rem;
        font-size: 2.1rem;
        font-weight: 800;
        color: #ffffff;
        letter-spacing: 2px;
    }
    .meta-row {
        display: flex;
        justify-content: center;
        flex-wrap: wrap;
        gap: 1.2rem;
        color: #9ca3af;
        font-size: 0.85rem;
        border-top: 1px solid #222836;
        padding-top: 1rem;
    }

    /* AI Overview Cards */
    .standout-card {
        background: linear-gradient(135deg, rgba(0, 208, 132, 0.1) 0%, rgba(17, 24, 39, 0.9) 100%);
        border: 1px solid rgba(0, 208, 132, 0.35);
        border-radius: 12px;
        padding: 1.3rem;
    }
    .standout-title { color: #00d084; font-weight: 700; font-size: 0.95rem; margin-bottom: 0.5rem; }

    /* Stat Comparison Bars */
    .stat-row { margin-bottom: 1rem; }
    .stat-labels { display: flex; justify-content: space-between; font-size: 0.9rem; margin-bottom: 4px; }
    .stat-val { font-weight: 700; color: #f3f4f6; }
    .stat-title { color: #9ca3af; }
    .bar-track { display: flex; height: 7px; border-radius: 999px; overflow: hidden; background: #1f2430; gap: 3px; }
    .bar-home { background: #00d084; border-radius: 999px 0 0 999px; }
    .bar-away { background: #3b82f6; border-radius: 0 999px 999px 0; }

    /* Timeline Event Row */
    .event-row {
        background: #141821;
        border: 1px solid #232938;
        border-radius: 10px;
        padding: 0.7rem 1rem;
        margin-bottom: 0.55rem;
        display: flex;
        align-items: center;
        gap: 0.9rem;
    }
    .min-badge {
        background: #1f2636;
        color: #00d084;
        font-weight: 700;
        font-size: 0.85rem;
        padding: 3px 9px;
        border-radius: 6px;
        min-width: 44px;
        text-align: center;
    }
</style>
""", unsafe_allow_html=True)


@st.cache_resource(show_spinner=False)
def load_agent(match_id: str, _match_data: dict):
    return build_match_agent(_match_data)


def run_agent_question(agent, question: str) -> str:
    result = agent.invoke({"messages": [("user", question)]})
    return result["messages"][-1].text


def parse_number(val) -> float:
    """Extract leading numeric value from stat strings like '406 (85%)' or '2.82'."""
    m = re.search(r"[\d.]+", str(val))
    return float(m.group(0)) if m else 0.0

# --- SIDEBAR: MATCH FINDER ---
st.sidebar.title("⚽ Match Finder")
mode = st.sidebar.radio("Find a match by:", ["Date Feed", "Match ID / URL"])

selected_match_id = None

if mode == "Date Feed":
    picked_date = st.sidebar.date_input("Match Date", value=None, format="YYYY/MM/DD")
    search_q = st.sidebar.text_input(
        "Filter by team or league",
        placeholder="e.g., Premier League, City",
        disabled=(picked_date is None),
    )

    options = {}
    if picked_date is not None:
        date_str = picked_date.strftime("%Y%m%d")
        try:
            with st.spinner(f"Loading matches for {date_str}..."):
                matches = get_daily_matches(date_str)
        except Exception as e:
            st.sidebar.error(f"Could not load feed: {e}")
            st.stop()

        if search_q:
            q = search_q.lower().strip()
            matches = [
                m for m in matches
                if q in m["homeTeam"]["name"].lower()
                or q in m["awayTeam"]["name"].lower()
                or q in m.get("leagueName", "").lower()
            ]

        if not matches:
            st.sidebar.warning("No matches found for that filter.")
        else:
            options = {
                f"{m['homeTeam']['name']} {m['homeTeam']['score']} - {m['awayTeam']['score']} {m['awayTeam']['name']} ({m.get('leagueName', '')})": str(m["matchId"])
                for m in matches
            }

    choice = st.sidebar.selectbox(
        "Select a match",
        list(options.keys()),
        index=None,
        placeholder="Pick a date first..." if picked_date is None else "Choose a match...",
        disabled=(not options),
    )
    if choice:
        selected_match_id = options[choice]

else:
    raw_input = st.sidebar.text_input("Paste FotMob Match ID or URL", placeholder="e.g., 5795461")
    if raw_input:
        match_digits = re.search(r"\d{6,}", raw_input)
        if match_digits:
            selected_match_id = match_digits.group(0)
        else:
            st.sidebar.warning("Enter a valid 7-digit FotMob match ID.")

# --- LANDING SCREEN (WHEN NO MATCH IS SELECTED) ---
if not selected_match_id:
    st.markdown("""
    <div class="hero-box">
        <div class="hero-badge">AI-POWERED FOOTBALL ANALYTICS</div>
        <div class="hero-title">⚽ FotMob AI Match Analyst</div>
        <div class="hero-sub">
            Select any match date or paste a FotMob Match ID in the sidebar to unlock instant tactical summaries,
            xG breakdowns, and interactive stat-backed Q&A.
        </div>
    </div>
    """, unsafe_allow_html=True)

    c1, c2, c3 = st.columns(3)
    with c1:
        st.markdown("""
        <div class="feature-card">
            <h4>✨ Instant AI Overview</h4>
            <p>Get a crisp headline, key tactical takeaways, and standout performer ratings the moment you open a match.</p>
        </div>
        """, unsafe_allow_html=True)
    with c2:
        st.markdown("""
        <div class="feature-card">
            <h4>💬 Fact-Checked Match Chat</h4>
            <p>Ask anything—from key pass leaders to why a team lost on xG—backed directly by verified match data.</p>
        </div>
        """, unsafe_allow_html=True)
    with c3:
        st.markdown("""
        <div class="feature-card">
            <h4>📊 Visual Stats & Timeline</h4>
            <p>Explore head-to-head team comparisons and a clean chronological breakdown of every goal and card.</p>
        </div>
        """, unsafe_allow_html=True)

    st.stop()


# --- LOAD MATCH DETAILS ---
try:
    with st.spinner(f"Loading match {selected_match_id}..."):
        match_data = get_match_details(selected_match_id)
except Exception as e:
    st.error(f"Failed to load match details: {e}")
    st.stop()

if st.session_state.get("active_match_id") != selected_match_id:
    st.session_state["active_match_id"] = selected_match_id
    st.session_state["messages"] = []
    st.session_state["pending_question"] = None


# --- SCOREBOARD HEADER ---
home = match_data["homeTeam"]
away = match_data["awayTeam"]
potm = match_data.get("playerOfTheMatch") or {}

st.markdown(f"""
<div class="scoreboard">
    <div class="league-pill">{match_data.get('leagueName', 'Match Center')}</div>
    <div class="score-grid">
        <div class="team-name team-home">{home['name']}</div>
        <div class="score-pill">{home['score']} - {away['score']}</div>
        <div class="team-name team-away">{away['name']}</div>
    </div>
    <div class="meta-row">
        <span>🏟️ {match_data.get('venue', 'N/A')}</span>
        <span>👨‍⚖️ {match_data.get('referee', 'N/A')}</span>
        <span>⭐ POTM: <b>{potm.get('name', 'N/A')}</b> ({potm.get('teamName', '')})</span>
    </div>
</div>
""", unsafe_allow_html=True)


# --- FOTMOB-STYLE TABS ---
tab_ai, tab_stats, tab_timeline = st.tabs(["✨ AI Overview & Chat", "📊 Team Stats", "⏱️ Timeline"])


# --- TAB 1: AI OVERVIEW & CHAT ---
with tab_ai:
    with st.spinner("Generating AI Overview..."):
        overview = get_or_generate_overview(selected_match_id, match_data)

    st.subheader(overview["headline"])

    c_left, c_right = st.columns([3, 2], gap="large")
    with c_left:
        st.markdown("**Key Takeaways**")
        for point in overview["key_takeaways"]:
            st.markdown(f"- {point}")
    with c_right:
        st.markdown(f"""
        <div class="standout-card">
            <div class="standout-title">⭐ Standout Performer</div>
            <div style="color: #e5e7eb; font-size: 0.95rem; line-height: 1.55;">
                {overview['standout_performer']}
            </div>
        </div>
        """, unsafe_allow_html=True)

    st.divider()
    st.markdown("**Ask the AI Match Analyst**")

    q_cols = st.columns(len(overview["suggested_questions"]))
    for idx, q in enumerate(overview["suggested_questions"]):
        if q_cols[idx].button(q, key=f"sug_{selected_match_id}_{idx}", use_container_width=True):
            st.session_state["pending_question"] = q

    for msg in st.session_state["messages"]:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

    user_input = st.chat_input("Ask anything about this match (e.g., Who had the most key passes?)")
    question = user_input or st.session_state.pop("pending_question", None)

    if question:
        st.session_state["messages"].append({"role": "user", "content": question})
        with st.chat_message("user"):
            st.markdown(question)

        agent = load_agent(selected_match_id, match_data)
        with st.chat_message("assistant"):
            with st.spinner("Analyzing match stats..."):
                answer = run_agent_question(agent, question)
            st.markdown(answer)

        st.session_state["messages"].append({"role": "assistant", "content": answer})


# --- TAB 2: TEAM STATS (WITH VISUAL COMPARISON BARS) ---
with tab_stats:
    top_stats = [s for s in match_data.get("teamStats", []) if s.get("group") == "Top stats"]
    if not top_stats:
        st.info("No team stats available for this match.")
    else:
        for s in top_stats:
            h_num = parse_number(s["home"])
            a_num = parse_number(s["away"])
            total = h_num + a_num
            h_pct = (h_num / total * 100) if total > 0 else 50
            a_pct = 100 - h_pct

            st.markdown(f"""
            <div class="stat-row">
                <div class="stat-labels">
                    <span class="stat-val">{s['home']}</span>
                    <span class="stat-title">{s['title']}</span>
                    <span class="stat-val">{s['away']}</span>
                </div>
                <div class="bar-track">
                    <div class="bar-home" style="width: {h_pct:.1f}%;"></div>
                    <div class="bar-away" style="width: {a_pct:.1f}%;"></div>
                </div>
            </div>
            """, unsafe_allow_html=True)


# --- TAB 3: TIMELINE ---
with tab_timeline:
    events = match_data.get("events", [])
    if not events:
        st.info("No timeline events available.")
    else:
        for e in events:
            team = home["name"] if e.get("isHome") else away["name"]
            minute = f"{e.get('minuteLabel')}'"
            etype = e.get("type")
            player = e.get("playerName", "Unknown")

            if etype == "Goal":
                assist = f" <span style='color:#9ca3af;'>(assist: {e['assist']})</span>" if e.get("assist") else ""
                body = f"⚽ <b>{player}</b> — {team}{assist}"
            elif etype == "Card":
                icon = "🟨" if e.get("card") == "Yellow" else "🟥"
                body = f"{icon} <b>{player}</b> — {team}"
            else:
                body = f"🔄 {etype}: <b>{player}</b> — {team}"

            st.markdown(f"""
            <div class="event-row">
                <div class="min-badge">{minute}</div>
                <div style="color: #e5e7eb; font-size: 0.95rem;">{body}</div>
            </div>
            """, unsafe_allow_html=True)