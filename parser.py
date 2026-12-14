import re
import pandas as pd


def _norm_name(s: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(s).upper())


def split_card_races(text: str) -> dict:
    if not text.strip():
        return {}
    header_re = re.compile(r"(?m)^(Race\s*(\d{1,2})\s*-\s*[^\n]+)$", re.IGNORECASE)
    matches = list(header_re.finditer(text))
    if not matches:
        return {1: ("Race 1", text)}
    chunks = {}
    for idx, m in enumerate(matches):
        full_title = m.group(1).strip()
        race_num = int(m.group(2))
        start = m.start()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        chunks[race_num] = (full_title, text[start:end])
    return chunks


def parse_single_racecard(chunk: str) -> pd.DataFrame:
    main_block = chunk.split("Stand-by Starter")[0]
    if "MY Race Card LIST" in main_block:
        main_block = main_block.split("MY Race Card LIST", 1)[1]

    rows = []
    pattern = re.compile(
        r"(?m)^\s*(\d{1,2})\s+"
        r"([0-9/\-]+)\s+"
        r"([A-Z0-9'’\-\s]+?)\s+"
        r"(\d{3})\s+"
        r"([A-Za-z\.\-\s]+?)\s+"
        r"(\d{1,2})\s+"
        r"([A-Za-z\.\-\s]+?)\s+"
        r"(\d{2,3})\s+"
        r"([+\-]?\d+|\-)\s+"
        r"(\d{3,4})\s+"
        r"([+*\d\s]+?)\s+"
        r"([A-Za-z0-9/\-\+]*)\s*$"
    )

    for m in pattern.finditer(main_block):
        rtg_raw = m.group(9).strip()
        rows.append({
            "No": int(m.group(1)),
            "Last6": m.group(2).strip(),
            "Horse": re.sub(r"\s+", " ", m.group(3)).strip().upper(),
            "Wt": int(m.group(4)),
            "Jockey": re.sub(r"\s+", " ", m.group(5)).strip(),
            "Draw": int(m.group(6)),
            "Trainer": re.sub(r"\s+", " ", m.group(7)).strip(),
            "Rtg": int(m.group(8)),
            "Rtg_Diff": 0 if rtg_raw == "-" else int(rtg_raw),
            "Gear": m.group(12).strip(),
        })
    return pd.DataFrame(rows)


def parse_all_sectionals_multi_meeting(text: str) -> tuple[pd.DataFrame, int]:
    """Parses cumulative multi-meeting sectional copy-pastes without overwriting duplicate Race 1..11 numbers."""
    if not text.strip():
        return pd.DataFrame(), 0

    # Split by Meeting Date or Race headers sequentially so multiple meetings never collide
    token_re = re.compile(
        r"(?m)(?:Meeting Date\s*:\s*(\d{2}/\d{2}/\d{4})|^\s*Race\s*(\d{1,2})\s*$)",
        re.IGNORECASE,
    )
    matches = list(token_re.finditer(text))
    if not matches:
        df_single = _parse_sec_chunk(text, meeting_date="Unknown", race_num=1)
        return df_single, (1 if not df_single.empty else 0)

    current_date = "M1"
    meeting_count = 0
    seen_dates = set()
    all_dfs = []

    for idx, m in enumerate(matches):
        if m.group(1):
            current_date = m.group(1).strip()
            if current_date not in seen_dates:
                seen_dates.add(current_date)
                meeting_count += 1
            continue

        race_num = int(m.group(2))
        start = m.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        chunk = text[start:end]
        df_part = _parse_sec_chunk(chunk, meeting_date=current_date, race_num=race_num)
        if not df_part.empty:
            all_dfs.append(df_part)

    if not all_dfs:
        return pd.DataFrame(), 0

    return pd.concat(all_dfs, ignore_index=True), max(meeting_count, 1)


def _parse_sec_chunk(chunk: str, meeting_date: str, race_num: int) -> pd.DataFrame:
    clean_text = chunk.split("Play Responsibly")[0]
    if "Finishing Order" in clean_text:
        clean_text = clean_text.split("Finishing Order", 1)[1]

    header_re = re.compile(
        r"(?:^|\n)\s*(\d{1,2})\s+(\d{1,2})\s+([A-Z0-9'’\-\s]+?)\s*\(([A-Z]\d{3})\)"
    )
    matches = list(header_re.finditer(clean_text))

    rows = []
    for idx, m in enumerate(matches):
        fin_pos = int(m.group(1))
        horse_no = int(m.group(2))
        horse = re.sub(r"\s+", " ", m.group(3)).strip().upper()
        brand_code = m.group(4).strip()

        start = m.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(clean_text)
        body = clean_text[start:end]

        time_match = re.search(r"\b(\d:\d{2}\.\d{2})\b", body)
        body_no_total = body[:time_match.start()] if time_match else body
        nums = [float(x) for x in re.findall(r"\b\d{2}\.\d{2}\b", body_no_total)]

        pos_tokens = []
        for line in body_no_total.splitlines():
            s = line.strip()
            if not s or "." in s:
                continue
            pm = re.match(r"^(1[0-4]|[1-9])(?:[^\d]|$)", s)
            if pm:
                pos_tokens.append(int(pm.group(1)))

        early_pos = pos_tokens[0] if pos_tokens else fin_pos
        rows.append({
            "Meeting": meeting_date,
            "Sec_Race": f"R{race_num}",
            "No": horse_no,
            "Horse": horse,
            "Code": brand_code,
            "Last_Fin": fin_pos,
            "Early_Pos": early_pos,
            "Pos_Gained": early_pos - fin_pos,
            "Final_400m": nums[-3] if len(nums) >= 3 else None,
            "Final_200m": nums[-1] if len(nums) >= 1 else None,
        })
    return pd.DataFrame(rows)


