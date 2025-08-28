import os
import pandas as pd
import matplotlib.pyplot as plt
import requests
import json

## DO NOT EDIT
USGS_DV_URL = "https://waterservices.usgs.gov/nwis/dv/"
STAT_CD = "00003"    # mean
USGS_IV_URL = "https://waterservices.usgs.gov/nwis/iv/"


# EDIT THESE LINES ONLY
SITE_ID = "07195500"        # Example: Illinois River near Watts, OK
START_DATE = "2015-08-01"   # format YYYY-MM-DD
END_DATE   = "2025-08-01"

def fetch_daily(site_id: str, param_cd: str) -> pd.DataFrame:
    ## Fetch daily mean discharge as a DataFrame with index=date and column = whatever dv you want to pull.
    print(f"Pulling USGS daily discharge for site {SITE_ID} ...")

    params = {
        "format": "json",
        "sites": site_id,
        "parameterCd": param_cd,
        "statCd": STAT_CD,
    }
    params["startDT"] = START_DATE
    params["endDT"] = END_DATE

    r = requests.get(USGS_DV_URL, params=params, timeout=60)
    r.raise_for_status()
    js = r.json()
    print(f"{param_cd} Parameter at Site ID {site_id} successfully pulled!")
    try:
        ts = js["value"]["timeSeries"][0]
        site_name = ts.get("sourceInfo", {}).get("siteName", site_id)
        values = ts["values"][0]["value"]
    except Exception:
        raise SystemExit("No data returned. Check the site id or date range.")
    rows = []
    for v in values:
        dt = pd.to_datetime(v.get("dateTime"))
        val = v.get("value")
        if val in (None, ""):
            continue
        try:
            q = float(val)
        except ValueError:
            continue
        rows.append((dt, q))
    if not rows:
        raise SystemExit("Data list was empty after parsing.")
    df = pd.DataFrame(rows, columns=["date", "param"]).set_index("date").sort_index()
    df.attrs["site_name"] = site_name
    df.attrs["site_id"] = site_id
    #df.to_csv("test.csv")
    return df

def fetch_iv_daily_mean(site_id: str, param_cd: str) -> pd.DataFrame:
    print(f"Pulling USGS daily gage height for site {SITE_ID} ... (note this can take some time)")

    params = {
        "format": "json",
        "sites": site_id,
        "parameterCd": param_cd,
        "startDT": START_DATE,
        "endDT": END_DATE,
    }
    r = requests.get(USGS_IV_URL, params=params, timeout=60)
    r.raise_for_status()
    js = r.json()
    print(f"{param_cd} Parameter at Site ID {site_id} successfully pulled!")

    
    #with open("joe.json", "w") as outfile:
        #json.dump(js, outfile)

    ##potentially super memory intensive for no reason
    ts = js["value"]["timeSeries"][0]
    site_name = ts.get("sourceInfo", {}).get("siteName", site_id)


    ts_list = js.get("value", {}).get("timeSeries", [])
    if not ts_list:
        raise SystemExit(f"No IV data for site {site_id} param {param_cd} in that date range.")

    values = ts_list[0]["values"][0]["value"]

    rows = []
    for v in values:
        s = v.get("value")
        if s in (None, ""):
            continue
        try:
            # Parse as UTC then drop timezone so resample works everywhere
            ts = pd.to_datetime(v["dateTime"], utc=True).to_pydatetime().replace(tzinfo=None)
            rows.append((ts, float(s)))
        except Exception:
            pass

    if not rows:
        raise SystemExit("IV list was empty after parsing.")

    iv = pd.DataFrame(rows, columns=["date", "param"]).set_index("date").sort_index()

    # Belt & suspenders: ensure DatetimeIndex
    iv.index = pd.DatetimeIndex(iv.index, name="date")
    iv.attrs["site_name"] = site_name
    iv.attrs["site_id"] = site_id

    # Now safe to resample
    return iv.resample("D").mean()

