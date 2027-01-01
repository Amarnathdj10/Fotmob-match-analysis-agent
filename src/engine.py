import os
import json
from pathlib import Path
from dotenv import load_dotenv
from apify_client import ApifyClient
from pydantic import BaseModel, Field
from langchain_core.tools import tool
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.prebuilt import create_react_agent

load_dotenv()

# Ensure cache folders exist
for folder in ["data/feeds", "data/raw", "data/summaries"]:
    Path(folder).mkdir(parents=True, exist_ok=True)


def get_llm():
    return ChatGoogleGenerativeAI(
        model="gemini-3.5-flash-lite",
        timeout=20,
        max_retries=1,
    )


# --- 1. DATA INGESTION + LOCAL CACHE ---

def get_daily_matches(date_str: str) -> list[dict]:
    """Fetch matches for YYYYMMDD from local cache or Apify."""
    feed_path = Path(f"data/feeds/{date_str}.json")
    if feed_path.exists():
        return json.loads(feed_path.read_text(encoding="utf-8"))

    client = ApifyClient(os.getenv("APIFY_API_TOKEN"))
    run = client.actor("incognito_mode/fotmob-matches-scraper").call(
        run_input={"dates": [date_str]}
    )
    if run.status != "SUCCEEDED":
        raise RuntimeError(f"Apify feed failed: {run.status} - {run.status_message}")

    matches = list(client.dataset(run.default_dataset_id).iterate_items())
    feed_path.write_text(json.dumps(matches, indent=2), encoding="utf-8")
    return matches


def get_match_details(match_id: str) -> dict:
    """Fetch full match JSON from local cache or Apify."""
    raw_path = Path(f"data/raw/{match_id}.json")
    if raw_path.exists():
        return json.loads(raw_path.read_text(encoding="utf-8"))

    client = ApifyClient(os.getenv("APIFY_API_TOKEN"))
    run = client.actor("incognito_mode/fotmob-match-details-scraper").call(
        run_input={
            "matchIds": [str(match_id)],
            "proxyConfiguration": {"useApifyProxy": True},
        }
    )
    if run.status != "SUCCEEDED":
        raise RuntimeError(f"Apify match fetch failed: {run.status} - {run.status_message}")

    items = list(client.dataset(run.default_dataset_id).iterate_items())
    if not items:
        raise ValueError(f"No match data returned for match ID {match_id}.")

    match_data = items[0]
    raw_path.write_text(json.dumps(match_data, indent=2), encoding="utf-8")
    return match_data


# --- 2. DYNAMIC TOOL FACTORY ---

