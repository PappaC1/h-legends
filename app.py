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
    tab_card, tab_sec = st.tabs(["1. Paste Race Card(s)", "2. Paste Multi-Meeting Sectionals"])
raw_card = tab_card.text_area("Paste upcoming HKJC Race Card(s)", height=180)
raw_sec = tab_sec.text_area("Paste 1 or multiple past HKJC Sectional meetings", height=180)
run_btn = st.button("🚀 Analyze & Generate Final Picks", type="primary", use_container_width=True)

def _norm(s: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(s).upper())

def _meta(text: str) -> tuple:
    c = "ST" if "Sha Tin" in text else ("HV" if "Happy Valley" in text else "")
    dm = re.search(r"\b(1000|1200|1400|1600|1650|1800|2000|2200|2400)M\b", text, re.I)
    d = int(dm.group(1)) if dm else None
    s = "AWT" if re.search(r"All[ \t]*Weather|AWT", text, re.I) else ("Turf" if re.search(r"\bTurf\b", text, re.I) else "")
    return c, d, s

def split_cards(text: str) -> dict:
    if not text.strip():
        return {}
    ms = list(re.finditer(r"(?m)^(Race[ \t]*(\d{1,2})[ \t]*-[ \t]*[^\n]+)$", text, re.I))
    if not ms:
        return {1: ("Race 1", text)}
    return {int(m.group(2)): (m.group(1).strip(), text[m.start():(ms[i + 1].start() if i + 1 < len(ms) else len(text))]) for i, m in enumerate(ms)}

def parse_card(chunk: str) -> tuple:
    course, dist, surf = _meta(chunk[:500])
    blk = chunk.split("Stand-by Starter")[0].split("MY Race Card LIST")[-1]
    pat = re.compile(r"(?m)^[ \t]*(\d{1,2})[ \t]+([0-9/\-]+)[ \t]+([A-Z0-9'’\- ]+?)[ \t]+(\d{3})[ \t]+([A-Za-z\.\- ]+?)[ \t]+(\d{1,2})[ \t]+([A-Za-z\.\- ]+?)[ \t]+(\d{2,3})[ \t]+([+\-]?\d+|\-)[ \t]+(\d{3,4})[ \t]+([+*\d ]+?)[ \t]+([A-Za-z0-9/\-\+]*)[ \t]*$")
    rows = [{"No": int(m.group(1)), "Last6": m.group(2).strip(), "Horse": re.sub(r"\s+", " ", m.group(3)).strip().upper(), "Wt": int(m.group(4)), "Jockey": re.sub(r"\s+", " ", m.group(5)).strip(), "Draw": int(m.group(6)), "Trainer": re.sub(r"\s+", " ", m.group(7)).strip(), "Rtg": int(m.group(8)), "Rtg_Diff": 0 if m.group(9).strip() == "-" else int(m.group(9).strip())} for m in pat.finditer(blk)]
    return pd.DataFrame(rows), course, dist, surf

    def _sec_chunk(chunk: str, m_date: str, course: str, r_num: int) -> pd.DataFrame:
    _, dist, surf = _meta(chunk[:350])
    txt = chunk.split("Play Responsibly")[0].split("Finishing Order")[-1]
    ms = list(re.finditer(r"(?:^|\n)[ \t]*(\d{1,2})[ \t]+(\d{1,2})[ \t]+([A-Z0-9'’\- ]+?)[ \t]*\(([A-Z]\d{3})\)", txt))
    rows = []
    for i, m in enumerate(ms):
        fin = int(m.group(1))
        body = txt[m.end():(ms[i + 1].start() if i + 1 < len(ms) else len(txt))]
        tm = re.search(r"\b(\d:\d{2}\.\d{2})\b", body)
        sub = body[:tm.start()] if tm else body
        nums = [float(x) for x in re.findall(r"\b\d{2}\.\d{2}\b", sub)]
        pos = [int(pm.group(1)) for ln in sub.splitlines() if "." not in ln and (pm := re.match(r"^(1[0-4]|[1-9])(?:[^\d]|$)", ln.strip()))]
        early = pos[0] if pos else fin
        rows.append({"Meeting": m_date, "Course": course, "Surface": surf, "Dist": dist, "Sec_Race": f"R{r_num}", "No": int(m.group(2)), "Horse": re.sub(r"\s+", " ", m.group(3)).strip().upper(), "Last_Fin": fin, "Pos_Gained": early - fin, "Final_400m": nums[-3] if len(nums) >= 3 else None, "Final_200m": nums[-1] if nums else None})
    df = pd.DataFrame(rows)
    if not df.empty:
        df["Rel_400m"] = (df["Final_400m"] - df["Final_400m"].median()).round(2) if df["Final_400m"].notna().any() else None
        df["Rel_200m"] = (df["Final_200m"] - df["Final_200m"].median()).round(2) if df["Final_200m"].notna().any() else None
    return df

