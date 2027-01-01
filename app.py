import os
import threading
import time
from dotenv import load_dotenv
import streamlit as st

from api_client import fetch_sent_metar_from_web, get_api_headers
from auth import get_bmkg_credentials, is_jwt_expired, load_stored_tokens
from autopilot_engine import BMKGAutopilot
from data_manager import render_data_manager
from data_model import STATION_LAT, STATION_LON
from db import init_db, log_metar_bulletin
from tab_autopilot import render_tab_autopilot
from tab_evaporation import render_tab_evaporation
from tab_input_me48 import render_tab_input
from weather_utils import get_cached_sidebar_forecast

# --- STATION CONFIGURATION ---
load_dotenv()
DEFAULT_USER = os.getenv("BMKG_USERNAME", "96595")
DEFAULT_PASS = os.getenv("BMKG_PASSWORD", "opr96595")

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

# --- DATABASE INIT ---
init_db()


# --- SINGLETON AUTOPILOT ENGINE ---
@st.cache_resource
def get_autopilot_engine() -> BMKGAutopilot:
  return BMKGAutopilot()


autopilot = get_autopilot_engine()


# --- BACKGROUND AUTO-SYNC METAR (TIAP 15 MENIT, OFFSET +15s) ---
@st.cache_resource
def start_metar_auto_sync(
    interval_seconds: int = 900, offset_seconds: int = 15
):
  """Menarik METAR dari web di background dengan penanda source='web'."""

  def _sync_once():
    try:
      ok, items, _ = fetch_sent_metar_from_web()
      if ok:
        for item in items:
          log_metar_bulletin(
              bulletin_ts=item["bulletin_ts"],
              metar_code=item["sandi"],
              wmo_bulletin=item["raw"],
              sent_status=int(item.get("sent_status", 1)),
              station_icao=item.get("station_icao", "WAGB"),
              source="web",
          )
    except Exception:
      pass

  def _worker():
    _sync_once()
    while True:
      now = time.time()
      next_slot = (
          int((now - offset_seconds) // interval_seconds) + 1
      ) * interval_seconds + offset_seconds
      if next_slot - now < 2.0:
        next_slot += interval_seconds
      time.sleep(next_slot - now)
      _sync_once()

  t = threading.Thread(target=_worker, daemon=True)
  t.start()
  return t


start_metar_auto_sync(interval_seconds=900, offset_seconds=15)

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
  if st.button("🔄 Validasi", use_container_width=True):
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
  if st.button("🔑 Login Baru", use_container_width=True):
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

# --- MAIN TABS ---
st.title("Stasiun Meteorologi WAGB (96655) - Muara Teweh")

tab_input, tab_autopilot, tab_evap, tab_db_reports = st.tabs([
    "📝 Input Manual (ME-48 / SYNOP)",
    "🛰️ Autopilot Controller",
    "🪣 Helper Evaporasi",
    "🗄️ Database & Pelaporan Iklim",
])

with tab_input:
  render_tab_input(REQ_HEADERS)

with tab_autopilot:
  render_tab_autopilot(autopilot)

with tab_evap:
  render_tab_evaporation()

with tab_db_reports:
  render_data_manager()