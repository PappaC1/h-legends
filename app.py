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


@st.cache_data(ttl=3600)
def scrape_hkjc_race(race_date: str, venue: str, race_no: int) -> pd.DataFrame:
    base_url = "/".join([
        "https://hkjc.com",
        "racing",
        "information",
        "English",
        "Racing",
    ])
    sec_url = (
        f"{base_url}/DisplaySectionalTime.aspx"
        f"?RaceDate={race_date}&Racecourse={venue}&RaceNo={race_no}"
    )
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

    response = requests.get(sec_url, headers=headers, timeout=15)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "lxml")

    table = soup.find("table", class_="table_bd")
    if not table:
        return pd.DataFrame()

    rows = []
    for tr in table.find_all("tr")[2:]:
        cols = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
        if len(cols) < 6:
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
            last_400m = round(splits[-2] + splits[-1], 2)
            last_200m = splits[-1]
        else:
            last_400m = None
            last_200m = None

        rows.append({
            "Pos": finishing_pos,
            "No": horse_no,
            "Horse": horse_name,
            "Last_400m": last_400m,
            "Last_200m": last_200m,
            "Final_Time": cols[-1],
        })

    df = pd.DataFrame(rows)
    if df.empty or df["Last_400m"].isnull().all():
        return df

    res_url = (
        f"{base_url}/LocalResults.aspx"
        f"?RaceDate={race_date}&Racecourse={venue}&RaceNo={race_no}"
    )
    res_resp = requests.get(res_url, headers=headers, timeout=15)
    res_soup = BeautifulSoup(res_resp.text, "lxml")
    res_table = res_soup.find("table", class_="f_tac table_bd draggable")
    if res_table:
        lb_map = {}
        for tr in res_table.find_all("tr")[1:]:
            tds = [td.get_text(strip=True) for td in tr.find_all("td")]
            if len(tds) >= 9:
                lb_map[tds[1]] = parse_lengths_behind(tds[8])
        df["Lengths_Behind"] = df["No"].map(lb_map).fillna(0.0)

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


col1, col2, col3 = st.columns([2, 1, 1])
with col1:
    date_input = st.text_input("Race Date (DD/MM/YYYY)", value="02/12/2026")
with col2:
    venue_input = st.selectbox("Track", options=["HV", "ST"], index=0)
with col3:
    race_number = st.number_input("Race", min_value=1, max_value=11, value=3)

fetch_btn = st.button("🚀 Pull Sectional Data", type="primary", use_container_width=True)

if fetch_btn:
    with st.spinner("Scraping HKJC sectionals and beaten lengths..."):
        try:
            result_df = scrape_hkjc_race(date_input, venue_input, race_number)
            if result_df.empty:
                st.warning("No sectional data found. Check that the Date and Track (HV/ST) match a completed meeting.")
            else:
                st.subheader(f"{venue_input} Race {race_number} ({date_input}) – Strong Finish Rankings")
                st.dataframe(result_df, use_container_width=True, hide_index=True)
        except Exception as e:
            st.error(f"Error fetching data: {e}")
