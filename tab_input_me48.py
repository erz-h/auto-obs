"""tab_input_me48.py
Modul antarmuka Tab 1: Input Manual ME-48 / SYNOP, Tarik Data dari BMKGSoft,
Generate Sandi SYNOP & METAR, Broadcast GTS, dan Simpan ke SQLite/BMKGSoft.
"""

from datetime import datetime, timezone
import json
import streamlit as st

from api_client import (
    STATION_ID,
    broadcast_to_gts,
    fetch_observation_entry,
    fetch_preview_calculations,
    submit_observation_entry,
)
from db import log_metar_bulletin, save_local_observation
from dict import (
    CLOUD_COVER_OKTAS,
    CLOUD_DIRECTION,
    CLOUD_ELEVATION_ANGLE_EC,
    CLOUD_HIGH_TYPE_CH,
    CLOUD_LOW_TYPE_CL,
    CLOUD_MED_TYPE_CM,
    CLOUD_TRUE_DIRECTION_DA,
    HIGH_CLOUD_GENUS,
    LAYER_OKTAS,
    LOW_CLOUD_GENUS,
    MED_CLOUD_GENUS,
    PAST_WEATHER_W,
    PRESENT_WEATHER_WW,
)
from metar import (
    build_cloud_layers_from_payload,
    convert_synop_to_metar_peraturan,
    get_safe_metar_iso_timestamp,
)
from weather_utils import (
    apply_sky_condition_rules,
    compute_psychrometric_rh,
    derive_dew_point,
    normalize_visibility_meters,
    parse_metar_cloud_layers,
)

OBSERVER_ROSTER = {
    "Adrian Renaldi R": 6480,
    "Arief Fansius": 6479,
    "Ayu Vista": 2276,
    "Destion Fajar P.": 5881,
    "Dhimaz Bhaskara": 2273,
    "Emir Hazam FH": 5882,
    "Ivan Auyudy": 531,
    "Martua V. Putra": 5880,
    "Nelly Handayani": 2278,
    "Qomar Maulidi": 528,
    "Reni Susilowati": 532,
    "Renysa Lidiano": 2274,
    "Rovin Mahardika": 5883,
    "Sulia Mulia": 524,
    "Sunardi": 513,
}

CLOUD_STR_FIELDS = [
    "cloud_cover_oktas_m",
    "cloud_low_type_cl",
    "cloud_low_cover_oktas",
    "cloud_low_type_1",
    "cloud_low_type_2",
    "cloud_low_type_3",
    "cloud_low_cover_1",
    "cloud_low_cover_2",
    "cloud_low_cover_3",
    "cloud_med_type_cm",
    "cloud_med_cover_oktas",
    "cloud_med_type_1",
    "cloud_med_type_2",
    "cloud_med_cover_1",
    "cloud_med_cover_2",
    "cloud_high_type_ch",
    "cloud_high_cover_oktas",
    "cloud_high_type_1",
    "cloud_high_type_2",
    "cloud_high_cover_1",
    "cloud_high_cover_2",
]


# ==============================================================================
# HELPER KONVERSI & MAPPING DATA
# ==============================================================================
def _to_float(v):
  return float(v) if v is not None and str(v).strip() != "" else None


def _to_int(v):
  return int(float(v)) if v is not None and str(v).strip() != "" else None


def _to_str_or_empty(v):
  return "" if v is None else str(v).strip()


def _match_option(v, opts_dict):
  """Mencocokkan nilai dari API (str/int) dengan tipe key di dict.py."""
  if v is None or str(v).strip() == "":
    return None
  if v in opts_dict:
    return v
  s = str(v).strip()
  if s in opts_dict:
    return s
  try:
    i = int(float(s))
    if i in opts_dict:
      return i
  except (ValueError, TypeError):
    pass
  return None


