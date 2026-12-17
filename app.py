from datetime import date, datetime, timezone
import json
import os
from dotenv import load_dotenv
import numpy as np
import pandas as pd
import streamlit as st

# Custom Internal Modules
from api_client import (
    STATION_ID,
    broadcast_to_gts,
    fetch_preview_calculations,
    get_api_headers,
    submit_observation_entry,
)
from auth import get_bmkg_credentials, is_jwt_expired, load_stored_tokens
from autopilot_engine import BMKGAutopilot
from data_manager import compute_pan_evaporation, render_data_manager
from data_model import (
    STATION_LAT,
    STATION_LON,
    fetch_hybrid_ensemble_forecast,
    get_current_synoptic_target,
    parse_ensemble_hourly_table,
)
from db import (
    log_metar_bulletin,
    save_local_observation,
    save_pan_evaporation_record,
)
from dict import (
    CLOUD_COVER_OKTAS,
    CLOUD_DIRECTION,
    CLOUD_HIGH_TYPE_CH,
    CLOUD_LOW_TYPE_CL,
    CLOUD_MED_TYPE_CM,
    HIGH_CLOUD_GENUS,
    LAYER_OKTAS,
    LOW_CLOUD_GENUS,
    MED_CLOUD_GENUS,
    PAST_WEATHER_W,
    PRESENT_WEATHER_WW,
    CLOUD_ELEVATION_ANGLE_EC,
    CLOUD_TRUE_DIRECTION_DA,
)
from metar import convert_synop_to_metar_peraturan, get_safe_metar_iso_timestamp
from weather_utils import (
    apply_sky_condition_rules,
    compute_psychrometric_rh,
    derive_dew_point,
    get_cached_sidebar_forecast,
    normalize_visibility_meters,
    parse_metar_cloud_layers,
)

# --- STATION CONFIGURATION ---
load_dotenv()
DEFAULT_USER = os.getenv("BMKG_USERNAME", "96595")
DEFAULT_PASS = os.getenv("BMKG_PASSWORD", "opr96595")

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

st.set_page_config(
    page_title="BMKG WAGB (96595) - Muara Teweh",
    page_icon="🌤️",
    layout="wide",
    initial_sidebar_state="expanded",
)

# --- CSS INJECTION ---
css_path = os.path.join(os.path.dirname(__file__), "style.css")
if os.path.exists(css_path):
  with open(css_path, encoding="utf-8") as f:
    st.markdown(f"<style>{f.read()}</style>", unsafe_allow_html=True)

# --- SINGLETON AUTOPILOT ENGINE (SHARED ACROSS ALL TABS/SESSIONS) ---
@st.cache_resource
def get_autopilot_engine() -> BMKGAutopilot:
    return BMKGAutopilot()

autopilot = get_autopilot_engine()

# --- SIDEBAR: AUTHORIZATION ---
st.sidebar.header("Station Authorization")

if "bearer_token" not in st.session_state or not st.session_state["bearer_token"]:
  cached_token, cached_cookie = load_stored_tokens()
  st.session_state["bearer_token"] = cached_token
  st.session_state["cf_clearance"] = cached_cookie

st_user = st.sidebar.text_input("BMKG Username", value=DEFAULT_USER)
st_pass = st.sidebar.text_input(
    "BMKG Password", value=DEFAULT_PASS, type="password"
)

token_aktif = st.session_state.get("bearer_token", "")
if token_aktif and not is_jwt_expired(token_aktif):
  st.sidebar.success("🟢 Sesi Aktif (Tersimpan Lokal)")
else:
  st.sidebar.warning("🔴 Sesi Kedaluwarsa / Belum Login")

col_auth1, col_auth2 = st.sidebar.columns(2)

with col_auth1:
  if st.button("🔄 Validasi", width="stretch"):
    with st.sidebar.status("Memeriksa sesi...", expanded=True) as status:
      try:
        t, c = get_bmkg_credentials(
            st_user, st_pass, headless=True, force_refresh=False
        )
        st.session_state["bearer_token"] = t
        st.session_state["cf_clearance"] = c or ""
        status.update(label="Sesi valid!", state="complete")
        st.rerun()
      except Exception as e:
        status.update(label=f"Gagal: {e}", state="error")

with col_auth2:
  if st.button("🔑 Login Baru", width="stretch"):
    with st.sidebar.status("Login ulang BMKGSoft...", expanded=True) as status:
      try:
        t, c = get_bmkg_credentials(
            st_user, st_pass, headless=False, force_refresh=True
        )
        st.session_state["bearer_token"] = t
        st.session_state["cf_clearance"] = c or ""
        status.update(label="Token baru disimpan!", state="complete")
        st.rerun()
      except Exception as e:
        status.update(label=f"Gagal: {e}", state="error")