def parse_sectionals(text: str) -> tuple:
    if not text.strip():
        return pd.DataFrame(), 0
    ms = list(re.finditer(r"(?m)(?:Meeting Date[ \t]*:[ \t]*(\d{2}/\d{2}/\d{4})([^\n]*)|^[ \t]*Race[ \t]*(\d{1,2})[ \t]*$)", text, re.I))
    if not ms:
        df_s = _sec_chunk(text, "Unknown", "", 1)
        return df_s, (1 if not df_s.empty else 0)
    c_date, c_course, seen, dfs = "M1", "", set(), []
    for i, m in enumerate(ms):
        if m.group(1):
            c_date = m.group(1).strip()
            tail = m.group(2) or ""
            c_course = "ST" if "Sha Tin" in tail else ("HV" if "Happy Valley" in tail else c_course)
            seen.add(c_date)
            continue
        end = ms[i + 1].start() if i + 1 < len(ms) else len(text)
        part = _sec_chunk(text[m.end():end], c_date, c_course, int(m.group(3)))
        if not part.empty:
            dfs.append(part)
    return (pd.concat(dfs, ignore_index=True), max(len(seen), 1)) if dfs else (pd.DataFrame(), 0)
def score_runners(df_c: pd.DataFrame, df_sp: pd.DataFrame, tc: str = "", td=None, ts: str = "") -> pd.DataFrame:
    agg = []
    if not df_sp.empty:
        for k, fg in df_sp.assign(_k=df_sp["Horse"].apply(_norm)).groupby("_k", sort=False):
            s_ok = True
            if ts and "Surface" in fg.columns:
                sub = fg[fg["Surface"] == ts]
                if not sub.empty: g = sub.tail(max_sec_runs)
                elif strict_surface: continue
                else: g, s_ok = fg.tail(max_sec_runs), False
            else: g = fg.tail(max_sec_runs)
            lat = g.iloc[-1]
            cd = " ".join(x for x in [lat["Course"], f"{int(lat['Dist'])}m" if pd.notna(lat["Dist"]) else "", lat["Surface"]] if x)
            agg.append({"_k": k, "Horse_Sec": lat["Horse"], "Sec_Runs": len(g), "Last_Run": f"{lat['Meeting']} {lat['Sec_Race']} ({cd})".strip(), "Last_Course": lat["Course"], "Last_Surface": lat["Surface"], "Surf_Match": s_ok, "Last_Dist": lat["Dist"], "Last_Fin": int(lat["Last_Fin"]), "Pos_Gained": round(g["Pos_Gained"].mean(), 1), "Avg_400m": round(g["Final_400m"].mean(), 2) if g["Final_400m"].notna().any() else None, "Rel_400m": round(g["Rel_400m"].mean(), 2) if g["Rel_400m"].notna().any() else None, "Rel_200m": round(g["Rel_200m"].mean(), 2) if g["Rel_200m"].notna().any() else None})
    df_a = pd.DataFrame(agg)
    if not df_c.empty and not df_a.empty: df = pd.merge(df_c.assign(_k=df_c["Horse"].apply(_norm)), df_a.drop(columns=["Horse_Sec"]), on="_k", how="left").drop(columns=["_k"])
    elif not df_c.empty: df = df_c.copy()
    else: df = df_a.rename(columns={"Horse_Sec": "Horse"}).drop(columns=["_k"], errors="ignore").copy()

    if "Rel_400m" in df.columns and df["Rel_400m"].notna().any():
        sf = 0.6 * (70.0 - df["Rel_400m"].fillna(0.0) * 25.0) + 0.4 * (70.0 - df["Rel_200m"].fillna(0.0) * 30.0)
        if "Surf_Match" in df.columns: sf -= (df["Surf_Match"] == False).astype(float) * 5.0
        if ts and "Last_Surface" in df.columns: sf += (df["Last_Surface"] == ts).astype(float) * 3.5
        if tc and "Last_Course" in df.columns: sf += (df["Last_Course"] == tc).astype(float) * 3.0
        if td and "Last_Dist" in df.columns: sf += ((df["Last_Dist"] - td).abs() <= 200).astype(float) * 3.5
        df["Strong_Finish_Idx"] = sf.clip(15, 105).round(1)
    else: df["Strong_Finish_Idx"] = 50.0

    df["Closing_Gain_Idx"] = (55.0 + df["Pos_Gained"].fillna(0) * 5.5).clip(20, 100).round(1) if "Pos_Gained" in df.columns and df["Pos_Gained"].notna().any() else 50.0
    df["Form_Idx"] = [round(min(max(50.0 + (float(r["Rtg_Diff"]) * 1.5 if pd.notna(r.get("Rtg_Diff")) else 0.0) + sum((14 if x == 1 else 9 if x == 2 else 5 if x == 3 else -3 if x >= 10 else 0) * (1.0 - i * 0.2) for i, x in enumerate(reversed([int(n) for n in re.findall(r"\d+", str(r.get("Last6", "")))][-4:]))), 10.0), 100.0), 1) for _, r in df.iterrows()]
    d_sc = 72.0 - ((df["Draw"].fillna(6) - 1) / (max(df["Draw"].max(), 12) - 1)) * (36.0 if ts == "AWT" else 30.0) if "Draw" in df.columns and df["Draw"].notna().any() else 50.0
    w_sc = (128.0 - df["Wt"].fillna(126)) * 0.8 if "Wt" in df.columns and df["Wt"].notna().any() else 0.0
    df["Draw_Wt_Idx"] = (d_sc + w_sc).clip(20, 100).round(1)
    df["Power_Score"] = ((df["Strong_Finish_Idx"] * weights["close"] + df["Closing_Gain_Idx"] * weights["gain"] + df["Form_Idx"] * weights["form"] + df["Draw_Wt_Idx"] * weights["draw"]) / max(sum(weights.values()), 0.01)).round(2)
    df["Alert"] = [" | ".join(filter(None, ["🔥 Elite Closer" if r.get("Strong_Finish_Idx", 0) >= 88 else "", f"🚀 +{r['Pos_Gained']:.1f} Pos" if pd.notna(r.get("Pos_Gained")) and r["Pos_Gained"] >= 4.0 else "", "💎 Eye-Catcher" if pd.notna(r.get("Last_Fin")) and r["Last_Fin"] >= 5 and r.get("Strong_Finish_Idx", 0) >= 85 else "", "🎯 C&D+Surf" if (not tc or r.get("Last_Course") == tc) and (not ts or r.get("Last_Surface") == ts) and td and pd.notna(r.get("Last_Dist")) and abs(r["Last_Dist"] - td) <= 200 else (f"⚠️ {r['Last_Surface']}->{ts}" if r.get("Surf_Match") is False and r.get("Last_Surface") else "")])) or "-" for _, r in df.iterrows()]
    return df.sort_values("Power_Score", ascending=False).reset_index(drop=True)

