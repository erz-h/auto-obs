"""
data_manager.py
Pusat terpadu inspeksi database lokal, log audit buletin METAR/ME-48,
rekapitulasi Fklim 71, sandi CLIMAT, serta pelaporan klimatologi (ACS & F-Met).
"""

from datetime import datetime
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import streamlit as st

from acs_reporter import ACSGenerator
from api_client import fetch_sent_metar_from_web
from db import DB_PATH, get_db_connection, get_historical_records, log_metar_bulletin
from fklim import generate_climat_from_fklim, generate_fklim71
from synop_monthly_report import (
    SynopMonthlyReport,
    generate_synoptic_monthly_package,
    plot_pressure_trend,
    plot_rh_and_clouds,
    plot_synoptic_wind_rose,
    plot_temperature_and_rain,
)
from weather_utils import compute_psychrometric_rh, derive_dew_point

PRIMARY_SYNOP_HOURS = {"00", "03", "06", "09", "12", "15", "18", "21"}

ME48_PREVIEW_LABELS = {
    "data_timestamp": "Timestamp UTC",
    "temp_drybulb_c_tttttt": "TT (°C)",
    "temp_wetbulb_c": "Tw (°C)",
    "temp_dewpoint_c_tdtdtd": "Td (°C)",
    "relative_humidity_pc": "RH (%)",
    "pressure_qfe_mb_derived": "QFE (mb)",
    "pressure_qff_mb_derived": "QFF (mb)",
    "wind_speed_ff": "Angin (kt)",
    "wind_dir_deg_dd": "Arah (°)",
    "rainfall_last_mm": "Hujan (mm)",
    "visibility_vv": "Vis (km)",
    "cloud_cover_oktas_m": "N (oktas)",
    "present_weather_ww": "ww",
    "past_weather_w1": "W1",
    "past_weather_w2": "W2",
    "temp_max_c_txtxtx": "Tx (°C)",
    "temp_min_c_tntntn": "Tn (°C)",
    "cloud_low_type_cl": "CL",
    "cloud_med_type_cm": "CM",
    "cloud_high_type_ch": "CH",
    "evaporation_24hours_mm_eee": "Evap (mm)",
    "synced_to_bmkg": "Synced",
}


# ==============================================================================
# HELPER PENGUKURAN PANCI EVAPORASI & SUMBER LOG
# ==============================================================================
def compute_pan_evaporation(
    df_input: pd.DataFrame, prev_month_last_scale2: float = 20.0
) -> pd.DataFrame:
  """Menghitung beda tinggi (H) dan evaporasi (EV) sesuai kaidah panci terbuka."""
  df = df_input.copy()
  for col in ["scale_1", "scale_2", "rainfall_r"]:
    df[col] = pd.to_numeric(df[col], errors="coerce")

  diff_h, ev_list = [], []
  prev_scale_2 = prev_month_last_scale2

  for _, row in df.iterrows():
    s1 = row["scale_1"]
    s2 = row["scale_2"]
    rain = row["rainfall_r"] if pd.notna(row["rainfall_r"]) else 0.0

    if pd.isna(s1) or pd.isna(prev_scale_2):
      h, ev = np.nan, np.nan
    else:
      h = round(prev_scale_2 - s1, 1)
      raw_ev = round(h + rain, 1)
      ev = 7.0 if raw_ev > 7.0 else raw_ev

    diff_h.append(h)
    ev_list.append(ev)
    prev_scale_2 = s2 if pd.notna(s2) else prev_scale_2

  df["diff_h"] = diff_h
  df["evaporation_ev"] = ev_list
  return df


def _format_metar_source_label(source_val: object, row: pd.Series) -> str:
  """Memetakan kolom source dari DB ke label UI, dengan fallback heuristik."""
  norm = str(source_val or "").strip().lower()
  if norm == "web":
    return "🌐 Web / Sync"
  if norm == "local":
    return "🖥️ Lokal / Inputan"

  raw_wmo = str(row.get("wmo_bulletin") or "").upper()
  code = str(row.get("metar_code") or "").upper()
  combined = f"{raw_wmo} {code}"
  if (
      "[WEB]" in combined
      or "STAMET-BERINGIN" in combined
      or "SOURCE=WEB" in combined
      or ("SAID40" in raw_wmo and "NOSIG=" in code and "\n" in raw_wmo)
  ):
    return "🌐 Web / Sync"
  return "🖥️ Lokal / Inputan"