def build_match_tools(match_data: dict):
    """Creates the 4 LangChain tools bound to a specific match_data dict."""

    @tool
    def get_match_overview() -> str:
        """Get the final score, venue, referee, Player of the Match, and key team stats (possession, xG, shots, etc.)."""
        home = match_data["homeTeam"]["name"]
        away = match_data["awayTeam"]["name"]
        score = f"{home} {match_data['homeTeam']['score']} - {match_data['awayTeam']['score']} {away}"
        potm = match_data.get("playerOfTheMatch") or {}

        lines = [
            f"Match: {score} ({match_data.get('leagueName')})",
            f"Venue: {match_data.get('venue')} | Referee: {match_data.get('referee')}",
            f"Player of the Match: {potm.get('name', 'N/A')} ({potm.get('teamName', '')})",
            "\nKey Team Stats (Home vs Away):",
        ]
        for stat in match_data.get("teamStats", []):
            if stat.get("group") == "Top stats":
                lines.append(f"- {stat['title']}: {stat['home']} vs {stat['away']}")
        return "\n".join(lines)

    @tool
    def get_match_timeline() -> str:
        """Get the chronological timeline of all match events (goals, assists, cards, substitutions)."""
        home = match_data["homeTeam"]["name"]
        away = match_data["awayTeam"]["name"]
        lines = []
        for e in match_data.get("events", []):
            team = home if e.get("isHome") else away
            minute = f"{e.get('minuteLabel')}'"
            etype = e.get("type")
            player = e.get("playerName", "Unknown")

            if etype == "Goal":
                detail = f"({e['goalType']})" if e.get("goalType") else ""
                assist = f", assist: {e['assist']}" if e.get("assist") else ""
                lines.append(f"{minute} GOAL [{team}] {player} {detail}{assist}".strip())
            elif etype == "Card":
                lines.append(f"{minute} {e.get('card', '')} CARD [{team}] {player}")
            else:
                lines.append(f"{minute} {etype} [{team}] {player}")
        return "\n".join(lines) if lines else "No events recorded."

    @tool
    def get_top_players(team_name: str = "", limit: int = 5) -> str:
        """Get the highest-rated players in the match. Optionally filter by team_name."""
        players = match_data.get("playerStats", [])
        if team_name:
            players = [p for p in players if team_name.lower() in p.get("teamName", "").lower()]
        rated = [p for p in players if p.get("rating_title") is not None]
        rated.sort(key=lambda p: p["rating_title"], reverse=True)

        lines = []
        for p in rated[:limit]:
            lines.append(
                f"- {p['name']} ({p['teamName']}): Rating {p['rating_title']} | "
                f"G: {p.get('goals', 0)}, A: {p.get('assists', 0)}, "
                f"xG+xA: {p.get('xg_and_xa', 0)}, Mins: {p.get('minutes_played', 0)}"
            )
        return "\n".join(lines) if lines else "No rated players found."

    @tool
    def get_player_stats(player_name: str) -> str:
        """Get detailed performance stats for a specific player by name."""
        query = player_name.lower().strip()
        matches = [p for p in match_data.get("playerStats", []) if query in p.get("name", "").lower()]
        if not matches:
            return f"No player found matching '{player_name}'."
        p = matches[0]
        return (
            f"Player: {p['name']} ({p['teamName']}) | Rating: {p.get('rating_title')} | Mins: {p.get('minutes_played')}\n"
            f"- Attack: Goals {p.get('goals', 0)}, Assists {p.get('assists', 0)}, xG+xA {p.get('xg_and_xa', 0)}, Chances Created {p.get('chances_created', 0)}\n"
            f"- Passing: Accurate {p.get('accurate_passes')}, Line-breaking {p.get('line_breaking_passes', 0)}, Final third {p.get('passes_into_final_third', 0)}\n"
            f"- Defense: Defensive actions {p.get('defensive_actions', 0)}, Tackles {p.get('matchstats.headers.tackles', 0)}, Interceptions {p.get('interceptions', 0)}, Duels won {p.get('duel_won', 0)}\n"
            f"- Physical: Distance {p.get('physical_metrics_distance_covered', 0)}m, Top speed {round(p.get('physical_metrics_topspeed', 0), 1)} km/h"
        )

    return [get_match_overview, get_match_timeline, get_top_players, get_player_stats]


# --- 3. AI OVERVIEW + LANGGRAPH AGENT ---

class MatchAIOverview(BaseModel):
    headline: str = Field(description="A punchy 1-sentence headline summarizing the match story.")
    key_takeaways: list[str] = Field(description="3 to 4 concise bullet points explaining why the match ended this way, citing exact stats.")
    standout_performer: str = Field(description="2 sentences on the standout player(s) with exact ratings and stats.")
    suggested_questions: list[str] = Field(description="3 short, intriguing follow-up questions a fan would want to click and ask.")


def get_or_generate_overview(match_id: str, match_data: dict) -> dict:
    summary_path = Path(f"data/summaries/{match_id}.json")
    if summary_path.exists():
        return json.loads(summary_path.read_text(encoding="utf-8"))

    tools = build_match_tools(match_data)
    overview_tool, timeline_tool, top_players_tool, _ = tools

    context = (
        f"=== MATCH OVERVIEW ===\n{overview_tool.invoke({})}\n\n"
        f"=== TIMELINE ===\n{timeline_tool.invoke({})}\n\n"
        f"=== TOP PLAYERS ===\n{top_players_tool.invoke({'limit': 5})}"
    )

    structured_llm = get_llm().with_structured_output(MatchAIOverview)
    prompt = (
        "You are a football analyst writing the 'AI Overview' tab for a completed match. "
        "Use ONLY the facts below—never invent stats.\n\n"
        f"{context}"
    )
    overview_dict = structured_llm.invoke(prompt).model_dump()
    summary_path.write_text(json.dumps(overview_dict, indent=2), encoding="utf-8")
    return overview_dict


def build_match_agent(match_data: dict):
    tools = build_match_tools(match_data)
    system_prompt = (
        "You are an expert football match analyst embedded inside a live-scores app (like FotMob). "
        "Answer the user's questions using ONLY the facts returned by your tools—never guess or invent stats. "
        "Be concise, sharp, and cite exact numbers (xG, ratings, minutes, big chances) to back up your points."
    )
    return create_react_agent(model=get_llm(), tools=tools, prompt=system_prompt)