if run_btn or raw_card.strip() or raw_sec.strip():
    cards = split_cards(raw_card)
    df_sec, m_cnt = parse_sectionals(raw_sec)
    if not cards and df_sec.empty:
        st.warning("No races detected yet. Paste your Race Card(s) in Tab 1 and/or Sectionals in Tab 2, then tap Analyze.")
    else:
        t_cnt = int((df_sec["Surface"] == "Turf").sum()) if not df_sec.empty else 0
        a_cnt = int((df_sec["Surface"] == "AWT").sum()) if not df_sec.empty else 0
        st.success(f"Cards: {len(cards)} | Meetings: {m_cnt} | Runs: {len(df_sec)} (Turf: {t_cnt}, AWT: {a_cnt})")
        results, summary = {}, []
        if cards:
            for rn, (ct, ch) in sorted(cards.items()):
                dfc, cc, cd, cs = parse_card(ch)
                if not dfc.empty: results[rn] = (f"{ct} [{cc} {cd}m {cs}]", score_runners(dfc, df_sec, cc, cd, cs))
        else:
            for i, sl in enumerate(["Turf", "AWT"], 1):
                sub = df_sec[df_sec["Surface"] == sl]
                if not sub.empty: results[i] = (f"{sl} Sectional Leaderboard ({len(sub)} runs)", score_runners(pd.DataFrame(), sub, ts=sl))
        for rn, (ttl, rnk) in results.items():
            if rnk.empty: continue
            for idx, r in rnk.iterrows():
                if idx == 0 or r["Alert"] != "-": summary.append({"Race": f"R{rn}", "Tag": "🏆 #1 Pick" if idx == 0 else "⚡ Alert", "No": int(r["No"]) if pd.notna(r.get("No")) else None, "Horse": r["Horse"], "Last_Run": r.get("Last_Run", "-"), "Rel_400m": r.get("Rel_400m"), "Power_Score": r["Power_Score"], "Alert": r["Alert"]})
        if summary:
            st.subheader("Meeting Quick Sheet (R1–R9 Final Picks)")
            dfs = pd.DataFrame(summary)
            st.dataframe(dfs[dfs["Alert"] != "-"] if only_alerts else dfs, use_container_width=True)
        for rn, (ttl, rnk) in results.items():
            with st.expander(f"{ttl} ({len(rnk)} runners)", expanded=expand_all):
                cols = st.columns(min(3, len(rnk)))
                for i, (_, r) in enumerate(rnk.head(3).iterrows()): cols[i].metric(f"#{i+1}: {int(r['No']) if pd.notna(r.get('No')) else '?'}. {r['Horse']}", f"{r['Power_Score']} pts", f"Rel 400m: {r['Rel_400m']:+.2f}s" if pd.notna(r.get("Rel_400m")) else "N/A")
                st.dataframe(rnk[[c for c in ["No", "Horse", "Draw", "Wt", "Jockey", "Last_Run", "Last_Fin", "Pos_Gained", "Rel_400m", "Avg_400m", "Strong_Finish_Idx", "Form_Idx", "Power_Score", "Alert"] if c in rnk.columns]], use_container_width=True)