def aggregate_sectional_history(df_sec_pool: pd.DataFrame, max_runs: int = 3) -> pd.DataFrame:
    """Aggregates up to `max_runs` most recent sectional starts per horse across all pasted meetings."""
    if df_sec_pool.empty:
        return pd.DataFrame()

    pool = df_sec_pool.copy()
    pool["_key"] = pool["Horse"].apply(_norm_name)

    # Keep last `max_runs` entries per horse in paste order
    recent = pool.groupby("_key", as_index=False, sort=False).tail(max_runs)

    agg_rows = []
    for key, grp in recent.groupby("_key", sort=False):
        latest = grp.iloc[-1]
        agg_rows.append({
            "_key": key,
            "Horse_Sec": latest["Horse"],
            "Sec_Runs": len(grp),
            "Last_Meeting": f"{latest['Meeting']} ({latest['Sec_Race']})",
            "Last_Fin": int(latest["Last_Fin"]),
            "Pos_Gained": round(grp["Pos_Gained"].mean(), 1),
            "Avg_400m": round(grp["Final_400m"].mean(), 2) if grp["Final_400m"].notna().any() else None,
            "Best_400m": round(grp["Final_400m"].min(), 2) if grp["Final_400m"].notna().any() else None,
            "Avg_200m": round(grp["Final_200m"].mean(), 2) if grp["Final_200m"].notna().any() else None,
        })
    return pd.DataFrame(agg_rows)


def compute_scores(df_card: pd.DataFrame, df_sec_agg: pd.DataFrame, weights: dict) -> pd.DataFrame:
    if not df_card.empty and not df_sec_agg.empty:
        card_c = df_card.copy()
        card_c["_key"] = card_c["Horse"].apply(_norm_name)
        df = pd.merge(card_c, df_sec_agg.drop(columns=["Horse_Sec"], errors="ignore"), on="_key", how="left").drop(columns=["_key"])
    elif not df_card.empty:
        df = df_card.copy()
    else:
        df = df_sec_agg.rename(columns={"Horse_Sec": "Horse"}).drop(columns=["_key"], errors="ignore").copy()

    if "Avg_400m" in df.columns and df["Avg_400m"].notna().any():
        min_400 = df["Avg_400m"].min()
        min_200 = df["Avg_200m"].min()
        s400 = 100.0 - ((df["Avg_400m"].fillna(df["Avg_400m"].median()) - min_400) * 18.0)
        s200 = 100.0 - ((df["Avg_200m"].fillna(df["Avg_200m"].median()) - min_200) * 22.0)
        df["Strong_Finish_Idx"] = (0.6 * s400 + 0.4 * s200).clip(0, 105).round(1)
    else:
        df["Strong_Finish_Idx"] = 50.0

    if "Pos_Gained" in df.columns and df["Pos_Gained"].notna().any():
        df["Closing_Gain_Idx"] = (55.0 + df["Pos_Gained"].fillna(0) * 5.5).clip(20, 100).round(1)
    else:
        df["Closing_Gain_Idx"] = 50.0

    def calc_form(row):
        pts = 50.0
        runs = [int(x) for x in re.findall(r"\d+", str(row.get("Last6", "")))]
        for i, r in enumerate(reversed(runs[-4:])):
            w = 1.0 - (i * 0.2)
            if r == 1:
                pts += 14 * w
            elif r == 2:
                pts += 9 * w
            elif r == 3:
                pts += 5 * w
            elif r >= 10:
                pts -= 3 * w
        rtg_diff = row.get("Rtg_Diff", 0)
        if pd.notna(rtg_diff):
            pts += float(rtg_diff) * 1.5
        return round(min(max(pts, 10.0), 100.0), 1)

    df["Form_Idx"] = df.apply(calc_form, axis=1)

    draw_score = (
        70.0 - ((df["Draw"].fillna(6) - 1) / (max(df["Draw"].max(), 12) - 1)) * 30.0
        if "Draw" in df.columns and df["Draw"].notna().any()
        else 50.0
    )
    wt_bonus = (128.0 - df["Wt"].fillna(126)) * 0.8 if "Wt" in df.columns and df["Wt"].notna().any() else 0.0
    df["Draw_Wt_Idx"] = (draw_score + wt_bonus).clip(20, 100).round(1)

    tot_w = max(sum(weights.values()), 0.01)
    df["Power_Score"] = (
        (
            df["Strong_Finish_Idx"] * weights["close"]
            + df["Closing_Gain_Idx"] * weights["gain"]
            + df["Form_Idx"] * weights["form"]
            + df["Draw_Wt_Idx"] * weights["draw"]
        )
        / tot_w
    ).round(2)

    def make_badge(row):
        badges = []
        if row.get("Strong_Finish_Idx", 0) >= 92:
            badges.append("🔥 Elite Closer")
        if pd.notna(row.get("Pos_Gained")) and row["Pos_Gained"] >= 4.0:
            badges.append(f"🚀 +{row['Pos_Gained']:.1f} Avg Pos")
        if pd.notna(row.get("Last_Fin")) and row["Last_Fin"] >= 5 and row.get("Strong_Finish_Idx", 0) >= 90:
            badges.append("💎 Unlucky / Eye-Catcher")
        if pd.notna(row.get("Sec_Runs")) and row["Sec_Runs"] >= 2:
            badges.append(f"📊 {int(row['Sec_Runs'])}x Runs")
        return " | ".join(badges) if badges else "-"

    df["Alert"] = df.apply(make_badge, axis=1)
    return df.sort_values("Power_Score", ascending=False).reset_index(drop=True)