BEARER_TOKEN = st.sidebar.text_input(
    "Bearer Token", value=st.session_state["bearer_token"], type="password"
)
CF_CLEARANCE = st.sidebar.text_input(
    "cf_clearance Cookie",
    value=st.session_state["cf_clearance"],
    type="password",
)
REQ_HEADERS = get_api_headers(BEARER_TOKEN, CF_CLEARANCE)

# --- SIDEBAR: MODEL & LIVE FORECAST ---
with st.sidebar:
  st.markdown("---")
  st.header("📊 Live Forecast")
  st.subheader("Model Hibrida WAGB")
  st.caption(
      "Kombinasi ICON (60%) + GEM (40%) untuk TT, ECMWF untuk Td & Baro."
  )

  try:
    current_obs = get_cached_sidebar_forecast(STATION_LAT, STATION_LON)
    if current_obs:
      col_m1, col_m2 = st.columns(2)
      col_m1.metric("Suhu (TT)", f"{current_obs['tt_c']} °C")
      col_m2.metric("Kelembapan", f"{int(round(current_obs['rh_pc']))} %")

      col_m1.metric(
          "Titik Embun",
          f"{current_obs['td_c']} °C",
          f"Tw: {current_obs['tw_c']} °C",
          delta_color="off",
      )
      col_m2.metric(
          "Tekanan (QFF)",
          f"{current_obs['qff_mb']}",
          f"QFE: {current_obs['qfe_mb']}",
          delta_color="off",
      )
  except Exception as e:
    st.warning(f"Gagal memuat preview model: {e}")

st.title("Stasiun Meteorologi WAGB (96655) - Muara Teweh")

tab_input, tab_autopilot, tab_evap, tab_db_reports = st.tabs([
    "📝 Input Manual (ME-48 / SYNOP)",
    "🛰️ Autopilot Controller",
    "🪣 Helper Evaporasi",
    "🗄️ Database & Pelaporan Iklim",
])