def make_monthly_hydrograph(df: pd.DataFrame, base: str):
    """Median of daily discharge grouped by calendar month."""
    mm = df.groupby(df.index.month)["param"].median().reindex(range(1, 12+1))
    mm.index.name = "month"
    mm.to_frame("median_cfs").to_csv(f"{base}_monthly_dischargemedians.csv", float_format="%.2f")

    monthly_means = df["param"].groupby([df.index.year.rename("year"), df.index.month.rename("month")]).mean().reset_index()
    
    idx_max = monthly_means.groupby("month")["param"].idxmax()
    max_by_month = monthly_means.loc[idx_max].set_index("month").reindex(range(1, 13))
    max_by_month["month_name"] = pd.to_datetime(max_by_month.index, format="%m").strftime("%b")
    #max_by_month.to_csv("samcheck.csv")
    max_by_month = max_by_month.drop(columns=['year', 'month_name'])
    max_by_month.to_csv(f"{base}_monthly_dischargemaximums.csv", float_format="%.2f")

    idx_min = monthly_means.groupby("month")["param"].idxmin()
    min_by_month = monthly_means.loc[idx_min].set_index("month").reindex(range(1, 13))
    min_by_month["month_name"] = pd.to_datetime(min_by_month.index, format="%m").strftime("%b")
    min_by_month = min_by_month.drop(columns=['year', 'month_name'])
    min_by_month.to_csv(f"{base}_monthly_dischargeminimums.csv", float_format="%.2f")

    months = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"]
    title = f"{df.attrs.get('site_name','USGS site')} ({df.attrs.get('site_id','')}) — Discharge Monthly Statistics"

    fig, ax = plt.subplots(figsize=(8, 4.5))
    l1, = ax.plot(range(1,13), mm.values, marker="o", label="Median")
    l2, = ax.plot(range(1,13), min_by_month.values, marker="*", label="Minimum")
    
    ax.set_xlabel("Month"); ax.set_ylabel("Daily discharge (cfs)")
    ax.set_xticks(range(1,13)); ax.set_xticklabels(months)

    ax2 = ax.twinx()
    l3, = ax2.plot(range(1,13), max_by_month.values, marker="x", linestyle="--", lw=1, alpha=0.4, color="g", label="Maximum")
    ax2.set_ylabel("Daily discharge (cfs) — max")

    # one combined legend
    lines = [l1, l2, l3]
    labels = [ln.get_label() for ln in lines]
    ax.legend(lines, labels, loc="upper left")

    fig.suptitle(title)
    fig.tight_layout()
    fig.savefig(f"{base}_monthly_hydrograph.png", dpi=300)
    plt.close()

def make_gage_height_graph(df: pd.DataFrame, base: str):
    mm = df.groupby(df.index.month)["param"].median().reindex(range(1, 12+1))
    mm.index.name = "month"
    mm.to_frame("median_height").to_csv(f"{base}_monthly_gagemedians.csv", float_format="%.2f")

    monthly_means = df["param"].groupby([df.index.year.rename("year"), df.index.month.rename("month")]).mean().reset_index()

    idx_max = monthly_means.groupby("month")["param"].idxmax()
    max_by_month = monthly_means.loc[idx_max].set_index("month").reindex(range(1, 13))
    max_by_month["month_name"] = pd.to_datetime(max_by_month.index, format="%m").strftime("%b")
    max_by_month = max_by_month.drop(columns=['year', 'month_name'])
    max_by_month.to_csv(f"{base}_monthly_gagemaximums.csv", float_format="%.2f")

    idx_min = monthly_means.groupby("month")["param"].idxmin()
    min_by_month = monthly_means.loc[idx_min].set_index("month").reindex(range(1, 13))
    min_by_month["month_name"] = pd.to_datetime(min_by_month.index, format="%m").strftime("%b")
    min_by_month = min_by_month.drop(columns=['year', 'month_name'])
    min_by_month.to_csv(f"{base}_monthly_gageminimums.csv", float_format="%.2f")

    months = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"]
    title = f"{df.attrs.get('site_name','USGS site')} ({df.attrs.get('site_id','')}) — Gage Height Monthly Statistics"

    fig, ax = plt.subplots(figsize=(8, 4.5))
    l1, = ax.plot(range(1,13), mm.values, marker="o", label="Median")
    l2, = ax.plot(range(1,13), min_by_month.values, marker="*", label="Minimum")
    ax.set_xlabel("Month"); ax.set_ylabel("Gage height (ft)")
    ax.set_xticks(range(1,13)); ax.set_xticklabels(months)

    ax2 = ax.twinx()
    l3, = ax2.plot(range(1,13), max_by_month.values, marker="x", linestyle="--", lw=1, alpha=0.4, color="g", label="Maximum")
    ax2.set_ylabel("Gage height (ft) — max")

    # One combined legend
    lines = [l1, l2, l3]
    labels = [ln.get_label() for ln in lines]
    ax.legend(lines, labels, loc="upper left")

    fig.suptitle(title)
    fig.tight_layout()
    fig.savefig(f"{base}_gageheight_graph.png", dpi=300)
    plt.close()

def main():
    #00060 for discharge
    df = fetch_daily(SITE_ID, "00060")
    base = SITE_ID

    make_monthly_hydrograph(df, base)
    print("Figure for hydrograph done!")

    ## 00065 for gage height
    df_joe = fetch_iv_daily_mean(SITE_ID, "00065")

    make_gage_height_graph(df_joe, base)
    print("Gage Height figure generated!")
    print("Done. Files saved in this folder:")
    print("Figures:")
    print(f" - {base}_monthly_hydrograph.png")
    print(f" - {base}_flow_duration.png")
    print(f" - {base}_gageheight_graph.png")
    print("Data:")
    print(f" - {base}_monthly_dischargemedians.csv")
    print(f" - {base}_monthly_dischargemaximums.csv")
    print(f" - {base}_monthly_dischargeminimums.csv")
    print()
    print(f" - {base}_monthly_gagemedians.csv")
    print(f" - {base}_monthly_gagemaximums.csv")
    print(f" - {base}_monthly_gageminimums.csv")


if __name__ == "__main__":
    main()