def _enrich_me48_dataframe(df: pd.DataFrame) -> pd.DataFrame:
  """Melengkapi kolom turunan Td/RH kosong pada DataFrame ME-48."""
  out = df.copy()
  if out.empty:
    return out

  tt = pd.to_numeric(out.get("temp_drybulb_c_tttttt"), errors="coerce")
  tw = pd.to_numeric(out.get("temp_wetbulb_c"), errors="coerce")
  qff = pd.to_numeric(
      out.get("pressure_qff_mb_derived"), errors="coerce"
  ).fillna(1013.25)

  if "temp_dewpoint_c_tdtdtd" not in out.columns:
    out["temp_dewpoint_c_tdtdtd"] = np.nan
  td_col = pd.to_numeric(out["temp_dewpoint_c_tdtdtd"], errors="coerce")

  if "relative_humidity_pc" not in out.columns:
    out["relative_humidity_pc"] = np.nan
  rh_col = pd.to_numeric(out["relative_humidity_pc"], errors="coerce")

  for idx in out.index:
    t_val, w_val, p_val = tt.loc[idx], tw.loc[idx], qff.loc[idx]
    if pd.notna(t_val) and pd.notna(w_val):
      if pd.isna(td_col.loc[idx]):
        td_col.loc[idx] = derive_dew_point(
            float(t_val), float(w_val), float(p_val)
        )
      if pd.isna(rh_col.loc[idx]):
        rh_col.loc[idx] = compute_psychrometric_rh(
            float(t_val), float(w_val), float(p_val)
        )

  out["temp_dewpoint_c_tdtdtd"] = td_col
  out["relative_humidity_pc"] = rh_col
  return out


def _enrich_me48_preview(df: pd.DataFrame) -> pd.DataFrame:
  """Merapikan kolom preview ME-48 untuk ditampilkan di st.dataframe."""
  out = _enrich_me48_dataframe(df)
  if out.empty:
    return out

  if "synced_to_bmkg" in out.columns:
    out["synced_to_bmkg"] = out["synced_to_bmkg"].map(
        lambda v: "✅ Ya" if int(v or 0) == 1 else "⏳ Lokal"
    )

  valid_cols = [c for c in ME48_PREVIEW_LABELS if c in out.columns]
  return out[valid_cols].rename(columns=ME48_PREVIEW_LABELS)


def _format_synop_hour_badge(ts_val: object) -> str:
  ts_str = str(ts_val or "")
  hh = ts_str[11:13] if len(ts_str) >= 13 else ""
  if hh in PRIMARY_SYNOP_HOURS:
    return f"Jam Sinoptik ({hh} UTC)"
  return f"Jam Antara ({hh or '--'} UTC)"


def _format_extreme_point(
    df_win: pd.DataFrame, col: str, unit: str = "", mode: str = "max"
) -> tuple[str, str]:
  """Mengembalikan (nilai_terformat, keterangan_waktu) untuk nilai ekstrem."""
  if col not in df_win.columns:
    return "-", "data tidak tersedia"
  series = pd.to_numeric(df_win[col], errors="coerce").dropna()
  if series.empty:
    return "-", "data tidak tersedia"

  idx = series.idxmax() if mode == "max" else series.idxmin()
  val = float(series.loc[idx])
  ts_raw = df_win.loc[idx].get("ts_plot")
  if pd.notna(ts_raw):
    ts_label = f"{pd.Timestamp(ts_raw).strftime('%d %b %H:%M')} UTC"
  else:
    ts_label = str(df_win.loc[idx].get("data_timestamp") or "-")
  return f"{val:.1f}{unit}", f"pukul {ts_label}"


