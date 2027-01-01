"""tab_evaporation.py
Modul antarmuka Tab 3: Helper Pengukuran Panci Evaporasi Terbuka.
"""

from datetime import datetime
import numpy as np
import pandas as pd
import streamlit as st

from data_manager import compute_pan_evaporation
from db import save_pan_evaporation_record


def render_tab_evaporation():
  """Merender editor bulanan evaporasi panci, simpan ke SQLite, dan ekspor CSV."""
  st.subheader("🪣 Helper Pengukuran Panci Evaporasi")
  st.caption(
      "Perhitungan Beda Tinggi (H) dan Evaporasi Harian (E = H + R <= 7.0)"
      " dengan Penyimpanan SQLite"
  )

  today_dt = datetime.now()
  c_ev1, c_ev2, c_ev3 = st.columns(3)
  with c_ev1:
    ev_year = st.number_input(
        "Tahun", min_value=2020, max_value=2030, value=today_dt.year, key="ev_thn"
    )
  with c_ev2:
    ev_month = st.selectbox(
        "Bulan",
        range(1, 13),
        index=today_dt.month - 1,
        format_func=lambda m: datetime(2000, m, 1).strftime("%B"),
        key="ev_bln",
    )
  with c_ev3:
    ev_init_s2 = st.number_input(
        "Skala 2 Akhir Bulan Lalu", value=20.0, step=0.1, format="%.1f"
    )

  days_in_month = pd.Period(f"{ev_year}-{ev_month}").days_in_month
  default_ev_df = pd.DataFrame({
      "TGL": range(1, days_in_month + 1),
      "scale_1": [np.nan] * days_in_month,
      "scale_2": [20.0] * days_in_month,
      "rainfall_r": [0.0] * days_in_month,
  })

  edited_ev_df = st.data_editor(
      default_ev_df,
      column_config={
          "TGL": st.column_config.NumberColumn("TGL", disabled=True),
          "scale_1": st.column_config.NumberColumn(
              "Skala 1 (Isikan)", step=0.1, format="%.1f"
          ),
          "scale_2": st.column_config.NumberColumn(
              "Skala 2 (Ganti Air)", step=0.1, format="%.1f"
          ),
          "rainfall_r": st.column_config.NumberColumn(
              "Hujan R (mm)", step=0.1, format="%.1f"
          ),
      },
      hide_index=True,
      use_container_width=True,
  )

  if st.button(
      "Hitung & Simpan Evaporasi ke Database",
      type="primary",
      use_container_width=True,
  ):
    ev_res = compute_pan_evaporation(
        edited_ev_df, prev_month_last_scale2=ev_init_s2
    )

    saved_count = 0
    for _, row in ev_res.iterrows():
      if pd.notnull(row["scale_1"]) or pd.notnull(row["evaporation_ev"]):
        date_str = f"{ev_year}-{ev_month:02d}-{int(row['TGL']):02d}"
        save_pan_evaporation_record(
            obs_date=date_str,
            scale_1=(
                float(row["scale_1"]) if pd.notnull(row["scale_1"]) else None
            ),
            scale_2=(
                float(row["scale_2"]) if pd.notnull(row["scale_2"]) else 20.0
            ),
            diff_h=float(row["diff_h"]) if pd.notnull(row["diff_h"]) else None,
            rainfall_r=(
                float(row["rainfall_r"])
                if pd.notnull(row["rainfall_r"])
                else 0.0
            ),
            evaporation_ev=(
                float(row["evaporation_ev"])
                if pd.notnull(row["evaporation_ev"])
                else None
            ),
        )
        saved_count += 1

    st.success(
        f"✅ Perhitungan selesai & {saved_count} rekaman tersimpan di tabel"
        " `pan_evaporation`!"
    )
    st.dataframe(
        ev_res[[
            "TGL",
            "scale_1",
            "scale_2",
            "diff_h",
            "rainfall_r",
            "evaporation_ev",
        ]],
        column_config={
            "diff_h": st.column_config.NumberColumn(
                "H (Beda Tinggi)", format="%.1f"
            ),
            "evaporation_ev": st.column_config.NumberColumn(
                "EV (E=H+R)", format="%.1f"
            ),
        },
        use_container_width=True,
    )
    st.download_button(
        "📥 Unduh CSV Evaporasi",
        ev_res.to_csv(index=False).encode("utf-8"),
        f"evaporasi_{ev_year}_{ev_month:02d}.csv",
        "text/csv",
    )