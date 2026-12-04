import re
import pandas as pd
import requests
from bs4 import BeautifulSoup
import streamlit as st

st.set_page_config(page_title="HKJC Strong Finish Analyzer", layout="wide")
st.title("🏇 HKJC Strong Finish & Sectional Analyzer")


def parse_lengths_behind(lb_str: str) -> float:
    """Converts HKJC beaten lengths strings (e.g., '1-1/4', 'NK', 'SH', '-') to floats."""
    lb_str = str(lb_str).strip().upper()
    if lb_str in ["-", "", "NAN", "NONE"]:
        return 0.0  # Winner
    special_margins = {
        "NOSE": 0.05,
        "N": 0.05,
        "SH": 0.1,
        "HD": 0.2,
        "NK": 0.3,
    }
    if lb_str in special_margins:
        return special_margins[lb_str]

    # Handle fractions like '1-1/4' or '3/4'
    total = 0.0
    parts = lb_str.split("-")
    for part in parts:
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
def scrape_hkjc_race(race_date: str, race_no: int) -> pd.DataFrame:
    """Scrapes HKJC Sectional Time page for a given date (DD/MM/YYYY) and race number."""
    url = f"https://hkjc.com{race_date}&RaceNo={race_no}"
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        )
    }

    response = requests.get(url, headers=headers, timeout=15)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "lxml")

    table = soup.find("table", class_="table_bd")
    if not table:
        return pd.DataFrame()

    rows = []
    for tr in table.find_all("tr")[2:]:  # Skip header rows
        cols = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
        if len(cols) < 6:
            continue

        finishing_pos = cols[0]
        horse_no = cols[1]
        horse_name = re.sub(r"\s*\([A-Z0-9]+\)", "", cols[2]).strip()

        # Extract all split times in seconds (e.g., 22.85, 23.10)
        splits = []
        for cell in cols[3:-1]:
            matches = re.findall(r"\b\d{2}\.\d{2}\b", cell)
            if matches:
                # Usually the second number in the cell is the sectional split time
                splits.append(float(matches[-1]))

        final_time = cols[-1]

        # Ensure we have at least the final 400m and 200m splits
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
            "Final_Time": final_time,
        })

    df = pd.DataFrame(rows)
    if df.empty or df["Last_400m"].isnull().all():
        return df

    # Scrape Beaten Lengths from the main LocalResults page
    venue_codes = ["HV", "ST"]
    for venue in venue_codes:
        res_url = f"https://hkjc.com{race_date.replace('/', '/')}&Racecourse={venue}&RaceNo={race_no}"
        res_resp = requests.get(res_url, headers=headers, timeout=15)
        res_soup = BeautifulSoup(res_resp.text, "lxml")
        res_table = res_soup.find("table", class_="f_tac table_bd draggable")
        if res_table:
            lb_map = {}
            for tr in res_table.find_all("tr")[1:]:
                tds = [td.get_text(strip=True) for td in tr.find_all("td")]
                if len(tds) >= 9:
                    h_no = tds[1]
                    lb_raw = tds[8]
                    lb_map[h_no] = parse_lengths_behind(lb_raw)
            df["Lengths_Behind"] = df["No"].map(lb_map).fillna(0.0)
            break

    # Feature Engineering: Strong Finish Metrics
    avg_400m = df["Last_400m"].mean()
    avg_200m = df["Last_200m"].mean()

    df["400m_Diff"] = (avg_400m - df["Last_400m"]).round(2)
    df["200m_Diff"] = (avg_200m - df["Last_200m"]).round(2)

    # Strong Finish Index: Rewards fast final 400m/200m even if beaten a few lengths
    df["Strong_Finish_Score"] = (
        (df["400m_Diff"] * 1.5)
        + (df["200m_Diff"] * 2.0)
        - (df.get("Lengths_Behind", 0) * 0.15)
    ).round(2)

    return df.sort_values(by="Strong_Finish_Score", ascending=False)


# --- Streamlit Sidebar Controls ---
with st.sidebar:
    st.header("Race Selection")
    date_input = st.text_input("Race Date (DD/MM/YYYY)", value="02/12/2026")
    race_number = st.number_input(
        "Race Number", min_value=1, max_value=11, value=1
    )
    fetch_btn = st.button("Pull Sectional Data")

if fetch_btn:
    with st.spinner("Scraping HKJC sectionals and beaten lengths..."):
        try:
            result_df = scrape_hkjc_race(date_input, race_number)
            if result_df.empty:
                st.warning(
                    "No sectional data found. Check that the date had a HKJC"
                    " meeting."
                )
            else:
                st.subheader(
                    f"Race {race_number} ({date_input}) – Ranked by Strong"
                    " Finish Score"
                )
                st.dataframe(result_df, use_container_width=True)
        except Exception as e:
            st.error(f"Error fetching data: {e}")
