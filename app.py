import re
from datetime import date
import streamlit as st
from src.engine import (
    get_daily_matches,
    get_match_details,
    get_or_generate_overview,
    build_match_agent,
)

st.set_page_config(page_title="FotMob AI Analyst", page_icon="⚽", layout="wide")


@st.cache_resource(show_spinner=False)
def load_agent(match_id: str, _match_data: dict):
    """Cache the compiled LangGraph agent per match so it doesn't rebuild on every click."""
    return build_match_agent(_match_data)


def run_agent_question(agent, question: str):
    """Send a question to the LangGraph agent and return the final answer."""
    result = agent.invoke({"messages": [("user", question)]})
    return result["messages"][-1].text

# --- SIDEBAR: MATCH FINDER ---
st.sidebar.title("⚽ Match Finder")
mode = st.sidebar.radio("Find a match by:", ["Date Feed", "Match ID / URL"])

selected_match_id = None

if mode == "Date Feed":
    picked_date = st.sidebar.date_input("Match Date", value=date(2026, 9, 20))
    date_str = picked_date.strftime("%Y%m%d")

    try:
        with st.spinner(f"Loading matches for {date_str}..."):
            matches = get_daily_matches(date_str)
    except Exception as e:
        st.sidebar.error(f"Could not load feed: {e}")
        st.stop()

    # Optional search filter (team or league)
    search_q = st.sidebar.text_input("Filter by team or league", placeholder="e.g., Premier League, City")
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
        st.stop()

    # Build readable dropdown labels
    options = {
        f"{m['homeTeam']['name']} {m['homeTeam']['score']} - {m['awayTeam']['score']} {m['awayTeam']['name']} ({m.get('leagueName', '')})": str(m["matchId"])
        for m in matches
    }
    choice = st.sidebar.selectbox("Select a match", list(options.keys()))
    selected_match_id = options[choice]

else:
    raw_input = st.sidebar.text_input("Paste FotMob Match ID or URL", value="5795461")
    match_digits = re.search(r"\d{6,}", raw_input)
    if match_digits:
        selected_match_id = match_digits.group(0)
    else:
        st.sidebar.info("Enter a valid 7-digit FotMob match ID (e.g., 5795461).")
        st.stop()


# --- LOAD MATCH DETAILS ---
try:
    with st.spinner(f"Loading match {selected_match_id}..."):
        match_data = get_match_details(selected_match_id)
except Exception as e:
    st.error(f"Failed to load match details: {e}")
    st.stop()

# Reset chat history when switching to a different match
if st.session_state.get("active_match_id") != selected_match_id:
    st.session_state["active_match_id"] = selected_match_id
    st.session_state["messages"] = []
    st.session_state["pending_question"] = None


# --- MATCH HEADER ---
home = match_data["homeTeam"]
away = match_data["awayTeam"]
potm = match_data.get("playerOfTheMatch") or {}

st.markdown(f"### {match_data.get('leagueName', 'Match Center')}")
col1, col2, col3 = st.columns([2, 1, 2])
with col1:
    st.markdown(f"<h2 style='text-align: right;'>{home['name']}</h2>", unsafe_allow_html=True)
with col2:
    st.markdown(f"<h1 style='text-align: center;'>{home['score']} - {away['score']}</h1>", unsafe_allow_html=True)
with col3:
    st.markdown(f"<h2 style='text-align: left;'>{away['name']}</h2>", unsafe_allow_html=True)

st.caption(
    f"🏟️ {match_data.get('venue', 'N/A')}  |  "
    f"👨‍⚖️ {match_data.get('referee', 'N/A')}  |  "
    f"⭐ POTM: {potm.get('name', 'N/A')} ({potm.get('teamName', '')})"
)
st.divider()


# --- FOTMOB-STYLE TABS ---
tab_ai, tab_stats, tab_timeline = st.tabs(["✨ AI Overview & Chat", "📊 Team Stats", "⏱️ Timeline"])


# --- TAB 1: AI OVERVIEW & CHAT ---
with tab_ai:
    with st.spinner("Loading AI Overview..."):
        overview = get_or_generate_overview(selected_match_id, match_data)

    st.subheader(overview["headline"])

    c_left, c_right = st.columns([3, 2])
    with c_left:
        st.markdown("**Key Takeaways**")
        for point in overview["key_takeaways"]:
            st.markdown(f"- {point}")
    with c_right:
        st.info(f"**⭐ Standout Performer**\n\n{overview['standout_performer']}")

    st.divider()
    st.markdown("**Ask the AI Match Analyst**")

    # Clickable suggested questions
    q_cols = st.columns(len(overview["suggested_questions"]))
    for idx, q in enumerate(overview["suggested_questions"]):
        if q_cols[idx].button(q, key=f"sug_{selected_match_id}_{idx}", use_container_width=True):
            st.session_state["pending_question"] = q

    # Render chat history
    for msg in st.session_state["messages"]:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

    # Handle new question (either from chat input or a clicked suggestion)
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

        st.session_state["messages"].append({
            "role": "assistant",
            "content": answer,
        })  

# --- TAB 2: TEAM STATS ---
with tab_stats:
    top_stats = [s for s in match_data.get("teamStats", []) if s.get("group") == "Top stats"]
    if not top_stats:
        st.info("No team stats available for this match.")
    else:
        for s in top_stats:
            c1, c2, c3 = st.columns([1, 2, 1])
            c1.markdown(f"<p style='text-align: right; font-weight: bold;'>{s['home']}</p>", unsafe_allow_html=True)
            c2.markdown(f"<p style='text-align: center; color: gray;'>{s['title']}</p>", unsafe_allow_html=True)
            c3.markdown(f"<p style='text-align: left; font-weight: bold;'>{s['away']}</p>", unsafe_allow_html=True)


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
                assist = f" (assist: {e['assist']})" if e.get("assist") else ""
                st.markdown(f"**{minute}** ⚽ **{player}** — {team}{assist}")
            elif etype == "Card":
                icon = "🟨" if e.get("card") == "Yellow" else "🟥"
                st.markdown(f"**{minute}** {icon} {player} — {team}")
            else:
                st.markdown(f"**{minute}** 🔄 {etype}: {player} — {team}")