# ==============================================================================
# TAB 1: Input Manual (ME-48 / SYNOP)
# ==============================================================================
with tab_input:
  with st.form("form_input_me48", border=False):
    # --- SECTION 1: METADATA ---
    st.subheader("1. Date, Time & Observer (UTC)")
    col_t1, col_t2, col_t3 = st.columns(3)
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

    # --- SECTION 2: WIND, WEATHER, PRESSURE & TEMPERATURE ---
    st.subheader("2. Angin, Cuaca, Tekanan & Suhu")
    col_angin, col_cuaca, col_tekanan, col_suhu = st.columns(4)

    with col_angin:
      st.markdown("`ANGIN`")
      wind_indicator_iw = st.selectbox(
          "Pengenal Data Angin (iw)", options=[4, 1, 0, 3], index=0
      )
      wind_dir = st.number_input(
          "Arah Angin (derajat)",
          min_value=0,
          max_value=360,
          value=None,
          step=1,
          format="%d",
      )
      wind_speed = st.number_input(
          "Kecepatan Angin (knot)",
          min_value=0,
          value=None,
          step=1,
          format="%d",
      )
      visibility = st.number_input(
          "Jarak Pandang Mendatar (km)",
          min_value=0.0,
          value=None,
          format="%.1f",
      )

    with col_cuaca:
      st.markdown("`CUACA`")
      st.text_input("Pengenal Cuaca (ix)", value="(Otomatis)", disabled=True)
      ww = st.selectbox(
          "Cuaca Saat Pengamatan (ww)",
          options=list(PRESENT_WEATHER_WW.keys()),
          format_func=lambda x: PRESENT_WEATHER_WW.get(x, ""),
      )
      w1 = st.selectbox(
          "Cuaca Yang Lalu 1 (W1)",
          options=list(PAST_WEATHER_W.keys()),
          format_func=lambda x: PAST_WEATHER_W.get(x, ""),
          index=0,
          help="Fenomena cuaca paling signifikan (W1 ≥ W2)",
      )
      w2 = st.selectbox(
          "Cuaca Yang Lalu 2 (W2)",
          options=list(PAST_WEATHER_W.keys()),
          format_func=lambda x: PAST_WEATHER_W.get(x, ""),
          index=0,
      )

    with col_tekanan:
      st.markdown("`TEKANAN`")
      st.caption("🔵 Barometer Digital")
      qff = st.number_input("Tekanan QFF (mb)", value=None, format="%.1f")
      qfe = st.number_input("Tekanan QFE (mb)", value=None, format="%.1f")

    with col_suhu:
      st.markdown("`SUHU`")
      temp_dry = st.number_input(
          "Suhu Bola Kering (°C)", value=None, format="%.1f"
      )
      temp_wet = st.number_input(
          "Suhu Bola Basah (°C)", value=None, format="%.1f"
      )
      temp_max = st.number_input(
          "Suhu Maksimum (°C)", value=None, format="%.1f", placeholder="Opsional"
      )
      temp_min = st.number_input(
          "Suhu Minimum (°C)", value=None, format="%.1f", placeholder="Opsional"
      )

    # --- SECTION 3: CLOUDS & PRECIPITATION ---
    st.subheader("3. Weather & Detailed Cloud Observation")
    col_top1, col_top2, col_top3 = st.columns(3)
    with col_top1:
      cloud_cover_oktas_m = st.selectbox(
          "Tutupan Awan Total (oktas)",
          options=list(CLOUD_COVER_OKTAS.keys()),
          format_func=lambda x: CLOUD_COVER_OKTAS.get(x, ""),
      )
    with col_top2:
      rainfall_last_mm = st.number_input(
          "Curah Hujan (mm)", min_value=0.0, value=None, step=0.1, format="%.1f"
      )
    with col_top3:
      cloud_vertical_vis = st.number_input(
          "Jarak Pandang Vertikal (m)",
          min_value=0,
          value=None,
          step=1,
          format="%d",
      )

    st.markdown("---")
    col_low, col_med, col_high = st.columns(3)

    # Low Clouds (Semua ketinggian awan pakai step=1 dan format="%d" agar bulat tanpa koma)
    with col_low:
      st.markdown("### ☁️ AWAN RENDAH")
      cloud_low_type_cl = st.selectbox(
          "CL",
          options=list(CLOUD_LOW_TYPE_CL.keys()),
          format_func=lambda x: CLOUD_LOW_TYPE_CL.get(x, ""),
      )
      cloud_low_cover_oktas = st.selectbox(
          "NCL",
          options=list(LAYER_OKTAS.keys()),
          format_func=lambda x: LAYER_OKTAS.get(x, ""),
      )

      st.caption("Layer 1 (Utama)")
      cloud_low_type_1 = st.selectbox(
          "Jenis CL (1)",
          options=list(LOW_CLOUD_GENUS.keys()),
          format_func=lambda x: LOW_CLOUD_GENUS.get(x, ""),
      )
      cloud_low_cover_1 = st.selectbox(
          "Jumlah CL (1)",
          options=list(LAYER_OKTAS.keys()),
          format_func=lambda x: LAYER_OKTAS.get(x, ""),
      )
      cloud_low_base_1 = st.number_input(
          "Tinggi Dasar CL (m) 1", min_value=0, value=None, step=1, format="%d"
      )
      cloud_low_peak_1 = st.number_input(
          "Tinggi Puncak CL (m) 1", min_value=0, value=None, step=1, format="%d"
      )
      cloud_low_dir_1 = st.selectbox(
          "Arah Gerak CL (1)",
          options=list(CLOUD_DIRECTION.keys()),
          format_func=lambda x: CLOUD_DIRECTION.get(x, ""),
      )
      cloud_elevation_angle_ec_1 = st.selectbox(
					"Sudut Elevasi 1",
					options=list(CLOUD_ELEVATION_ANGLE_EC.keys()),
					format_func=lambda x: CLOUD_ELEVATION_ANGLE_EC.get(x, ""),
			)
      cloud_low_dir_true_da_1 = st.selectbox(
          "Arah Sebenarnya 1",
          options=list(CLOUD_TRUE_DIRECTION_DA.keys()),
          format_func=lambda x: CLOUD_TRUE_DIRECTION_DA.get(x, ""),
      )

      with st.expander("➕ Tambah Layer CL (2)"):
        cloud_low_type_2 = st.selectbox(
            "Jenis CL (2)",
            options=list(LOW_CLOUD_GENUS.keys()),
            format_func=lambda x: LOW_CLOUD_GENUS.get(x, ""),
        )
        cloud_low_cover_2 = st.selectbox(
            "Jumlah CL (2)",
            options=list(LAYER_OKTAS.keys()),
            format_func=lambda x: LAYER_OKTAS.get(x, ""),
        )
        cloud_low_base_2 = st.number_input(
            "Tinggi Dasar (m) 2", min_value=0, value=None, step=1, format="%d"
        )
        cloud_low_peak_2 = st.number_input(
            "Tinggi Puncak (m) 2", min_value=0, value=None, step=1, format="%d"
        )
        cloud_low_dir_2 = st.selectbox(
            "Arah Gerak (2)",
            options=list(CLOUD_DIRECTION.keys()),
            format_func=lambda x: CLOUD_DIRECTION.get(x, ""),
        )
        cloud_elevation_angle_ec_2 = st.selectbox(
            "Sudut Elevasi 2",
            options=list(CLOUD_ELEVATION_ANGLE_EC.keys()),
            format_func=lambda x: CLOUD_ELEVATION_ANGLE_EC.get(x, ""),
        )
        cloud_low_dir_true_da_2 = st.selectbox(
            "Arah Sebenarnya 2",
            options=list(CLOUD_TRUE_DIRECTION_DA.keys()),
            format_func=lambda x: CLOUD_TRUE_DIRECTION_DA.get(x, ""),
        )

        with st.expander("➕ Tambah Layer CL (3)"):
          cloud_low_type_3 = st.selectbox(
              "Jenis CL (3)",
              options=list(LOW_CLOUD_GENUS.keys()),
              format_func=lambda x: LOW_CLOUD_GENUS.get(x, ""),
          )
          cloud_low_cover_3 = st.selectbox(
              "Jumlah CL (3)",
              options=list(LAYER_OKTAS.keys()),
              format_func=lambda x: LAYER_OKTAS.get(x, ""),
          )
          cloud_low_base_3 = st.number_input(
              "Tinggi Dasar (m) 3", min_value=0, value=None, step=1, format="%d"
          )
          cloud_low_dir_3 = st.selectbox(
              "Arah Gerak (3)",
              options=list(CLOUD_DIRECTION.keys()),
              format_func=lambda x: CLOUD_DIRECTION.get(x, ""),
          )

    # Medium Clouds
    with col_med:
      st.markdown("### ☁️ AWAN MENENGAH")
      cloud_med_type_cm = st.selectbox(
          "CM",
          options=list(CLOUD_MED_TYPE_CM.keys()),
          format_func=lambda x: CLOUD_MED_TYPE_CM.get(x, ""),
      )
      cloud_med_cover_oktas = st.selectbox(
          "NCM",
          options=list(LAYER_OKTAS.keys()),
          format_func=lambda x: LAYER_OKTAS.get(x, ""),
      )

      st.caption("Layer 1 (Utama)")
      cloud_med_type_1 = st.selectbox(
          "Jenis CM (1)",
          options=list(MED_CLOUD_GENUS.keys()),
          format_func=lambda x: MED_CLOUD_GENUS.get(x, ""),
      )
      cloud_med_cover_1 = st.selectbox(
          "Jumlah CM (1)",
          options=list(LAYER_OKTAS.keys()),
          format_func=lambda x: LAYER_OKTAS.get(x, ""),
      )
      cloud_med_base_1 = st.number_input(
          "Tinggi Dasar CM (m) 1", min_value=0, value=None, step=1, format="%d"
      )
      cloud_med_dir_1 = st.selectbox(
          "Arah Gerak CM (1)",
          options=list(CLOUD_DIRECTION.keys()),
          format_func=lambda x: CLOUD_DIRECTION.get(x, ""),
      )

      with st.expander("➕ Tambah Layer CM (2)"):
        cloud_med_type_2 = st.selectbox(
            "Jenis CM (2)",
            options=list(MED_CLOUD_GENUS.keys()),
            format_func=lambda x: MED_CLOUD_GENUS.get(x, ""),
        )
        cloud_med_cover_2 = st.selectbox(
            "Jumlah CM (2)",
            options=list(LAYER_OKTAS.keys()),
            format_func=lambda x: LAYER_OKTAS.get(x, ""),
        )
        cloud_med_base_2 = st.number_input(
            "Tinggi Dasar CM (m) 2", min_value=0, value=None, step=1, format="%d"
        )
        cloud_med_dir_2 = st.selectbox(
            "Arah Gerak CM (2)",
            options=list(CLOUD_DIRECTION.keys()),
            format_func=lambda x: CLOUD_DIRECTION.get(x, ""),
        )

    # High Clouds
    with col_high:
      st.markdown("### ☁️ AWAN TINGGI")
      cloud_high_type_ch = st.selectbox(
          "CH",
          options=list(CLOUD_HIGH_TYPE_CH.keys()),
          format_func=lambda x: CLOUD_HIGH_TYPE_CH.get(x, ""),
      )
      cloud_high_cover_oktas = st.selectbox(
          "NCH",
          options=["/", "0", "1", "2", "3", "4", "5", "6", "7", "8"],
          index=None,
      )

      st.caption("Layer 1 (Utama)")
      cloud_high_type_1 = st.selectbox(
          "Jenis CH (1)",
          options=list(HIGH_CLOUD_GENUS.keys()),
          format_func=lambda x: HIGH_CLOUD_GENUS.get(x, ""),
      )
      cloud_high_cover_1 = st.selectbox(
          "Jumlah CH (1)",
          options=list(LAYER_OKTAS.keys()),
          format_func=lambda x: LAYER_OKTAS.get(x, ""),
      )
      cloud_high_base_1 = st.number_input(
          "Tinggi Dasar CH (m) 1", min_value=0, value=None, step=1, format="%d"
      )
      cloud_high_dir_1 = st.selectbox(
          "Arah Gerak CH (1)",
          options=list(CLOUD_DIRECTION.keys()),
          format_func=lambda x: CLOUD_DIRECTION.get(x, ""),
      )

      with st.expander("➕ Tambah Layer CH (2)"):
        cloud_high_type_2 = st.selectbox(
            "Jenis CH (2)",
            options=list(HIGH_CLOUD_GENUS.keys()),
            format_func=lambda x: HIGH_CLOUD_GENUS.get(x, ""),
        )
        cloud_high_cover_2 = st.selectbox(
            "Jumlah CH (2)",
            options=list(LAYER_OKTAS.keys()),
            format_func=lambda x: LAYER_OKTAS.get(x, ""),
        )
        cloud_high_base_2 = st.number_input(
            "Tinggi Dasar CH (m) 2", min_value=0, value=None, step=1, format="%d"
        )
        cloud_high_dir_2 = st.selectbox(
            "Arah Gerak CH (2)",
            options=list(CLOUD_DIRECTION.keys()),
            format_func=lambda x: CLOUD_DIRECTION.get(x, ""),
        )

    # --- SECTION 4: EVAPORATION, SUNSHINE & SOIL ---
    st.subheader("4. Penguapan, Matahari & Tanah")
    col_evap, col_sun, col_land = st.columns(3)
    with col_evap:
      st.markdown("`PENGUAPAN`")
      evaporation_24hours_mm_eee = st.number_input(
          "Penguapan 24 Jam (mm)", min_value=0.0, step=0.1, value=None
      )
      evaporation_eq_indicator_ie = st.selectbox(
          "Indikator Alat (iE)",
          options=[None, 0, 1, 2, 3, 4],
          format_func=lambda x: "" if x is None else str(x),
      )

    with col_sun:
      st.markdown("`MATAHARI`")
      solar_rad_24h_jcm2_f24 = st.number_input(
          "Radiasi Matahari (J/cm²)", min_value=0.0, value=None
      )
      sunshine_h_sss = st.number_input(
          "Penyinaran (jam)",
          min_value=0.0,
          max_value=24.0,
          step=0.1,
          value=None,
      )

    with col_land:
      st.markdown("`TANAH`")
      land_cond = st.selectbox(
          "Keadaan Tanah", options=[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], index=None
      )
      land_note = st.text_input("Catatan Tanah", value="")

    # --- SECTION 5: GENERATOR SUBMIT BUTTON ---
    st.markdown("---")
    st.subheader("5. Sandi SYNOP & METAR Generator")
    submitted_generate = st.form_submit_button(
        "⚡ Generate Sandi (SYNOP & METAR)",
        type="primary",
        width="stretch",
    )

  observer_id = OBSERVER_ROSTER[selected_observer]

  def generate_codes_from_form(update_widgets: bool = True):
    """Merakit payload JSON standar BMKGSoft, preview SYNOP, dan sintesis METAR."""
    hour_int = int(obs_hour.split(":")[0])
    iso_utc_timestamp = f"{obs_date.strftime('%Y-%m-%d')}T{hour_int:02d}:00:00Z"

    def to_str_or_empty(val):
      return "" if val is None else str(val).strip()

    def to_int_or_none(val):
      return int(val) if val is not None else None

    def to_float_or_none(val):
      return float(val) if val is not None else None

    payload = {
        "data_timestamp": iso_utc_timestamp,
        "bmkgsoft_id": int(STATION_ID),
        "observer_id": to_int_or_none(observer_id),
        "wind_dir_deg_dd": to_int_or_none(wind_dir),
        "wind_indicator_iw": int(wind_indicator_iw),
        "wind_speed_ff": to_int_or_none(wind_speed),
        "visibility_vv": (
            int(visibility)
            if (visibility is not None and float(visibility).is_integer())
            else to_float_or_none(visibility)
        ),
        "past_weather_w1": to_str_or_empty(w1),
        "past_weather_w2": to_str_or_empty(w2),
        "present_weather_ww": to_int_or_none(ww),
        "temp_drybulb_c_tttttt": to_float_or_none(temp_dry),
        "temp_wetbulb_c": to_float_or_none(temp_wet),
        "temp_max_c_txtxtx": to_float_or_none(temp_max),
        "temp_min_c_tntntn": to_float_or_none(temp_min),
        "pressure_reading_mb": None,
        "pressure_temp_c": None,
        "pressure_qff_mb_derived": to_float_or_none(qff),
        "pressure_qfe_mb_derived": to_float_or_none(qfe),
        "rainfall_last_mm": (
            int(rainfall_last_mm)
            if (
                rainfall_last_mm is not None
                and float(rainfall_last_mm).is_integer()
            )
            else to_float_or_none(rainfall_last_mm)
        ),
        "cloud_cover_oktas_m": to_str_or_empty(cloud_cover_oktas_m),
        "cloud_vertical_vis": to_int_or_none(cloud_vertical_vis),
        "cloud_low_type_cl": to_str_or_empty(cloud_low_type_cl),
        "cloud_low_cover_oktas": to_str_or_empty(cloud_low_cover_oktas),
        "cloud_low_type_1": to_str_or_empty(cloud_low_type_1),
        "cloud_low_type_2": to_str_or_empty(cloud_low_type_2),
        "cloud_low_type_3": to_str_or_empty(cloud_low_type_3),
        "cloud_low_cover_1": to_str_or_empty(cloud_low_cover_1),
        "cloud_low_cover_2": to_str_or_empty(cloud_low_cover_2),
        "cloud_low_cover_3": to_str_or_empty(cloud_low_cover_3),
        "cloud_low_base_1": to_int_or_none(cloud_low_base_1),
        "cloud_low_base_2": to_int_or_none(cloud_low_base_2),
        "cloud_low_base_3": to_int_or_none(cloud_low_base_3),
        "cloud_low_peak_1": to_int_or_none(cloud_low_peak_1),
        "cloud_low_peak_2": to_int_or_none(cloud_low_peak_2),
        "cloud_low_dir_1": to_int_or_none(cloud_low_dir_1),
        "cloud_low_dir_2": to_int_or_none(cloud_low_dir_2),
        "cloud_low_dir_3": to_int_or_none(cloud_low_dir_3),
        "cloud_elevation_angle_ec_1": to_float_or_none(
            cloud_elevation_angle_ec_1
        ),
        "cloud_elevation_angle_ec_2": to_float_or_none(
            cloud_elevation_angle_ec_2
        ),
        "cloud_low_dir_true_da_1": to_int_or_none(cloud_low_dir_true_da_1),
        "cloud_low_dir_true_da_2": to_int_or_none(cloud_low_dir_true_da_2),
        "cloud_med_type_cm": to_str_or_empty(cloud_med_type_cm),
        "cloud_med_cover_oktas": to_str_or_empty(cloud_med_cover_oktas),
        "cloud_med_type_1": to_str_or_empty(cloud_med_type_1),
        "cloud_med_type_2": to_str_or_empty(cloud_med_type_2),
        "cloud_med_cover_1": to_str_or_empty(cloud_med_cover_1),
        "cloud_med_cover_2": to_str_or_empty(cloud_med_cover_2),
        "cloud_med_base_1": to_int_or_none(cloud_med_base_1),
        "cloud_med_base_2": to_int_or_none(cloud_med_base_2),
        "cloud_med_dir_1": to_int_or_none(cloud_med_dir_1),
        "cloud_med_dir_2": to_int_or_none(cloud_med_dir_2),
        "cloud_high_type_ch": to_str_or_empty(cloud_high_type_ch),
        "cloud_high_cover_oktas": to_str_or_empty(cloud_high_cover_oktas),
        "cloud_high_type_1": to_str_or_empty(cloud_high_type_1),
        "cloud_high_type_2": to_str_or_empty(cloud_high_type_2),
        "cloud_high_cover_1": to_str_or_empty(cloud_high_cover_1),
        "cloud_high_cover_2": to_str_or_empty(cloud_high_cover_2),
        "cloud_high_base_1": to_int_or_none(cloud_high_base_1),
        "cloud_high_base_2": to_int_or_none(cloud_high_base_2),
        "cloud_high_dir_1": to_int_or_none(cloud_high_dir_1),
        "cloud_high_dir_2": to_int_or_none(cloud_high_dir_2),
        "solar_rad_24h_jcm2_f24": to_float_or_none(solar_rad_24h_jcm2_f24),
        "sunshine_h_sss": to_float_or_none(sunshine_h_sss),
        "evaporation_24hours_mm_eee": to_float_or_none(
            evaporation_24hours_mm_eee
        ),
        "evaporation_eq_indicator_ie": (
            to_str_or_empty(evaporation_eq_indicator_ie)
            if evaporation_eq_indicator_ie is not None
            else None
        ),
        "land_cond": to_int_or_none(land_cond),
        "land_note": to_str_or_empty(land_note),
    }
    apply_sky_condition_rules(payload, cloud_cover_oktas_m)

    # Paksa seluruh kolom kode/jumlah awan tetap bertipe string setelah aturan langit diterapkan
    cloud_str_fields = [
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
    for field in cloud_str_fields:
      payload[field] = to_str_or_empty(payload.get(field))

    # 1. Fetch SYNOP dari Preview
    with st.spinner("Mengambil kalkulasi & sandi SYNOP dari BMKGSoft..."):
      calc_data, official_synop, code, err_msg = fetch_preview_calculations(
          payload, iso_utc_timestamp, REQ_HEADERS
      )
      if code in (200, 201):
        if "rainfall_indicator_ir" in calc_data:
          st.session_state["rainfall_indicator_ir"] = int(
              calc_data["rainfall_indicator_ir"]
          )
      else:
        st.warning(f"Preview API status {code}: {err_msg}")

    # 2. Derive Dew Point, RH & METAR Layers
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
    metar_layers = parse_metar_cloud_layers(
        cloud_cover_oktas_m,
        cloud_vertical_vis,
        cloud_low_cover_1,
        cloud_low_base_1,
        cloud_low_type_1,
    )

    # 3. Generate METAR String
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

    # Simpan ke internal state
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

  # --- INDIKATOR RH & TITIK EMBUN HASIL PENGAMATAN ---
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

  if "gts_synop_text" not in st.session_state:
    st.session_state["gts_synop_text"] = ""
  if "gts_metar_text" not in st.session_state:
    st.session_state["gts_metar_text"] = ""

  tab_synop, tab_metar = st.tabs(["Sandi SYNOP Resmi", "Generator METAR (WAGB)"])

  with tab_synop:
    synop_area = st.text_area(
        "Sandi SYNOP (Ready to Broadcast)",
        key="gts_synop_text",
        height=130,
        placeholder="Klik tombol '⚡ Generate Sandi' di atas...",
    )
    if st.button("🚀 Broadcast SYNOP ke GTS"):
      text_synop = st.session_state.get("gts_synop_text", "")
      if not text_synop:
        st.error("Teks SYNOP kosong. Klik generate terlebih dahulu.")
      else:
        success, msg = broadcast_to_gts(text_synop, REQ_HEADERS)
        if success:
          st.success(f"✅ {msg}")
        else:
          st.error(f"❌ {msg}")

  with tab_metar:
    metar_area = st.text_area(
        "Sandi METAR",
        key="gts_metar_text",
        height=130,
        placeholder="Klik tombol '⚡ Generate Sandi' di atas...",
    )
    if st.button("🚀 Broadcast METAR ke GTS"):
      text_metar = st.session_state.get("gts_metar_text", "")
      if not text_metar:
        st.error("Teks METAR kosong. Klik generate terlebih dahulu.")
      else:
        target_ts = get_safe_metar_iso_timestamp(text_metar, obs_date)
        success, msg = broadcast_to_gts(text_metar, REQ_HEADERS)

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

  if "latest_payload" in st.session_state and st.session_state["latest_payload"]:
    with st.expander(
        "🔍 Live Inspector: Outgoing Payload (Klik untuk melihat)", expanded=False
    ):
      st.caption(
          "Payload JSON yang telah dirakit dan siap dikirim ke BMKGSoft:"
      )
      st.json(st.session_state["latest_payload"])

  submit_btn = st.button("💾 Simpan Lokal & Submit BMKGSoft", width="stretch")

  if submit_btn:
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

    print("\n" + "=" * 60)
    print(f"[DEBUG SUBMIT] Timestamp : {iso_utc_timestamp} (Hour: {hour_int})")
    print("[DEBUG SUBMIT] Outgoing Payload:")
    print(json.dumps(payload, indent=2, default=str))
    print("=" * 60 + "\n")

    is_success, status_code, resp_text = submit_observation_entry(
        payload, iso_utc_timestamp, hour_int, REQ_HEADERS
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
          parsed_res = json.loads(resp_text)
          st.json(parsed_res)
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

# Pastikan di bagian atas app.py (sebelum sidebar/tabs) sudah ada:
# @st.cache_resource
# def get_autopilot_engine() -> BMKGAutopilot:
#     return BMKGAutopilot()
#
# autopilot = get_autopilot_engine()

# ==============================================================================
# TAB 2: AUTOPILOT CONTROLLER
# ==============================================================================
with tab_autopilot:
  st.subheader("Kontrol Operasional Autopilot")

  synop_active = autopilot.auto_synop_enabled and autopilot.is_running()
  metar_active = autopilot.auto_metar_enabled and autopilot.is_running()
  any_active = synop_active or metar_active

  col_ctrl, col_status = st.columns([1, 2], gap="large")

  with col_ctrl:
    with st.container(border=True):
      st.markdown("### Eksekusi Engine")
      st.write("Jadwal Transmisi Terjadwal:")
      st.markdown("""
- **ME-48 / SYNOP**: Tiap jam bulat (`:00` UTC) & GTS (`00, 03, 06... UTC`)
- **METAR**: Tiap 30 menit (menit `:00` & `:30` UTC)
            """)

      # --- KONTROL TERPISAH: SYNOP (ME-48) & METAR (SUSUN VERTIKAL AGAR RAPI) ---
      st.markdown("**1. Auto SYNOP / ME-48**")
      if not synop_active:
        if st.button(
            "🚀 START AUTO SYNOP (ME-48)",
            key="btn_start_synop",
            use_container_width=True,
            type="primary",
        ):
          autopilot.start_synop()
          st.rerun()
      else:
        if st.button(
            "🛑 STOP AUTO SYNOP (ME-48)",
            key="btn_stop_synop",
            use_container_width=True,
        ):
          autopilot.stop_synop()
          st.rerun()

      st.markdown("**2. Auto METAR**")
      if not metar_active:
        if st.button(
            "🚀 START AUTO METAR",
            key="btn_start_metar",
            use_container_width=True,
            type="primary",
        ):
          autopilot.start_metar()
          st.rerun()
      else:
        if st.button(
            "🛑 STOP AUTO METAR",
            key="btn_stop_metar",
            use_container_width=True,
        ):
          autopilot.stop_metar()
          st.rerun()

      st.markdown("---")
      # --- TOMBOL GABUNGAN (START / STOP SEMUA SEKALIGUS) ---
      if not (synop_active and metar_active):
        if st.button(
            "▶️ START SEMUA (SYNOP + METAR)",
            key="btn_start_all",
            use_container_width=True,
        ):
          autopilot.start()
          st.rerun()

      if any_active:
        if st.button(
            "⏹️ STOP SEMUA ENGINE",
            key="btn_stop_all",
            use_container_width=True,
        ):
          autopilot.stop()
          st.rerun()

      st.markdown("---")
      btn_test_now = st.button(
          "⚡ Trigger Kirim Sekarang (Uji Coba)",
          use_container_width=True,
          disabled=not any_active,
          help=(
              "Jalankan siklus transmisi sesuai mode yang sedang aktif"
              " (SYNOP/METAR) sekarang juga tanpa menunggu menit :00/:30."
          ),
      )

      if btn_test_now and any_active:
        with st.spinner("Mengeksekusi transmisi autopilot uji coba..."):
          now_test = datetime.now(timezone.utc)
          test_min = 0 if now_test.minute < 30 else 30
          p_shared = None

          if synop_active:
            p_shared, _ = autopilot._execute_hourly_observation(
                now_test, now_test.hour
            )

          if metar_active:
            autopilot._execute_metar_transmission(
                now_test,
                now_test.hour,
                test_min,
                prebuilt_payload=p_shared if test_min == 0 else None,
            )

        st.success(
            f"✅ Uji coba transmisi (menit :{test_min:02d}) selesai! Cek tab"
            " database untuk verifikasi."
        )
        st.rerun()

  with col_status:
    with st.container(border=True):
      st.markdown("### Status Engine Aktif")

      col_s1, col_s2 = st.columns(2)
      with col_s1:
        if synop_active:
          st.success("🟢 **AUTO SYNOP (ME-48): AKTIF**")
        else:
          st.error("🔴 **AUTO SYNOP (ME-48): NONAKTIF**")
      with col_s2:
        if metar_active:
          st.success("🟢 **AUTO METAR: AKTIF**")
        else:
          st.error("🔴 **AUTO METAR: NONAKTIF**")

      if any_active:
        last_me48 = (
            autopilot.last_me48_sent
            or (
                "Menunggu menit :00..."
                if synop_active
                else "Mode SYNOP dimatikan"
            )
        )
        last_metar = (
            autopilot.last_metar_sent
            or (
                "Menunggu menit :00 / :30..."
                if metar_active
                else "Mode METAR dimatikan"
            )
        )

        st.info(f"**ME-48 / SYNOP Terakhir Ditransmisikan:** `{last_me48}`")
        st.info(f"**METAR Terakhir Ditransmisikan:** `{last_metar}`")
      else:
        st.caption(
            "Worker thread dalam keadaan berhenti (IDLE). Tidak ada data yang"
            " dikirim otomatis."
        )

      if st.button("🔄 Refresh Status", use_container_width=True):
        st.rerun()

  with st.expander("ℹ️ Detail Logika Autopilot Terpasang", expanded=False):
    st.markdown("""
1. **Carry-Over Otomatis:** Mengambil template visual (awan & jarak pandang) dari record `me48_observations` terakhir di `station_me48.db`.
2. **Splicing String:** Grup cuaca/awan pada string `encoded_metar` dan `encoded_synop` lama disambung otomatis dengan nilai suhu dan tekanan baru dari model hibrida.
3. **Wind Calm:** Angin selalu dikunci pada `00000KT` (kecepatan 0 knot, arah 0 derajat).
4. **Curah Hujan:** Otomatis bernilai `0.0 mm` pada jam sinoptik (`00, 03, 06, 09, 12, 15, 18, 21 UTC`), dan `null` pada jam lainnya.
        """)

# ==============================================================================
# TAB 3: HELPER EVAPORASI PANCI TERBUKA
# ==============================================================================
with tab_evap:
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
      width="stretch",
  )

  if st.button(
      "Hitung & Simpan Evaporasi ke Database",
      type="primary",
      width="stretch",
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
        width="stretch",
    )
    st.download_button(
        "📥 Unduh CSV Evaporasi",
        ev_res.to_csv(index=False).encode("utf-8"),
        f"evaporasi_{ev_year}_{ev_month:02d}.csv",
        "text/csv",
    )

# ==============================================================================
# TAB 4: DATABASE & PELAPORAN IKLIM
# ==============================================================================
with tab_db_reports:
  render_data_manager()