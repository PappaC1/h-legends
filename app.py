import re
import pandas as pd
import requests
from bs4 import BeautifulSoup
import streamlit as st

st.set_page_config(page_title="HKJC Strong Finish Analyzer", layout="wide")
st.title("🏇 HKJC Strong Finish & Sectional Analyzer")


def parse_lengths_behind(lb_str: str) -> float:
    lb_str = str(lb_str).strip().upper()
    if lb_str in ["-", "", "NAN", "NONE"]:
        return 0.0
    special = {"NOSE": 0.05, "N": 0.05, "SH": 0.1, "HD": 0.2, "NK": 0.3}
    if lb_str in special:
        return special[lb_str]
    total = 0.0
    for part in lb_str.split("-"):
        if "/" in part:
            num, den = part.split("/")
            total += float(num) / float(den)
        else:
            try:
                total += float(part)
            except ValueError:
                pass
    return round(total, 2)


def extract_rows_from_soup(soup: BeautifulSoup) -> pd.DataFrame:
    rows = []
    for table in soup.find_all("table"):
        for tr in table.find_all("tr"):
            cols = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
            if len(cols) < 5:
                continue
            if not re.match(r"^\d{1,2}$", cols[0]) or not re.match(r"^\d{1,2}$", cols[1]):
                continue

            finishing_pos = cols[0]
            horse_no = cols[1]
            horse_name = re.sub(r"\s*\([A-Z0-9]+\)", "", cols[2]).strip()

            splits = []
            for cell in cols[3:-1]:
                matches = re.findall(r"\b\d{2}\.\d{2}\b", cell)
                if matches:
                    splits.append(float(matches[-1]))

            if len(splits) >= 2:
                rows.append({
                    "Pos": finishing_pos,
                    "No": horse_no,
                    "Horse": horse_name,
                    "Last_400m": round(splits[-2] + splits[-1], 2),
                    "Last_200m": splits[-1],
                    "Final_Time": cols[-1],
                })
    return pd.DataFrame(rows)


def score_hkjc_df(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    avg_400m = df["Last_400m"].mean()
    avg_200m = df["Last_200m"].mean()
    df["400m_Diff"] = (avg_400m - df["Last_400m"]).round(2)
    df["200m_Diff"] = (avg_200m - df["Last_200m"]).round(2)
    df["Strong_Finish_Score"] = (
        (df["400m_Diff"] * 1.5)
        + (df["200m_Diff"] * 2.0)
        - (df.get("Lengths_Behind", 0) * 0.15)
    ).round(2)
    return df.sort_values(by="Strong_Finish_Score", ascending=False)


@st.cache_data(ttl=3600)
def scrape_hkjc_race(race_date: str, venue: str, race_no: int) -> pd.DataFrame:
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept-Language": "en-US,en;q=0.9",
    }
    candidate_urls = [
        f"https://hkjc.com{race_date}&RaceNo={race_no}",
        f"https://racing.hkjc.com/en-us/local/information/archive/displaysectionaltime?racedate={race_date}&RaceNo={race_no}",
        f"https://hkjc.com{race_date}&Racecourse={venue}&RaceNo={race_no}",
    ]

    df = pd.DataFrame()
    for url in candidate_urls:
        try:
            resp = requests.get(url, headers=headers, timeout=15)
            if resp.status_code == 200:
                soup = BeautifulSoup(resp.text, "lxml")
                df = extract_rows_from_soup(soup)
                if not df.empty:
                    break
        except Exception:
            continue

    if df.empty:
        return df

    # Fetch beaten lengths from local results
    res_urls = [
        f"https://hkjc.com{race_date}&Racecourse={venue}&RaceNo={race_no}",
        f"https://hkjc.com{race_date}&Racecourse={venue}&RaceNo={race_no}",
    ]
    for r_url in res_urls:
        try:
            r_resp = requests.get(r_url, headers=headers, timeout=15)
            if r_resp.status_code == 200:
                r_soup = BeautifulSoup(r_resp.text, "lxml")
                lb_map = {}
                for tr in r_soup.find_all("tr"):
                    tds = [td.get_text(strip=True) for td in tr.find_all("td")]
                    if len(tds) >= 9 and re.match(r"^\d{1,2}$", tds[0]) and re.match(r"^\d{1,2}$", tds[1]):
                        lb_map[tds[1]] = parse_lengths_behind(tds[8])
                if lb_map:
                    df["Lengths_Behind"] = df["No"].map(lb_map).fillna(0.0)
                    break
        except Exception:
            continue

    return score_hkjc_df(df)


def parse_pasted_hkjc(raw_text: str) -> pd.DataFrame:
    rows = []
    for line in raw_text.splitlines():
        line = line.strip()
        m = re.match(r"^(\d{1,2})\s+(\d{1,2})\s+([A-Z][A-Z\s\'\-]+?)\s*\([A-Z0-9]+\)\s+(.+)$", line)
        if m:
            pos, h_no, h_name, rest = m.group(1), m.group(2), m.group(3).strip(), m.group(4)
            splits = [float(x) for x in re.findall(r"\b\d{2}\.\d{2}\b", rest)]
            time_m = re.search(r"\b\d:\d{2}\.\d{2}\b", rest)
            if len(splits) >= 2:
                rows.append({
                    "Pos": pos,
                    "No": h_no,
                    "Horse": h_name,
                    "Last_400m": round(splits[-2] + splits[-1], 2),
                    "Last_200m": splits[-1],
                    "Final_Time": time_m.group(0) if time_m else "",
                })
    return score_hkjc_df(pd.DataFrame(rows))


tab1, tab2 = st.tabs(["🌐 Auto Fetch HKJC", "📋 Paste HKJC Sectionals"])

with tab1:
    col1, col2, col3 = st.columns([2, 1, 1])
    with col1:
        date_input = st.text_input("Race Date (DD/MM/YYYY)", value="02/12/2026")
    with col2:
        venue_input = st.selectbox("Track", options=["HV", "ST"], index=0)
    with col3:
        race_number = st.number_input("Race", min_value=1, max_value=11, value=3)

    if st.button("🚀 Pull Sectional Data", type="primary", use_container_width=True):
        with st.spinner("Fetching HKJC sectionals..."):
            result_df = scrape_hkjc_race(date_input, venue_input, race_number)
            if result_df.empty:
                st.warning("HKJC did not return tabular sectionals for that URL (their server may block cloud scrapers or use dynamic JS). Use the 'Paste HKJC Sectionals' tab next to it!")
            else:
                st.subheader(f"{venue_input} Race {race_number} ({date_input}) – Strong Finish Rankings")
                st.dataframe(result_df, use_container_width=True, hide_index=True)

with tab2:
    st.markdown("Open HKJC **Sectional Time & Position** on your phone -> **Select All & Copy** -> Paste below:")
    hk_paste = st.text_area("Paste HKJC Sectional Table here:", height=180)
    if st.button("⚡ Analyze Pasted Sectionals", type="primary", use_container_width=True):
        df_pasted = parse_pasted_hkjc(hk_paste)
        if df_pasted.empty:
            st.warning("No sectional rows detected. Make sure you copied from HKJC's Sectional Time table.")
        else:
            st.dataframe(df_pasted, use_container_width=True, hide_index=True)
