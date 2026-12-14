import pandas as pd
import streamlit as st
from parser import (
    aggregate_sectional_history,
    compute_scores,
    parse_all_sectionals_multi_meeting,
    parse_single_racecard,
    split_card_races,
)

st.set_page_config(page_title="HKJC Strong Finish & Card Analyzer", layout="wide")
st.title("HKJC Strong Finish & Card Analyzer")
st.caption("Cumulative multi-meeting sectional & racecard analyzer for HKJC.")

# --- Sidebar Controls ---
st.sidebar.header("Scoring Weights")
weights = {
    "close": st.sidebar.slider("Strong Finish (Avg 400m & 200m)", 0.0, 5.0, 3.0, 0.1),
    "gain": st.sidebar.slider("Positions Gained in Straight", 0.0, 5.0, 1.8, 0.1),
    "form": st.sidebar.slider("Recent Form & Rtg Momentum", 0.0, 5.0, 1.2, 0.1),
    "draw": st.sidebar.slider("Draw & Weight Advantage", 0.0, 3.0, 0.8, 0.1),
}

st.sidebar.header("History & Display")
max_sec_runs = st.sidebar.slider("Max Past Sectional Runs to Average", 1, 5, 3, 1)
expand_all = st.sidebar.checkbox("Expand All Races by Default", value=True)
only_alerts = st.sidebar.checkbox("Show Only Alert Runners in Summary", value=False)

# --- Two-Tab Input ---
tab_card, tab_sec = st.tabs(["1. Paste Race Card(s)", "2. Paste Multi-Meeting Sectionals"])

with tab_card:
    raw_card = st.text_area(
        "Paste upcoming HKJC Race Card(s)",
        height=200,
        placeholder="Paste Race 1, Race 2, ... or 'All Races' from HKJC Race Card here...",
    )

with tab_sec:
    raw_sec = st.text_area(
        "Paste 1 or multiple past HKJC Sectional Time meetings (one below the other)",
        height=200,
        placeholder="Paste Meeting 1 Sectionals, then paste Meeting 2 & Meeting 3 Sectionals right underneath...",
    )

card_races = split_card_races(raw_card)
df_sec_raw, meeting_cnt = parse_all_sectionals_multi_meeting(raw_sec)
df_sec_agg = aggregate_sectional_history(df_sec_raw, max_runs=max_sec_runs)

if not card_races and df_sec_raw.empty:
    st.info("Paste upcoming **Race Card(s)** in Tab 1 and/or **1–5 past Sectional Meetings** in Tab 2.")
else:
    status_parts = []
    if card_races:
        status_parts.append(f"Card Races: {len(card_races)} ({', '.join(f'R{n}' for n in sorted(card_races))})")
    if not df_sec_raw.empty:
        status_parts.append(
            f"Meetings: {meeting_cnt} | Total Runs: {len(df_sec_raw)} | Unique Horses: {len(df_sec_agg)}"
        )
    st.success(" | ".join(status_parts))

    summary_rows = []
    race_results = {}

    if card_races:
        for r_num, (card_title, card_chunk) in sorted(card_races.items()):
            df_c = parse_single_racecard(card_chunk)
            if not df_c.empty:
                race_results[r_num] = (card_title, compute_scores(df_c, df_sec_agg, weights))
    elif not df_sec_agg.empty:
        race_results[1] = ("Cumulative Sectional Leaderboard (All Pasted Meetings)", compute_scores(pd.DataFrame(), df_sec_agg, weights))

    for r_num, (title, ranked) in race_results.items():
        if ranked.empty:
            continue
        top = ranked.iloc[0]
        summary_rows.append({
            "Race": f"R{r_num}",
            "Tag": "🏆 #1 Top Pick",
            "No": int(top["No"]) if pd.notna(top.get("No")) else None,
            "Horse": top["Horse"],
            "Runs": int(top["Sec_Runs"]) if pd.notna(top.get("Sec_Runs")) else 0,
            "Avg_400m": top.get("Avg_400m"),
            "Avg_200m": top.get("Avg_200m"),
            "Power_Score": top["Power_Score"],
            "Alert": top["Alert"],
        })
        for _, r in ranked.iloc[1:].iterrows():
            if r["Alert"] != "-":
                summary_rows.append({
                    "Race": f"R{r_num}",
                    "Tag": "⚡ Alert Runner",
                    "No": int(r["No"]) if pd.notna(r.get("No")) else None,
                    "Horse": r["Horse"],
                    "Runs": int(r["Sec_Runs"]) if pd.notna(r.get("Sec_Runs")) else 0,
                    "Avg_400m": r.get("Avg_400m"),
                    "Avg_200m": r.get("Avg_200m"),
                    "Power_Score": r["Power_Score"],
                    "Alert": r["Alert"],
                })

    if summary_rows:
        st.subheader("Meeting Quick Sheet (Top Picks & Closing Alerts)")
        df_summary = pd.DataFrame(summary_rows)
        if only_alerts:
            df_summary = df_summary[df_summary["Alert"] != "-"]
        st.dataframe(df_summary.reset_index(drop=True), use_container_width=True)

    for r_num, (title, ranked) in race_results.items():
        with st.expander(f"{title} ({len(ranked)} runners)", expanded=expand_all):
            top3 = ranked.head(3)
            cols = st.columns(min(3, len(top3)))
            for i, (_, r) in enumerate(top3.iterrows()):
                with cols[i]:
                    no_lbl = int(r["No"]) if pd.notna(r.get("No")) else "?"
                    f400 = f"{r['Avg_400m']:.2f}s" if pd.notna(r.get("Avg_400m")) else "N/A"
                    f200 = f"{r['Avg_200m']:.2f}s" if pd.notna(r.get("Avg_200m")) else "N/A"
                    runs_lbl = f" ({int(r['Sec_Runs'])}x)" if pd.notna(r.get("Sec_Runs")) else ""
                    st.metric(
                        label=f"#{i+1}: {no_lbl}. {r['Horse']}{runs_lbl}",
                        value=f"{r['Power_Score']} pts",
                        delta=f"Avg 400m: {f400} | 200m: {f200}",
                    )

            preferred_cols = [
                "No", "Horse", "Draw", "Wt", "Jockey", "Trainer",
                "Sec_Runs", "Last_Meeting", "Last_Fin", "Pos_Gained",
                "Avg_400m", "Best_400m", "Avg_200m", "Strong_Finish_Idx",
                "Form_Idx", "Power_Score", "Alert",
            ]
            show_cols = [c for c in preferred_cols if c in ranked.columns]
            st.dataframe(ranked[show_cols].reset_index(drop=True), use_container_width=True)

    if not df_sec_raw.empty:
        with st.expander(f"Raw Sectional History Pool ({len(df_sec_raw)} runs across {meeting_cnt} meeting(s))", expanded=False):
            st.dataframe(df_sec_raw.reset_index(drop=True), use_container_width=True)