def _render_recent_monitoring_charts(
    df_all: pd.DataFrame, hours_window: int
) -> None:
  """Merender ringkasan ekstrem & grafik monitoring beberapa jam terakhir."""
  st.markdown("##### 2b. Monitoring Grafik Beberapa Jam Terakhir")

  df_mon = _enrich_me48_dataframe(df_all)
  df_mon["ts_plot"] = pd.to_datetime(
      df_mon["data_timestamp"], utc=True, errors="coerce"
  )
  df_mon = df_mon.dropna(subset=["ts_plot"]).sort_values("ts_plot")

  if df_mon.empty:
    st.info("Belum ada timestamp valid untuk menampilkan grafik monitoring.")
    return

  latest_ts = df_mon["ts_plot"].max()
  cutoff = latest_ts - pd.Timedelta(hours=hours_window)
  df_win = df_mon[df_mon["ts_plot"] >= cutoff].copy()

  if df_win.empty:
    st.info(f"Tidak ada rekaman pada rentang {hours_window} jam terakhir.")
    return

  # Hitung suhu max/min (utamakan TT observasi; jika Tx/Tn tersedia, tampilkan juga di caption)
  tt_series = pd.to_numeric(
      df_win.get("temp_drybulb_c_tttttt"), errors="coerce"
  )
  tx_val, tx_time = _format_extreme_point(
      df_win, "temp_drybulb_c_tttttt", " °C", mode="max"
  )
  tn_val, tn_time = _format_extreme_point(
      df_win, "temp_drybulb_c_tttttt", " °C", mode="min"
  )

  qff_series = pd.to_numeric(
      df_win.get("pressure_qff_mb_derived"), errors="coerce"
  ).dropna()
  qff_range = (
      f"{qff_series.min():.1f}–{qff_series.max():.1f} mb"
      if not qff_series.empty
      else "-"
  )

  rh_series = pd.to_numeric(
      df_win.get("relative_humidity_pc"), errors="coerce"
  ).dropna()
  rh_avg = f"{rh_series.mean():.0f}%" if not rh_series.empty else "-"

  rain_series = pd.to_numeric(
      df_win.get("rainfall_last_mm"), errors="coerce"
  ).fillna(0.0)
  rain_sum = f"{rain_series.sum():.1f} mm"

  wind_series = pd.to_numeric(
      df_win.get("wind_speed_ff"), errors="coerce"
  ).dropna()
  wind_max = f"{wind_series.max():.0f} kt" if not wind_series.empty else "-"

  k1, k2, k3, k4, k5 = st.columns(5)
  k1.metric("Suhu Maks (TT)", tx_val, tx_time, delta_color="off")
  k2.metric("Suhu Min (TT)", tn_val, tn_time, delta_color="off")
  k3.metric("Rentang QFF", qff_range, f"{len(df_win)} titik data", delta_color="off")
  k4.metric("Rata-rata RH", rh_avg, f"Hujan: {rain_sum}", delta_color="off")
  k5.metric("Angin Maks", wind_max, f"Jendela {hours_window} jam", delta_color="off")

  # Keterangan tambahan Tx/Tn tercatat ME-48 bila ada
  tx_col = pd.to_numeric(df_win.get("temp_max_c_txtxtx"), errors="coerce").dropna()
  tn_col = pd.to_numeric(df_win.get("temp_min_c_tntntn"), errors="coerce").dropna()
  notes = [
      f"Acuan jendela: `{cutoff.strftime('%Y-%m-%d %H:%M UTC')}` s/d `{latest_ts.strftime('%Y-%m-%d %H:%M UTC')}`."
  ]
  if not tx_col.empty:
    notes.append(f"Tx ME-48 maks: `{tx_col.max():.1f} °C`.")
  if not tn_col.empty:
    notes.append(f"Tn ME-48 min: `{tn_col.min():.1f} °C`.")
  st.caption(" ".join(notes))

  # Grafik 2x2 untuk monitoring cepat
  fig, axes = plt.subplots(2, 2, figsize=(13, 6.8), sharex=True)
  fig.patch.set_alpha(0.0)
  x = df_win["ts_plot"]

  # 1. Suhu TT & Td + Penanda Maks/Min
  ax = axes[0, 0]
  td_series = pd.to_numeric(df_win.get("temp_dewpoint_c_tdtdtd"), errors="coerce")
  ax.plot(x, tt_series, marker="o", markersize=4, linewidth=1.8, label="TT (°C)")
  if not td_series.dropna().empty:
    ax.plot(
        x,
        td_series,
        linestyle="--",
        marker=".",
        markersize=3,
        linewidth=1.3,
        label="Td (°C)",
    )
  valid_tt = tt_series.dropna()
  if not valid_tt.empty:
    idx_max = valid_tt.idxmax()
    idx_min = valid_tt.idxmin()
    ax.scatter(
        [df_win.loc[idx_max, "ts_plot"]],
        [valid_tt.loc[idx_max]],
        zorder=5,
        label=f"Maks {valid_tt.loc[idx_max]:.1f}°C",
    )
    ax.scatter(
        [df_win.loc[idx_min, "ts_plot"]],
        [valid_tt.loc[idx_min]],
        marker="v",
        zorder=5,
        label=f"Min {valid_tt.loc[idx_min]:.1f}°C",
    )
  ax.set_title("Suhu Udara & Titik Embun")
  ax.set_ylabel("°C")
  ax.grid(True, linestyle=":", alpha=0.5)
  ax.legend(loc="best", fontsize=8)

  # 2. Tekanan QFF & QFE
  ax = axes[0, 1]
  qff_plot = pd.to_numeric(df_win.get("pressure_qff_mb_derived"), errors="coerce")
  qfe_plot = pd.to_numeric(df_win.get("pressure_qfe_mb_derived"), errors="coerce")
  if not qff_plot.dropna().empty:
    ax.plot(x, qff_plot, marker="o", markersize=4, linewidth=1.8, label="QFF (mb)")
  if not qfe_plot.dropna().empty:
    ax.plot(
        x,
        qfe_plot,
        linestyle="--",
        marker=".",
        markersize=3,
        linewidth=1.3,
        label="QFE (mb)",
    )
  ax.set_title("Tekanan Udara (QFF / QFE)")
  ax.set_ylabel("mb")
  ax.grid(True, linestyle=":", alpha=0.5)
  if not qff_plot.dropna().empty or not qfe_plot.dropna().empty:
    ax.legend(loc="best", fontsize=8)

  # 3. Kelembapan (RH) & Hujan
  ax = axes[1, 0]
  rh_plot = pd.to_numeric(df_win.get("relative_humidity_pc"), errors="coerce")
  if not rh_plot.dropna().empty:
    ax.plot(x, rh_plot, marker="o", markersize=4, linewidth=1.8, label="RH (%)")
  ax.set_ylim(0, 105)
  ax.set_title("Kelembapan Relatif & Curah Hujan")
  ax.set_ylabel("RH (%)")
  ax.grid(True, linestyle=":", alpha=0.5)
  ax_rain = ax.twinx()
  ax_rain.bar(
      x,
      rain_series,
      width=0.025,
      alpha=0.35,
      label="Hujan (mm)",
  )
  ax_rain.set_ylabel("Hujan (mm)")
  ax.tick_params(axis="x", rotation=25)

  # 4. Kecepatan Angin
  ax = axes[1, 1]
  wind_plot = pd.to_numeric(df_win.get("wind_speed_ff"), errors="coerce")
  if not wind_plot.dropna().empty:
    ax.plot(
        x, wind_plot, marker="s", markersize=4, linewidth=1.8, label="Angin (kt)"
    )
  ax.set_title("Kecepatan Angin Permukaan")
  ax.set_ylabel("knots")
  ax.grid(True, linestyle=":", alpha=0.5)
  ax.tick_params(axis="x", rotation=25)
  if not wind_plot.dropna().empty:
    ax.legend(loc="best", fontsize=8)

  fig.autofmt_xdate(rotation=25)
  plt.tight_layout()
  st.pyplot(fig, use_container_width=True)
  plt.close(fig)