def _populate_form_from_bmkg(entry: dict, full_data: dict):
  """Mengisi seluruh st.session_state widget input dari manual_entry API."""
  # Section 2: Angin, Cuaca, Tekanan & Suhu
  st.session_state["wind_indicator_iw"] = _to_int(entry.get("wind_indicator_iw"))
  st.session_state["wind_dir_deg_dd"] = _to_int(entry.get("wind_dir_deg_dd"))
  st.session_state["wind_speed_ff"] = _to_int(entry.get("wind_speed_ff"))
  st.session_state["visibility_vv"] = _to_float(entry.get("visibility_vv"))
  st.session_state["present_weather_ww"] = _match_option(
      entry.get("present_weather_ww"), PRESENT_WEATHER_WW
  )
  st.session_state["past_weather_w1"] = _match_option(
      entry.get("past_weather_w1"), PAST_WEATHER_W
  )
  st.session_state["past_weather_w2"] = _match_option(
      entry.get("past_weather_w2"), PAST_WEATHER_W
  )
  st.session_state["pressure_qff_mb_derived"] = _to_float(
      entry.get("pressure_qff_mb_derived")
  )
  st.session_state["pressure_qfe_mb_derived"] = _to_float(
      entry.get("pressure_qfe_mb_derived")
  )
  st.session_state["temp_drybulb_c_tttttt"] = _to_float(
      entry.get("temp_drybulb_c_tttttt")
  )
  st.session_state["temp_wetbulb_c"] = _to_float(entry.get("temp_wetbulb_c"))
  st.session_state["temp_max_c_txtxtx"] = _to_float(entry.get("temp_max_c_txtxtx"))
  st.session_state["temp_min_c_tntntn"] = _to_float(entry.get("temp_min_c_tntntn"))

  # Section 3: Awan & Hujan
  st.session_state["cloud_cover_oktas_m"] = _match_option(
      entry.get("cloud_cover_oktas_m"), CLOUD_COVER_OKTAS
  )
  st.session_state["rainfall_last_mm"] = _to_float(entry.get("rainfall_last_mm"))
  st.session_state["cloud_vertical_vis"] = _to_int(
      entry.get("cloud_vertical_vis")
  )

  # Awan Rendah (CL)
  st.session_state["cloud_low_type_cl"] = _match_option(
      entry.get("cloud_low_type_cl"), CLOUD_LOW_TYPE_CL
  )
  st.session_state["cloud_low_cover_oktas"] = _match_option(
      entry.get("cloud_low_cover_oktas"), LAYER_OKTAS
  )
  st.session_state["cloud_low_type_1"] = _match_option(
      entry.get("cloud_low_type_1"), LOW_CLOUD_GENUS
  )
  st.session_state["cloud_low_cover_1"] = _match_option(
      entry.get("cloud_low_cover_1"), LAYER_OKTAS
  )
  st.session_state["cloud_low_base_1"] = _to_int(entry.get("cloud_low_base_1"))
  st.session_state["cloud_low_peak_1"] = _to_int(entry.get("cloud_low_peak_1"))
  st.session_state["cloud_low_dir_1"] = _match_option(
      entry.get("cloud_low_dir_1"), CLOUD_DIRECTION
  )
  st.session_state["cloud_elevation_angle_ec_1"] = _match_option(
      entry.get("cloud_elevation_angle_ec_1"), CLOUD_ELEVATION_ANGLE_EC
  )
  st.session_state["cloud_low_dir_true_da_1"] = _match_option(
      entry.get("cloud_low_dir_true_da_1"), CLOUD_TRUE_DIRECTION_DA
  )

  st.session_state["cloud_low_type_2"] = _match_option(
      entry.get("cloud_low_type_2"), LOW_CLOUD_GENUS
  )
  st.session_state["cloud_low_cover_2"] = _match_option(
      entry.get("cloud_low_cover_2"), LAYER_OKTAS
  )
  st.session_state["cloud_low_base_2"] = _to_int(entry.get("cloud_low_base_2"))
  st.session_state["cloud_low_peak_2"] = _to_int(entry.get("cloud_low_peak_2"))
  st.session_state["cloud_low_dir_2"] = _match_option(
      entry.get("cloud_low_dir_2"), CLOUD_DIRECTION
  )
  st.session_state["cloud_elevation_angle_ec_2"] = _match_option(
      entry.get("cloud_elevation_angle_ec_2"), CLOUD_ELEVATION_ANGLE_EC
  )
  st.session_state["cloud_low_dir_true_da_2"] = _match_option(
      entry.get("cloud_low_dir_true_da_2"), CLOUD_TRUE_DIRECTION_DA
  )

  st.session_state["cloud_low_type_3"] = _match_option(
      entry.get("cloud_low_type_3"), LOW_CLOUD_GENUS
  )
  st.session_state["cloud_low_cover_3"] = _match_option(
      entry.get("cloud_low_cover_3"), LAYER_OKTAS
  )
  st.session_state["cloud_low_base_3"] = _to_int(entry.get("cloud_low_base_3"))
  st.session_state["cloud_low_dir_3"] = _match_option(
      entry.get("cloud_low_dir_3"), CLOUD_DIRECTION
  )

  # Awan Menengah (CM)
  st.session_state["cloud_med_type_cm"] = _match_option(
      entry.get("cloud_med_type_cm"), CLOUD_MED_TYPE_CM
  )
  st.session_state["cloud_med_cover_oktas"] = _match_option(
      entry.get("cloud_med_cover_oktas"), LAYER_OKTAS
  )
  st.session_state["cloud_med_type_1"] = _match_option(
      entry.get("cloud_med_type_1"), MED_CLOUD_GENUS
  )
  st.session_state["cloud_med_cover_1"] = _match_option(
      entry.get("cloud_med_cover_1"), LAYER_OKTAS
  )
  st.session_state["cloud_med_base_1"] = _to_int(entry.get("cloud_med_base_1"))
  st.session_state["cloud_med_dir_1"] = _match_option(
      entry.get("cloud_med_dir_1"), CLOUD_DIRECTION
  )
  st.session_state["cloud_med_type_2"] = _match_option(
      entry.get("cloud_med_type_2"), MED_CLOUD_GENUS
  )
  st.session_state["cloud_med_cover_2"] = _match_option(
      entry.get("cloud_med_cover_2"), LAYER_OKTAS
  )
  st.session_state["cloud_med_base_2"] = _to_int(entry.get("cloud_med_base_2"))
  st.session_state["cloud_med_dir_2"] = _match_option(
      entry.get("cloud_med_dir_2"), CLOUD_DIRECTION
  )

  # Awan Tinggi (CH)
  st.session_state["cloud_high_type_ch"] = _match_option(
      entry.get("cloud_high_type_ch"), CLOUD_HIGH_TYPE_CH
  )
  st.session_state["cloud_high_cover_oktas"] = _match_option(
      entry.get("cloud_high_cover_oktas"), LAYER_OKTAS
  )
  st.session_state["cloud_high_type_1"] = _match_option(
      entry.get("cloud_high_type_1"), HIGH_CLOUD_GENUS
  )
  st.session_state["cloud_high_cover_1"] = _match_option(
      entry.get("cloud_high_cover_1"), LAYER_OKTAS
  )
  st.session_state["cloud_high_base_1"] = _to_int(entry.get("cloud_high_base_1"))
  st.session_state["cloud_high_dir_1"] = _match_option(
      entry.get("cloud_high_dir_1"), CLOUD_DIRECTION
  )
  st.session_state["cloud_high_type_2"] = _match_option(
      entry.get("cloud_high_type_2"), HIGH_CLOUD_GENUS
  )
  st.session_state["cloud_high_cover_2"] = _match_option(
      entry.get("cloud_high_cover_2"), LAYER_OKTAS
  )
  st.session_state["cloud_high_base_2"] = _to_int(entry.get("cloud_high_base_2"))
  st.session_state["cloud_high_dir_2"] = _match_option(
      entry.get("cloud_high_dir_2"), CLOUD_DIRECTION
  )

  # Section 4: Penguapan, Matahari & Tanah
  st.session_state["evaporation_24hours_mm_eee"] = _to_float(
      entry.get("evaporation_24hours_mm_eee")
  )
  st.session_state["evaporation_eq_indicator_ie"] = _to_int(
      entry.get("evaporation_eq_indicator_ie")
  )
  st.session_state["solar_rad_24h_jcm2_f24"] = _to_float(
      entry.get("solar_rad_24h_jcm2_f24")
  )
  st.session_state["sunshine_h_sss"] = _to_float(entry.get("sunshine_h_sss"))
  st.session_state["land_cond"] = _to_int(entry.get("land_cond"))
  st.session_state["land_note"] = entry.get("land_note") or ""
  st.session_state["gts_synop_text"] = full_data.get("encoded_synop", "")


# ==============================================================================
# MAIN RENDER FUNCTION
# ==============================================================================
def render_tab_input(req_headers: dict):
  """Merender seluruh antarmuka Tab 1: Input Manual (ME-48 / SYNOP)."""
  # --- SECTION 1: METADATA (DI LUAR st.form) ---
  st.subheader("1. Date, Time & Observer (UTC)")
  col_t1, col_t2, col_t3, col_t4 = st.columns([1, 1, 1.2, 1])
  with col_t1:
    obs_date = st.date_input(
        "Tanggal Pengamatan", value=datetime.now(timezone.utc).date()
    )
  with col_t2:
    utc_hours = [f"{h:02d}:00" for h in range(24)]
    obs_hour = st.selectbox(
        "Jam Pengamatan (UTC)",
        options=utc_hours,
        index=datetime.now(timezone.utc).hour,
    )
  with col_t3:
    selected_observer = st.selectbox(
        "Pengamat", options=list(OBSERVER_ROSTER.keys())
    )
  with col_t4:
    st.write("")
    if st.button("🔄 Tarik Data dari BMKGSoft", use_container_width=True):
      iso_timestamp = f"{obs_date.strftime('%Y-%m-%d')}T{obs_hour}:00Z"
      data, status, err = fetch_observation_entry(iso_timestamp, req_headers)
      if data:
        _populate_form_from_bmkg(data["manual_entry"], data)
        st.success(f"Data {iso_timestamp} berhasil ditarik dari BMKGSoft!")
        st.rerun()
      else:
        st.warning(f"Gagal menarik data ({status}): {err}")

  # --- SECTION 2 DST (DI DALAM st.form) ---
  with st.form("form_input_me48", border=False):
    st.subheader("2. Angin, Cuaca, Tekanan & Suhu")
    col_angin, col_cuaca, col_tekanan, col_suhu = st.columns(4)

    with col_angin:
      st.markdown("`ANGIN`")
      wind_indicator_iw = st.selectbox(
          "Pengenal Data Angin (iw)",
          options=[4, 1, 0, 3],
          index=0,
          key="wind_indicator_iw",
      )
      wind_dir = st.number_input(
          "Arah Angin (derajat)",
          min_value=0,
          max_value=360,
          value=None,
          step=1,
          format="%d",
          key="wind_dir_deg_dd",
      )
      wind_speed = st.number_input(
          "Kecepatan Angin (knot)",
          min_value=0,
          value=None,
          step=1,
          format="%d",
          key="wind_speed_ff",
      )
      visibility = st.number_input(
          "Jarak Pandang Mendatar (km)",
          min_value=0.0,
          value=None,
          format="%.1f",
          key="visibility_vv",
      )

    with col_cuaca:
      st.markdown("`CUACA`")
      st.text_input("Pengenal Cuaca (ix)", value="(Otomatis)", disabled=True)
      ww = st.selectbox(
          "Cuaca Saat Pengamatan (ww)",
          options=list(PRESENT_WEATHER_WW.keys()),
          format_func=lambda x: PRESENT_WEATHER_WW.get(x, ""),
          key="present_weather_ww",
      )
      w1 = st.selectbox(
          "Cuaca Yang Lalu 1 (W1)",
          options=list(PAST_WEATHER_W.keys()),
          format_func=lambda x: PAST_WEATHER_W.get(x, ""),
          index=0,
          help="Fenomena cuaca paling signifikan (W1 ≥ W2)",
          key="past_weather_w1",
      )
      w2 = st.selectbox(
          "Cuaca Yang Lalu 2 (W2)",
          options=list(PAST_WEATHER_W.keys()),
          format_func=lambda x: PAST_WEATHER_W.get(x, ""),
          index=0,
          key="past_weather_w2",
      )

    with col_tekanan:
      st.markdown("`TEKANAN`")
      st.caption("🔵 Barometer Digital")
      qff = st.number_input(
          "Tekanan QFF (mb)",
          value=None,
          format="%.1f",
          key="pressure_qff_mb_derived",
      )
      qfe = st.number_input(
          "Tekanan QFE (mb)",
          value=None,
          format="%.1f",
          key="pressure_qfe_mb_derived",
      )

    with col_suhu:
      st.markdown("`SUHU`")
      temp_dry = st.number_input(
          "Suhu Bola Kering (°C)",
          value=None,
          format="%.1f",
          key="temp_drybulb_c_tttttt",
      )
      temp_wet = st.number_input(
          "Suhu Bola Basah (°C)",
          value=None,
          format="%.1f",
          key="temp_wetbulb_c",
      )
      temp_max = st.number_input(
          "Suhu Maksimum (°C)",
          value=None,
          format="%.1f",
          placeholder="Opsional",
          key="temp_max_c_txtxtx",
      )
      temp_min = st.number_input(
          "Suhu Minimum (°C)",
          value=None,
          format="%.1f",
          placeholder="Opsional",
          key="temp_min_c_tntntn",
      )

    # --- SECTION 3: CLOUDS & PRECIPITATION ---
    st.subheader("3. Weather & Detailed Cloud Observation")
    col_top1, col_top2, col_top3 = st.columns(3)
    with col_top1:
      cloud_cover_oktas_m = st.selectbox(
          "Tutupan Awan Total (oktas)",
          options=list(CLOUD_COVER_OKTAS.keys()),
          format_func=lambda x: CLOUD_COVER_OKTAS.get(x, ""),
          key="cloud_cover_oktas_m",
      )
    with col_top2:
      rainfall_last_mm = st.number_input(
          "Curah Hujan (mm)",
          min_value=0.0,
          value=None,
          step=0.1,
          format="%.1f",
          key="rainfall_last_mm",
      )
    with col_top3:
      cloud_vertical_vis = st.number_input(
          "Jarak Pandang Vertikal (m)",
          min_value=0,
          value=None,
          step=1,
          format="%d",
          key="cloud_vertical_vis",
      )

    st.markdown("---")
    col_low, col_med, col_high = st.columns(3)

    with col_low:
      st.markdown("### ☁️ AWAN RENDAH")
      cloud_low_type_cl = st.selectbox(
          "CL",
          options=list(CLOUD_LOW_TYPE_CL.keys()),
          format_func=lambda x: CLOUD_LOW_TYPE_CL.get(x, ""),
          key="cloud_low_type_cl",
      )
      cloud_low_cover_oktas = st.selectbox(
          "NCL",
          options=list(LAYER_OKTAS.keys()),
          format_func=lambda x: LAYER_OKTAS.get(x, ""),
          key="cloud_low_cover_oktas",
      )
      st.caption("Layer 1 (Utama)")
      cloud_low_type_1 = st.selectbox(
          "Jenis CL (1)",
          options=list(LOW_CLOUD_GENUS.keys()),
          format_func=lambda x: LOW_CLOUD_GENUS.get(x, ""),
          key="cloud_low_type_1",
      )
      cloud_low_cover_1 = st.selectbox(
          "Jumlah CL (1)",
          options=list(LAYER_OKTAS.keys()),
          format_func=lambda x: LAYER_OKTAS.get(x, ""),
          key="cloud_low_cover_1",
      )
      cloud_low_base_1 = st.number_input(
          "Tinggi Dasar CL (m) 1",
          min_value=0,
          value=None,
          step=1,
          format="%d",
          key="cloud_low_base_1",
      )
      cloud_low_peak_1 = st.number_input(
          "Tinggi Puncak CL (m) 1",
          min_value=0,
          value=None,
          step=1,
          format="%d",
          key="cloud_low_peak_1",
      )
      cloud_low_dir_1 = st.selectbox(
          "Arah Gerak CL (1)",
          options=list(CLOUD_DIRECTION.keys()),
          format_func=lambda x: CLOUD_DIRECTION.get(x, ""),
          key="cloud_low_dir_1",
      )
      cloud_elevation_angle_ec_1 = st.selectbox(
          "Sudut Elevasi 1",
          options=list(CLOUD_ELEVATION_ANGLE_EC.keys()),
          format_func=lambda x: CLOUD_ELEVATION_ANGLE_EC.get(x, ""),
          key="cloud_elevation_angle_ec_1",
      )
      cloud_low_dir_true_da_1 = st.selectbox(
          "Arah Sebenarnya 1",
          options=list(CLOUD_TRUE_DIRECTION_DA.keys()),
          format_func=lambda x: CLOUD_TRUE_DIRECTION_DA.get(x, ""),
          key="cloud_low_dir_true_da_1",
      )

      with st.expander("➕ Tambah Layer CL (2)"):
        cloud_low_type_2 = st.selectbox(
            "Jenis CL (2)",
            options=list(LOW_CLOUD_GENUS.keys()),
            format_func=lambda x: LOW_CLOUD_GENUS.get(x, ""),
            key="cloud_low_type_2",
        )
        cloud_low_cover_2 = st.selectbox(
            "Jumlah CL (2)",
            options=list(LAYER_OKTAS.keys()),
            format_func=lambda x: LAYER_OKTAS.get(x, ""),
            key="cloud_low_cover_2",
        )
        cloud_low_base_2 = st.number_input(
            "Tinggi Dasar (m) 2",
            min_value=0,
            value=None,
            step=1,
            format="%d",
            key="cloud_low_base_2",
        )
        cloud_low_peak_2 = st.number_input(
            "Tinggi Puncak (m) 2",
            min_value=0,
            value=None,
            step=1,
            format="%d",
            key="cloud_low_peak_2",
        )
        cloud_low_dir_2 = st.selectbox(
            "Arah Gerak (2)",
            options=list(CLOUD_DIRECTION.keys()),
            format_func=lambda x: CLOUD_DIRECTION.get(x, ""),
            key="cloud_low_dir_2",
        )
        cloud_elevation_angle_ec_2 = st.selectbox(
            "Sudut Elevasi 2",
            options=list(CLOUD_ELEVATION_ANGLE_EC.keys()),
            format_func=lambda x: CLOUD_ELEVATION_ANGLE_EC.get(x, ""),
            key="cloud_elevation_angle_ec_2",
        )
        cloud_low_dir_true_da_2 = st.selectbox(
            "Arah Sebenarnya 2",
            options=list(CLOUD_TRUE_DIRECTION_DA.keys()),
            format_func=lambda x: CLOUD_TRUE_DIRECTION_DA.get(x, ""),
            key="cloud_low_dir_true_da_2",
        )

        with st.expander("➕ Tambah Layer CL (3)"):
          cloud_low_type_3 = st.selectbox(
              "Jenis CL (3)",
              options=list(LOW_CLOUD_GENUS.keys()),
              format_func=lambda x: LOW_CLOUD_GENUS.get(x, ""),
              key="cloud_low_type_3",
          )
          cloud_low_cover_3 = st.selectbox(
              "Jumlah CL (3)",
              options=list(LAYER_OKTAS.keys()),
              format_func=lambda x: LAYER_OKTAS.get(x, ""),
              key="cloud_low_cover_3",
          )
          cloud_low_base_3 = st.number_input(
              "Tinggi Dasar (m) 3",
              min_value=0,
              value=None,
              step=1,
              format="%d",
              key="cloud_low_base_3",
          )
          cloud_low_dir_3 = st.selectbox(
              "Arah Gerak (3)",
              options=list(CLOUD_DIRECTION.keys()),
              format_func=lambda x: CLOUD_DIRECTION.get(x, ""),
              key="cloud_low_dir_3",
          )

    with col_med:
      st.markdown("### ☁️ AWAN MENENGAH")
      cloud_med_type_cm = st.selectbox(
          "CM",
          options=list(CLOUD_MED_TYPE_CM.keys()),
          format_func=lambda x: CLOUD_MED_TYPE_CM.get(x, ""),
          key="cloud_med_type_cm",
      )
      cloud_med_cover_oktas = st.selectbox(
          "NCM",
          options=list(LAYER_OKTAS.keys()),
          format_func=lambda x: LAYER_OKTAS.get(x, ""),
          key="cloud_med_cover_oktas",
      )
      st.caption("Layer 1 (Utama)")
      cloud_med_type_1 = st.selectbox(
          "Jenis CM (1)",
          options=list(MED_CLOUD_GENUS.keys()),
          format_func=lambda x: MED_CLOUD_GENUS.get(x, ""),
          key="cloud_med_type_1",
      )
      cloud_med_cover_1 = st.selectbox(
          "Jumlah CM (1)",
          options=list(LAYER_OKTAS.keys()),
          format_func=lambda x: LAYER_OKTAS.get(x, ""),
          key="cloud_med_cover_1",
      )
      cloud_med_base_1 = st.number_input(
          "Tinggi Dasar CM (m) 1",
          min_value=0,
          value=None,
          step=1,
          format="%d",
          key="cloud_med_base_1",
      )
      cloud_med_dir_1 = st.selectbox(
          "Arah Gerak CM (1)",
          options=list(CLOUD_DIRECTION.keys()),
          format_func=lambda x: CLOUD_DIRECTION.get(x, ""),
          key="cloud_med_dir_1",
      )

      with st.expander("➕ Tambah Layer CM (2)"):
        cloud_med_type_2 = st.selectbox(
            "Jenis CM (2)",
            options=list(MED_CLOUD_GENUS.keys()),
            format_func=lambda x: MED_CLOUD_GENUS.get(x, ""),
            key="cloud_med_type_2",
        )
        cloud_med_cover_2 = st.selectbox(
            "Jumlah CM (2)",
            options=list(LAYER_OKTAS.keys()),
            format_func=lambda x: LAYER_OKTAS.get(x, ""),
            key="cloud_med_cover_2",
        )
        cloud_med_base_2 = st.number_input(
            "Tinggi Dasar CM (m) 2",
            min_value=0,
            value=None,
            step=1,
            format="%d",
            key="cloud_med_base_2",
        )
        cloud_med_dir_2 = st.selectbox(
            "Arah Gerak CM (2)",
            options=list(CLOUD_DIRECTION.keys()),
            format_func=lambda x: CLOUD_DIRECTION.get(x, ""),
            key="cloud_med_dir_2",
        )

    with col_high:
      st.markdown("### ☁️ AWAN TINGGI")
      cloud_high_type_ch = st.selectbox(
          "CH",
          options=list(CLOUD_HIGH_TYPE_CH.keys()),
          format_func=lambda x: CLOUD_HIGH_TYPE_CH.get(x, ""),
          key="cloud_high_type_ch",
      )
      cloud_high_cover_oktas = st.selectbox(
          "NCH",
          options=list(LAYER_OKTAS.keys()),
          format_func=lambda x: LAYER_OKTAS.get(x, ""),
          key="cloud_high_cover_oktas",
      )
      st.caption("Layer 1 (Utama)")
      cloud_high_type_1 = st.selectbox(
          "Jenis CH (1)",
          options=list(HIGH_CLOUD_GENUS.keys()),
          format_func=lambda x: HIGH_CLOUD_GENUS.get(x, ""),
          key="cloud_high_type_1",
      )
      cloud_high_cover_1 = st.selectbox(
          "Jumlah CH (1)",
          options=list(LAYER_OKTAS.keys()),
          format_func=lambda x: LAYER_OKTAS.get(x, ""),
          key="cloud_high_cover_1",
      )
      cloud_high_base_1 = st.number_input(
          "Tinggi Dasar CH (m) 1",
          min_value=0,
          value=None,
          step=1,
          format="%d",
          key="cloud_high_base_1",
      )
      cloud_high_dir_1 = st.selectbox(
          "Arah Gerak CH (1)",
          options=list(CLOUD_DIRECTION.keys()),
          format_func=lambda x: CLOUD_DIRECTION.get(x, ""),
          key="cloud_high_dir_1",
      )

      with st.expander("➕ Tambah Layer CH (2)"):
        cloud_high_type_2 = st.selectbox(
            "Jenis CH (2)",
            options=list(HIGH_CLOUD_GENUS.keys()),
            format_func=lambda x: HIGH_CLOUD_GENUS.get(x, ""),
            key="cloud_high_type_2",
        )
        cloud_high_cover_2 = st.selectbox(
            "Jumlah CH (2)",
            options=list(LAYER_OKTAS.keys()),
            format_func=lambda x: LAYER_OKTAS.get(x, ""),
            key="cloud_high_cover_2",
        )
        cloud_high_base_2 = st.number_input(
            "Tinggi Dasar CH (m) 2",
            min_value=0,
            value=None,
            step=1,
            format="%d",
            key="cloud_high_base_2",
        )
        cloud_high_dir_2 = st.selectbox(
            "Arah Gerak CH (2)",
            options=list(CLOUD_DIRECTION.keys()),
            format_func=lambda x: CLOUD_DIRECTION.get(x, ""),
            key="cloud_high_dir_2",
        )

    # --- SECTION 4: EVAPORATION, SUNSHINE & SOIL ---
    st.subheader("4. Penguapan, Matahari & Tanah")
    col_evap, col_sun, col_land = st.columns(3)
    with col_evap:
      st.markdown("`PENGUAPAN`")
      evaporation_24hours_mm_eee = st.number_input(
          "Penguapan 24 Jam (mm)",
          min_value=0.0,
          step=0.1,
          value=None,
          format="%.1f",
          key="evaporation_24hours_mm_eee",
      )
      evaporation_eq_indicator_ie = st.selectbox(
          "Indikator Alat (iE)",
          options=[None, 0, 1, 2, 3, 4],
          format_func=lambda x: "" if x is None else str(x),
          key="evaporation_eq_indicator_ie",
      )

    with col_sun:
      st.markdown("`MATAHARI`")
      solar_rad_24h_jcm2_f24 = st.number_input(
          "Radiasi Matahari (J/cm²)",
          min_value=0.0,
          value=None,
          key="solar_rad_24h_jcm2_f24",
      )
      sunshine_h_sss = st.number_input(
          "Penyinaran (jam)",
          min_value=0.0,
          max_value=24.0,
          step=0.1,
          value=None,
          key="sunshine_h_sss",
      )

    with col_land:
      st.markdown("`TANAH`")
      land_cond = st.selectbox(
          "Keadaan Tanah",
          options=[0, 1, 2],
          index=None,
          key="land_cond",
      )
      land_note = st.text_input("Catatan Tanah", value="", key="land_note")

    # --- SECTION 5: GENERATOR SUBMIT BUTTON ---
    st.markdown("---")
    st.subheader("5. Sandi SYNOP & METAR Generator")
    submitted_generate = st.form_submit_button(
        "⚡ Generate Sandi (SYNOP & METAR)",
        type="primary",
        use_container_width=True,
    )

  observer_id = OBSERVER_ROSTER[selected_observer]

  def generate_codes_from_form(update_widgets: bool = True):
    hour_int = int(obs_hour.split(":")[0])
    iso_utc_timestamp = f"{obs_date.strftime('%Y-%m-%d')}T{hour_int:02d}:00:00Z"

    payload = {
        "data_timestamp": iso_utc_timestamp,
        "bmkgsoft_id": int(STATION_ID),
        "observer_id": _to_int(observer_id),
        "wind_dir_deg_dd": _to_int(wind_dir),
        "wind_indicator_iw": int(wind_indicator_iw),
        "wind_speed_ff": _to_int(wind_speed),
        "visibility_vv": (
            int(visibility)
            if (visibility is not None and float(visibility).is_integer())
            else _to_float(visibility)
        ),
        "past_weather_w1": _to_str_or_empty(w1),
        "past_weather_w2": _to_str_or_empty(w2),
        "present_weather_ww": _to_int(ww),
        "temp_drybulb_c_tttttt": _to_float(temp_dry),
        "temp_wetbulb_c": _to_float(temp_wet),
        "temp_max_c_txtxtx": _to_float(temp_max),
        "temp_min_c_tntntn": _to_float(temp_min),
        "pressure_reading_mb": None,
        "pressure_temp_c": None,
        "pressure_qff_mb_derived": _to_float(qff),
        "pressure_qfe_mb_derived": _to_float(qfe),
        "rainfall_last_mm": (
            int(rainfall_last_mm)
            if (
                rainfall_last_mm is not None
                and float(rainfall_last_mm).is_integer()
            )
            else _to_float(rainfall_last_mm)
        ),
        "cloud_cover_oktas_m": _to_str_or_empty(cloud_cover_oktas_m),
        "cloud_vertical_vis": _to_int(cloud_vertical_vis),
        "cloud_low_type_cl": _to_str_or_empty(cloud_low_type_cl),
        "cloud_low_cover_oktas": _to_str_or_empty(cloud_low_cover_oktas),
        "cloud_low_type_1": _to_str_or_empty(cloud_low_type_1),
        "cloud_low_type_2": _to_str_or_empty(cloud_low_type_2),
        "cloud_low_type_3": _to_str_or_empty(cloud_low_type_3),
        "cloud_low_cover_1": _to_str_or_empty(cloud_low_cover_1),
        "cloud_low_cover_2": _to_str_or_empty(cloud_low_cover_2),
        "cloud_low_cover_3": _to_str_or_empty(cloud_low_cover_3),
        "cloud_low_base_1": _to_int(cloud_low_base_1),
        "cloud_low_base_2": _to_int(cloud_low_base_2),
        "cloud_low_base_3": _to_int(cloud_low_base_3),
        "cloud_low_peak_1": _to_int(cloud_low_peak_1),
        "cloud_low_peak_2": _to_int(cloud_low_peak_2),
        "cloud_low_dir_1": _to_int(cloud_low_dir_1),
        "cloud_low_dir_2": _to_int(cloud_low_dir_2),
        "cloud_low_dir_3": _to_int(cloud_low_dir_3),
        "cloud_elevation_angle_ec_1": _to_int(cloud_elevation_angle_ec_1),
        "cloud_elevation_angle_ec_2": _to_int(cloud_elevation_angle_ec_2),
        "cloud_low_dir_true_da_1": _to_int(cloud_low_dir_true_da_1),
        "cloud_low_dir_true_da_2": _to_int(cloud_low_dir_true_da_2),
        "cloud_med_type_cm": _to_str_or_empty(cloud_med_type_cm),
        "cloud_med_cover_oktas": _to_str_or_empty(cloud_med_cover_oktas),
        "cloud_med_type_1": _to_str_or_empty(cloud_med_type_1),
        "cloud_med_type_2": _to_str_or_empty(cloud_med_type_2),
        "cloud_med_cover_1": _to_str_or_empty(cloud_med_cover_1),
        "cloud_med_cover_2": _to_str_or_empty(cloud_med_cover_2),
        "cloud_med_base_1": _to_int(cloud_med_base_1),
        "cloud_med_base_2": _to_int(cloud_med_base_2),
        "cloud_med_dir_1": _to_int(cloud_med_dir_1),
        "cloud_med_dir_2": _to_int(cloud_med_dir_2),
        "cloud_high_type_ch": _to_str_or_empty(cloud_high_type_ch),
        "cloud_high_cover_oktas": _to_str_or_empty(cloud_high_cover_oktas),
        "cloud_high_type_1": _to_str_or_empty(cloud_high_type_1),
        "cloud_high_type_2": _to_str_or_empty(cloud_high_type_2),
        "cloud_high_cover_1": _to_str_or_empty(cloud_high_cover_1),
        "cloud_high_cover_2": _to_str_or_empty(cloud_high_cover_2),
        "cloud_high_base_1": _to_int(cloud_high_base_1),
        "cloud_high_base_2": _to_int(cloud_high_base_2),
        "cloud_high_dir_1": _to_int(cloud_high_dir_1),
        "cloud_high_dir_2": _to_int(cloud_high_dir_2),
        "solar_rad_24h_jcm2_f24": _to_float(solar_rad_24h_jcm2_f24),
        "sunshine_h_sss": _to_float(sunshine_h_sss),
        "evaporation_24hours_mm_eee": _to_float(evaporation_24hours_mm_eee),
        "evaporation_eq_indicator_ie": _to_int(evaporation_eq_indicator_ie),
        "land_cond": _to_int(land_cond),
        "land_note": _to_str_or_empty(land_note),
    }
    apply_sky_condition_rules(payload, cloud_cover_oktas_m)

    for field in CLOUD_STR_FIELDS:
      payload[field] = _to_str_or_empty(payload.get(field))

    with st.spinner("Mengambil kalkulasi & sandi SYNOP dari BMKGSoft..."):
      calc_data, official_synop, code, err_msg = fetch_preview_calculations(
          payload, iso_utc_timestamp, req_headers
      )
      if code in (200, 201):
        if "rainfall_indicator_ir" in calc_data:
          st.session_state["rainfall_indicator_ir"] = int(
              calc_data["rainfall_indicator_ir"]
          )
      else:
        st.warning(f"Preview API status {code}: {err_msg}")

    p_qff = float(qff) if qff else 1013.25
    server_td = calc_data.get("temp_dewpoint_c_tdtdtd")
    t_dew = (
        float(server_td)
        if server_td is not None
        else (
            derive_dew_point(float(temp_dry), float(temp_wet), p_qff)
            if (temp_dry is not None and temp_wet is not None)
            else None
        )
    )

    server_rh = calc_data.get("relative_humidity_pc")
    if server_rh is not None:
      computed_rh = round(float(server_rh), 1)
    elif temp_dry is not None and temp_wet is not None:
      computed_rh = compute_psychrometric_rh(
          float(temp_dry), float(temp_wet), p_qff
      )
    else:
      computed_rh = None

    st.session_state["latest_rh_pc"] = computed_rh
    st.session_state["latest_td_c"] = (
        round(float(t_dew), 1) if t_dew is not None else None
    )

    vis_m = normalize_visibility_meters(visibility)
    if str(cloud_cover_oktas_m or "").strip() in ("/", "9"):
      metar_layers = parse_metar_cloud_layers(
          cloud_cover_oktas_m,
          cloud_vertical_vis,
          cloud_low_cover_1,
          cloud_low_base_1,
          cloud_low_type_1,
      )
    elif str(cloud_cover_oktas_m or "").strip() in ("", "0", "0.0"):
      metar_layers = []
    else:
      metar_layers = build_cloud_layers_from_payload(payload)

    try:
      raw_metar, wmo_bulletin = convert_synop_to_metar_peraturan(
          obs_date=obs_date,
          obs_hour=obs_hour,
          wind_dir=wind_dir or 0,
          wind_spd=wind_speed or 0,
          wind_gust=None,
          visibility_m=vis_m,
          ww_code=ww,
          temp_dry=temp_dry,
          temp_dew=t_dew,
          qnh_hpa=p_qff,
          cloud_layers=metar_layers,
          station_icao="WAGB",
      )
      
    except Exception as err:
      raw_metar, wmo_bulletin = "", f"Gagal generate METAR: {err}"

    st.session_state["latest_synop_code"] = official_synop
    st.session_state["latest_metar_code"] = raw_metar
    st.session_state["latest_calc_data"] = calc_data
    st.session_state["latest_payload"] = payload
    st.session_state["latest_iso_ts"] = iso_utc_timestamp

    if update_widgets:
      st.session_state["gts_synop_text"] = official_synop
      st.session_state["gts_metar_text"] = wmo_bulletin

    st.toast("✅ Sandi SYNOP & METAR berhasil digenerate!", icon="⚡")
    return (
        payload,
        calc_data,
        official_synop,
        raw_metar,
        wmo_bulletin,
        iso_utc_timestamp,
    )

  if submitted_generate:
    generate_codes_from_form(update_widgets=True)

  # --- INDIKATOR RH & TITIK EMBUN ---
  latest_rh = st.session_state.get("latest_rh_pc")
  latest_td = st.session_state.get("latest_td_c")
  if latest_rh is not None:
    if latest_rh >= 85:
      rh_label = "Sangat Lembab / Basah (Potensi Kabut / Hujan)"
      delta_clr = "normal"
    elif latest_rh >= 70:
      rh_label = "Lembab (Normal Tropis)"
      delta_clr = "off"
    else:
      rh_label = "Cenderung Kering"
      delta_clr = "inverse"

    c_rh1, c_rh2, c_rh3 = st.columns(3)
    with c_rh1:
      st.metric(
          label="💧 Kelembapan Relatif (RH)",
          value=f"{latest_rh} %",
          delta=rh_label,
          delta_color=delta_clr,
      )
    with c_rh2:
      st.metric(
          label="🌡️ Titik Embun (Td)",
          value=f"{latest_td} °C" if latest_td is not None else "-",
      )
    with c_rh3:
      depresi = (
          round(float(temp_dry) - float(temp_wet), 1)
          if (temp_dry is not None and temp_wet is not None)
          else "-"
      )
      st.metric(
          label="📉 Depresi Bola Basah (TT - Tw)",
          value=f"{depresi} °C",
      )

  st.session_state.setdefault("gts_synop_text", "")
  st.session_state.setdefault("gts_metar_text", "")

  col_synop, col_metar = st.columns(2, gap="large")

  with col_synop:
    st.markdown("### 📡 Sandi SYNOP Resmi")
    st.text_area(
        "Sandi SYNOP (Ready to Broadcast)",
        key="gts_synop_text",
        height=130,
        placeholder="Klik tombol '⚡ Generate Sandi' di atas...",
    )
    if st.button("🚀 Broadcast SYNOP ke GTS", use_container_width=True):
      text_synop = st.session_state.get("gts_synop_text", "")
      if not text_synop:
        st.error("Teks SYNOP kosong. Klik generate terlebih dahulu.")
      else:
        success, msg = broadcast_to_gts(text_synop, req_headers)
        if success:
          st.success(f"✅ {msg}")
        else:
          st.error(f"❌ {msg}")

  with col_metar:
    st.markdown("### ✈️ Generator METAR (WAGB)")
    st.text_area(
        "Sandi METAR",
        key="gts_metar_text",
        height=130,
        placeholder="Klik tombol '⚡ Generate Sandi' di atas...",
    )
    if st.button("🚀 Broadcast METAR ke GTS", use_container_width=True):
      text_metar = st.session_state.get("gts_metar_text", "")
      if not text_metar:
        st.error("Teks METAR kosong. Klik generate terlebih dahulu.")
      else:
        target_ts = get_safe_metar_iso_timestamp(text_metar, obs_date)
        success, msg = broadcast_to_gts(text_metar, req_headers)

        log_metar_bulletin(
            bulletin_ts=target_ts,
            metar_code=text_metar.strip().split("\n")[-1],
            wmo_bulletin=text_metar,
            sent_status=1 if success else 0,
            station_icao="WAGB",
        )

        if success:
          st.success(
              f"✅ {msg} (Tersimpan sebagai `{target_ts}` di `metar_logs`)"
          )
        else:
          st.error(f"❌ {msg} (Gagal siar, tercatat sebagai status 0)")

  # --- SECTION 6: SUBMIT & COMMIT TO BMKGSOFT & SQLITE ---
  st.markdown("---")
  st.subheader("6. Simpan ke Database & Submit BMKGSoft")

  if st.session_state.get("latest_payload"):
    with st.expander(
        "🔍 Live Inspector: Outgoing Payload (Klik untuk melihat)", expanded=False
    ):
      st.caption(
          "Payload JSON yang telah dirakit dan siap dikirim ke BMKGSoft:"
      )
      st.json(st.session_state["latest_payload"])

  if st.button("💾 Simpan Lokal & Submit BMKGSoft", use_container_width=True):
    (
        payload,
        calc_data,
        official_synop,
        current_metar,
        wmo_bulletin,
        iso_utc_timestamp,
    ) = generate_codes_from_form(update_widgets=False)

    hour_int = int(obs_hour.split(":")[0])
    synop_input = st.session_state.get("gts_synop_text", "")
    final_synop = (
        synop_input.strip()
        if synop_input and synop_input.strip()
        else official_synop
    )
    final_metar = (
        current_metar
        if current_metar
        else st.session_state.get("latest_metar_code", "")
    )

    is_success, status_code, resp_text = submit_observation_entry(
        payload, iso_utc_timestamp, hour_int, req_headers
    )

    with st.expander(
        f"🛠️ Debug Console — HTTP Status: {status_code}",
        expanded=not is_success,
    ):
      col_req, col_res = st.columns(2)
      with col_req:
        st.markdown("**Payload Dikirim (`request.body`):**")
        st.json(payload)
      with col_res:
        st.markdown(f"**Respon Server (`HTTP {status_code}`):**")
        try:
          st.json(json.loads(resp_text))
        except Exception:
          st.code(
              resp_text or "<Badan respons kosong / Empty body>",
              language="text",
          )

    combined_record = {
        **payload,
        **calc_data.get("manual_entry", {}),
        **calc_data,
    }

    if is_success:
      save_local_observation(
          combined_record,
          encoded_synop=final_synop,
          encoded_metar=final_metar,
          synced=1,
      )
      st.balloons()
      st.success(
          f"✅ Terkirim ke BMKGSoft (Status {status_code}) & tersimpan lengkap"
          " di SQLite!"
      )
    else:
      save_local_observation(
          combined_record,
          encoded_synop=final_synop,
          encoded_metar=final_metar,
          synced=0,
      )
      st.error(
          f"⚠️ Gagal kirim ke BMKGSoft (HTTP {status_code}). Detail kegagalan"
          " terlihat pada Debug Console di atas."
      )