# ==============================================================================
# MAIN RENDER FUNCTION (SUB-TABS MANAGEMENT)
# ==============================================================================
def render_data_manager():
  """Merender seluruh kontrol manajemen data, log audit, dan pelaporan iklim."""
  st.subheader("🗄️ Data Manager, Logs & Climate Reports")
  st.caption(
      f"Pusat pengelolaan database lokal (`{DB_PATH}`), audit buletin GTS, dan"
      " otomasi laporan iklim."
  )

  tab_me48, tab_metar, tab_evap, tab_fklim, tab_reports = st.tabs([
      "🗄️ Observasi ME-48",
      "📡 Log METAR (:00 & :30)",
      "🪣 Arsip Evaporasi Panci",
      "📑 Fklim 71 & CLIMAT",
      "📊 Analisis Lanjutan (ACS / F-Met)",
  ])

  today = datetime.now().date()

  # --------------------------------------------------------------------------
  # SUB-TAB 1: OBSERVASI ME-48
  # --------------------------------------------------------------------------
  with tab_me48:
    st.markdown("##### 1. Rekaman ME-48 & Bulletin Terakhir")
    try:
      df_all = get_historical_records()
    except Exception as e:
      st.error(f"Gagal mengakses database: {e}")
      return

    if not df_all.empty:
      latest = df_all.iloc[0]
      ts_latest = latest.get("data_timestamp", "-")
      sync_status = (
          "✅ Synced ke BMKGSoft"
          if latest.get("synced_to_bmkg") == 1
          else "⏳ Belum Sync / Lokal"
      )
      hour_badge = _format_synop_hour_badge(ts_latest)

      col_meta1, col_meta2 = st.columns(2)
      with col_meta1:
        st.markdown(f"**Timestamp Acuan**: `{ts_latest}` · `{hour_badge}`")
        st.code(
            latest.get("encoded_metar") or "[Belum ada encoded_metar]",
            language="text",
        )
      with col_meta2:
        st.markdown(f"**Status Transmisi**: `{sync_status}`")
        synop_val = latest.get("encoded_synop")
        synop_display = (
            synop_val
            if (pd.notna(synop_val) and str(synop_val).strip())
            else "[Tidak ada SYNOP tersimpan / jam non-sinoptik]"
        )
        st.code(synop_display, language="text")
    else:
      st.warning("Tabel `me48_observations` masih kosong.")
      return

    st.divider()
    st.markdown("##### 2. Filter & Ekspor Riwayat Observasi")

    col_f1, col_f2, col_f3, col_f4, col_f5 = st.columns([1, 1, 1.2, 1, 1])
    with col_f1:
      start_date = st.date_input(
          "Mulai Tanggal", value=today.replace(day=1), key="m48_sdate"
      )
    with col_f2:
      end_date = st.date_input("Sampai Tanggal", value=today, key="m48_edate")
    with col_f3:
      export_mode = st.selectbox(
          "Kategori Jam",
          ["Semua Jam (00 - 23 UTC)", "Khusus Jam Sinoptik (3-Jaman)"],
          key="m48_mode",
      )
    with col_f4:
      sort_order = st.selectbox(
          "Urutan Waktu",
          ["Terbaru ke Terlama (DESC)", "Terlama ke Terbaru (ASC)"],
          key="m48_sort",
      )
    with col_f5:
      monitor_hours = st.selectbox(
          "Jendela Grafik",
          [6, 12, 24, 48, 72],
          index=2,
          format_func=lambda h: f"{h} Jam Terakhir",
          key="m48_mon_hours",
      )

    df_filtered = get_historical_records(
        start_date=str(start_date), end_date=str(end_date)
    )

    if export_mode == "Khusus Jam Sinoptik (3-Jaman)" and not df_filtered.empty:
      df_filtered = df_filtered[
          df_filtered["data_timestamp"]
          .str.slice(11, 13)
          .isin(PRIMARY_SYNOP_HOURS)
      ]

    if not df_filtered.empty:
      df_filtered = df_filtered.sort_values(
          by="data_timestamp",
          ascending=(sort_order == "Terlama ke Terbaru (ASC)"),
      )

    # --- Hitung akumulasi hujan 6 / 12 / 24 jam dari df_all ---
    df_rain = df_all.copy()
    df_rain["ts"] = pd.to_datetime(
        df_rain["data_timestamp"], utc=True, errors="coerce"
    )
    df_rain["rain"] = pd.to_numeric(
        df_rain["rainfall_last_mm"], errors="coerce"
    ).fillna(0.0)

    latest_ts = df_rain["ts"].max()
    if pd.notna(latest_ts):
      rain_6h = df_rain.loc[
          (df_rain["ts"] > latest_ts - pd.Timedelta(hours=6))
          & (df_rain["ts"] <= latest_ts),
          "rain",
      ].sum()
      rain_12h = df_rain.loc[
          (df_rain["ts"] > latest_ts - pd.Timedelta(hours=12))
          & (df_rain["ts"] <= latest_ts),
          "rain",
      ].sum()
      rain_24h = df_rain.loc[
          (df_rain["ts"] > latest_ts - pd.Timedelta(hours=24))
          & (df_rain["ts"] <= latest_ts),
          "rain",
      ].sum()
    else:
      rain_6h = rain_12h = rain_24h = 0.0

    col_s1, col_s2, col_s3, col_s4 = st.columns(4)
    col_s1.metric("Baris Terpilih", len(df_filtered))
    col_s2.metric("Total Arsip DB", len(df_all))
    latest_rain = latest.get("rainfall_last_mm")
    col_s3.metric(
        "Curah Hujan Terakhir",
        (
            f"{float(latest_rain):.1f} mm"
            if pd.notnull(latest_rain)
            else "0.0 mm / null"
        ),
    )
    with col_s4:
      st.write("")
      st.download_button(
          label="📥 Ekspor CSV ME-48",
          data=df_filtered.to_csv(index=False).encode("utf-8"),
          file_name=f"ME48_{start_date}_to_{end_date}.csv",
          mime="text/csv",
          use_container_width=True,
      )

    col_r1, col_r2, col_r3 = st.columns(3)
    col_r1.metric("Akumulasi 6 Jam Terakhir", f"{rain_6h:.1f} mm")
    col_r2.metric("Akumulasi 12 Jam Terakhir", f"{rain_12h:.1f} mm")
    col_r3.metric("Akumulasi 24 Jam Terakhir", f"{rain_24h:.1f} mm")

    st.divider()
    _render_recent_monitoring_charts(df_all, monitor_hours)

    st.divider()
    st.markdown("##### 3. Tabel Pratinjau Parameter ME-48")
    st.dataframe(
        _enrich_me48_preview(df_filtered),
        use_container_width=True,
        hide_index=True,
    )

    raw_cols = [
        c
        for c in ["data_timestamp", "encoded_synop", "encoded_metar"]
        if c in df_filtered.columns
    ]
    if raw_cols:
      with st.expander("📜 Lihat Sandi Mentah (SYNOP & METAR)", expanded=False):
        st.dataframe(
            df_filtered[raw_cols], use_container_width=True, hide_index=True
        )

  # --------------------------------------------------------------------------
  # SUB-TAB 2: LOG TRANSMISI METAR (:00 & :30)
  # --------------------------------------------------------------------------
  with tab_metar:
    st.subheader("📡 Arsip Transmisi Buletin METAR WAGB")
    st.caption(
        "Riwayat seluruh buletin METAR (:00, :30, dan SPECI) yang disiarkan ke"
        " GTS BMKG."
    )

    if st.button(
        "🔄 Sinkronisasi METAR dari Web (stamet-beringin)",
        use_container_width=True,
    ):
      with st.spinner("Mengambil data METAR terkirim dari website..."):
        ok, items, err = fetch_sent_metar_from_web()
        if ok:
          count = 0
          for item in items:
            log_metar_bulletin(
                bulletin_ts=item["bulletin_ts"],
                metar_code=item["sandi"],
                wmo_bulletin=item["raw"],
                sent_status=int(item.get("sent_status", 1)),
                station_icao=item.get("station_icao", "WAGB"),
                source="web",
            )
            count += 1
          st.success(
              f"✅ {count} data METAR berhasil disinkronkan ke database lokal!"
          )
          st.rerun()
        else:
          st.error(f"Gagal mengambil METAR dari website: {err}")

    try:
      with get_db_connection() as conn:
        metar_cols = {
            row[1]
            for row in conn.execute("PRAGMA table_info(metar_logs)").fetchall()
        }
        source_expr = (
            "COALESCE(NULLIF(source, ''), 'local') AS source"
            if "source" in metar_cols
            else "NULL AS source"
        )
        df_metar_logs = pd.read_sql_query(
            f"""SELECT
                    bulletin_timestamp,
                    station_icao,
                    {source_expr},
                    metar_code,
                    CASE WHEN sent_to_gts = 1 THEN '✅ Terkirim (200 OK)' ELSE '❌ Gagal Siar' END AS status_gts,
                    wmo_bulletin,
                    created_at
                FROM metar_logs
                ORDER BY bulletin_timestamp DESC LIMIT 150""",
            conn,
        )
      if not df_metar_logs.empty:
        df_metar_logs["sumber"] = [
            _format_metar_source_label(row["source"], row)
            for _, row in df_metar_logs.iterrows()
        ]

        filter_src = st.radio(
            "Filter Sumber Log",
            ["Semua", "🌐 Web / Sync", "🖥️ Lokal / Inputan"],
            horizontal=True,
            key="metar_src_filter",
        )
        df_metar_view = (
            df_metar_logs
            if filter_src == "Semua"
            else df_metar_logs[df_metar_logs["sumber"] == filter_src]
        )

        col_m1, col_m2, col_m3, col_m4 = st.columns([1.2, 1, 1, 1])
        col_m1.metric("Total Buletin Tercatat", len(df_metar_view))
        col_m2.metric(
            "Dari Web / Sync",
            int((df_metar_logs["sumber"] == "🌐 Web / Sync").sum()),
        )
        col_m3.metric(
            "Dari Lokal / Inputan",
            int((df_metar_logs["sumber"] == "🖥️ Lokal / Inputan").sum()),
        )
        with col_m4:
          st.download_button(
              "📥 Ekspor Log METAR (.csv)",
              df_metar_view.to_csv(index=False).encode("utf-8"),
              f"metar_logs_{today}.csv",
              "text/csv",
              use_container_width=True,
          )

        st.dataframe(
            df_metar_view[[
                "bulletin_timestamp",
                "station_icao",
                "sumber",
                "metar_code",
                "status_gts",
                "created_at",
            ]],
            column_config={
                "bulletin_timestamp": "Waktu Buletin (UTC)",
                "station_icao": "ICAO",
                "sumber": "Sumber",
                "metar_code": "Sandi METAR",
                "status_gts": "Status GTS",
                "created_at": "Waktu Sistem Lokal",
            },
            use_container_width=True,
            hide_index=True,
        )
      else:
        st.info("Belum ada riwayat transmisi buletin METAR tersimpan.")
    except Exception as err:
      st.error(f"Gagal memuat log METAR: {err}")

  # --------------------------------------------------------------------------
  # SUB-TAB 3: ARSIP EVAPORASI PANCI
  # --------------------------------------------------------------------------
  with tab_evap:
    st.subheader("🪣 Arsip Pengukuran Evaporasi Panci Terbuka")
    st.caption(
        "Data histori perhitungan beda tinggi skala (H) dan evaporasi (EV)"
        " tersimpan."
    )
    try:
      with get_db_connection() as conn:
        df_evap_logs = pd.read_sql_query(
            "SELECT * FROM pan_evaporation ORDER BY obs_date DESC", conn
        )
      if not df_evap_logs.empty:
        col_e1, col_e2 = st.columns([3, 1])
        col_e1.metric("Total Hari Tercatat", len(df_evap_logs))
        with col_e2:
          st.write("")
          st.download_button(
              "📥 Unduh CSV Evaporasi",
              df_evap_logs.to_csv(index=False).encode("utf-8"),
              f"arsip_evaporasi_{today}.csv",
              "text/csv",
              use_container_width=True,
          )
        st.dataframe(
            df_evap_logs[[
                "obs_date",
                "scale_1",
                "scale_2",
                "diff_h",
                "rainfall_r",
                "evaporation_ev",
                "created_at",
            ]],
            column_config={
                "obs_date": "Tanggal",
                "scale_1": "Skala 1 (mm)",
                "scale_2": "Skala 2 (mm)",
                "diff_h": "Beda Tinggi H (mm)",
                "rainfall_r": "Curah Hujan R (mm)",
                "evaporation_ev": "Evaporasi EV (mm)",
                "created_at": "Tercatat Pada",
            },
            use_container_width=True,
            hide_index=True,
        )
      else:
        st.info("Belum ada data rekaman evaporasi panci di database.")
    except Exception as err:
      st.error(f"Gagal memuat arsip evaporasi: {err}")

  # --------------------------------------------------------------------------
  # SUB-TAB 4: FKLIM 71 & SANDI CLIMAT (FM 71)
  # --------------------------------------------------------------------------
  with tab_fklim:
    st.subheader("📑 Rekapitulasi Fklim 71 & Buletin Sandi CLIMAT (FM 71)")
    st.caption(
        "Rekapitulasi bulanan resmi standar BMKG Fklim 71 dan generator sandi"
        " CLIMAT (FM 71)."
    )

    col_fk1, col_fk2, col_fk3 = st.columns([1, 1, 1])
    with col_fk1:
      fk_year = st.number_input(
          "Tahun Laporan",
          min_value=2020,
          max_value=2030,
          value=today.year,
          key="fk_yr",
      )
    with col_fk2:
      fk_month = st.selectbox(
          "Bulan Laporan",
          range(1, 13),
          index=today.month - 1,
          format_func=lambda m: datetime(2000, m, 1).strftime("%B"),
          key="fk_mo",
      )
    with col_fk3:
      st.write("")
      st.write("")
      btn_fk = st.button(
          "📊 Generate Fklim 71 & CLIMAT",
          type="primary",
          use_container_width=True,
      )

    if btn_fk:
      df_fklim_res = generate_fklim71(fk_year, fk_month)
      if not df_fklim_res.empty:
        st.markdown("#### Tabel Raw CSV Fklim 71")
        st.dataframe(df_fklim_res, use_container_width=True)
        st.download_button(
            "📥 Unduh Raw CSV Fklim 71",
            df_fklim_res.to_csv(index=True).encode("utf-8"),
            f"fklim71_{fk_year}_{fk_month:02d}.csv",
            "text/csv",
        )

        climat_txt = generate_climat_from_fklim(
            df_fklim_res, fk_year, fk_month, station_wmo="96655"
        )
        st.markdown("#### 📡 Buletin Resmi CLIMAT (FM 71)")
        st.code(climat_txt, language="text")
        st.download_button(
            "📥 Unduh Teks Sandi CLIMAT (.txt)",
            climat_txt,
            f"CLIMAT_{fk_year}_{fk_month:02d}_96655.txt",
            "text/plain",
        )
      else:
        st.warning(
            f"Tidak ada data observasi pada periode {fk_year}-{fk_month:02d}."
        )

  # --------------------------------------------------------------------------
  # SUB-TAB 5: ANALISIS LANJUTAN (ACS & LAPORAN SINOPTIK)
  # --------------------------------------------------------------------------
  with tab_reports:
    st.subheader("📊 Analisis Klimatologi & Pelaporan Sinoptik Bulanan")

    opt_rep = st.radio(
        "Pilih Modul Laporan",
        [
            "Aerodrome Climatological Summary (ACS - ICAO)",
            "Laporan Sinoptik Bulanan (ME-48 / F-Met)",
        ],
        horizontal=True,
    )

    if opt_rep == "Aerodrome Climatological Summary (ACS - ICAO)":
      st.caption(
          "Menghasilkan ringkasan klimatologi penerbangan ICAO murni dari"
          " riwayat sandi METAR."
      )
      c_a1, c_a2, c_a3 = st.columns([1, 1, 1])
      with c_a1:
        sel_year = st.number_input(
            "Tahun",
            min_value=2020,
            max_value=2030,
            value=today.year,
            key="acs_yr",
        )
      with c_a2:
        sel_month = st.selectbox(
            "Bulan",
            range(1, 13),
            index=today.month - 1,
            format_func=lambda m: datetime(2000, m, 1).strftime("%B"),
            key="acs_mo",
        )
      with c_a3:
        st.write("")
        st.write("")
        btn_acs = st.button("📊 Hitung ACS Bulanan", use_container_width=True)

      if btn_acs:
        gen = ACSGenerator()
        df_parsed = gen.fetch_monthly_metars(sel_year, sel_month)
        if df_parsed.empty:
          st.warning(
              f"Tidak ada data METAR pada periode {sel_year}-{sel_month:02d}."
          )
        else:
          st.success(f"Berhasil menganalisis {len(df_parsed)} buletin METAR!")
          tab_w, tab_vc, tab_diurn, tab_phenom = st.tabs([
              "💨 Distribusi Angin",
              "👁️ Visibility & Ceiling",
              "🌡️ Suhu & QNH",
              "⛈️ Fenomena Cuaca",
          ])
          with tab_w:
            st.dataframe(
                gen.table_wind_distribution(df_parsed), use_container_width=True
            )
          with tab_vc:
            st.dataframe(
                gen.table_vis_ceiling(df_parsed), use_container_width=True
            )
          with tab_diurn:
            st.dataframe(
                gen.table_diurnal_stats(df_parsed), use_container_width=True
            )
          with tab_phenom:
            st.dataframe(
                gen.table_weather_phenomena(df_parsed), use_container_width=True
            )

    else:
      st.caption(
          "Rekapitulasi resmi iklim dan sinoptik stasiun WAGB (Suhu Tx/Tn,"
          " Hujan, Barometer, dan Angin)."
      )
      c_r1, c_r2, c_r3 = st.columns([1, 1, 1])
      with c_r1:
        rep_year = st.number_input(
            "Tahun",
            min_value=2020,
            max_value=2030,
            value=today.year,
            key="syn_yr",
        )
      with c_r2:
        rep_month = st.selectbox(
            "Bulan",
            range(1, 13),
            index=today.month - 1,
            format_func=lambda m: datetime(2000, m, 1).strftime("%B"),
            key="syn_mo",
        )
      with c_r3:
        st.write("")
        st.write("")
        if st.button("📊 Susun Laporan Sinoptik", use_container_width=True):
          st.session_state["show_synop_report"] = True

      if st.session_state.get("show_synop_report", False):
        reporter = SynopMonthlyReport()
        raw_df = reporter.fetch_monthly_data(rep_year, rep_month)
        if raw_df.empty:
          st.warning(
              f"Belum ada data ME-48 pada periode {rep_year}-{rep_month:02d}."
          )
        else:
          daily_df = reporter.build_daily_summary(raw_df)
          extremes_df = reporter.build_monthly_extremes(daily_df, raw_df)
          st.success(f"Berhasil merangkum {len(raw_df)} observasi sinoptik!")

          if st.button(
              "💾 Ekspor Paket Laporan (Excel & 4 Grafik PNG 300 DPI)"
          ):
            with st.spinner("Merender berkas Excel & Grafik..."):
              generate_synoptic_monthly_package(rep_year, rep_month)
            st.success(
                "✅ File Excel & Gambar tersimpan di folder `reports/synoptic/`."
            )

          tab_tab, tab_g1, tab_g2, tab_g3 = st.tabs([
              "📋 Tabel Rekapitulasi",
              "📈 Suhu & Curah Hujan",
              "🧭 Barometer QFF/QFE & RH",
              "💨 Mawar Angin Sinoptik",
          ])
          with tab_tab:
            col_t1, col_t2 = st.columns([1, 2])
            with col_t1:
              st.markdown("**Ringkasan Iklim & Ekstrem Bulanan**")
              st.dataframe(
                  extremes_df, use_container_width=True, hide_index=True
              )
            with col_t2:
              st.markdown("**Tabel Observasi Harian Sinoptik (ME-48)**")
              st.dataframe(daily_df, use_container_width=True, hide_index=True)
          with tab_g1:
            st.pyplot(plot_temperature_and_rain(daily_df, rep_year, rep_month))
          with tab_g2:
            st.pyplot(plot_pressure_trend(daily_df, rep_year, rep_month))
            st.pyplot(plot_rh_and_clouds(daily_df, raw_df, rep_year, rep_month))
          with tab_g3:
            st.pyplot(plot_synoptic_wind_rose(raw_df, rep_year, rep_month))