"""weather_utils.py

Meteorological calculations, conversions, and BMKG sky condition rules.
"""

import math
import numpy as np
import streamlit as st
from data_model import (
    fetch_hybrid_ensemble_forecast,
    get_current_synoptic_target,
    parse_ensemble_hourly_table,
)

CLOUD_GROUP_SPECS = (
    ("cloud_low", "cl"),
    ("cloud_med", "cm"),
    ("cloud_high", "ch"),
)


def derive_dew_point(
    t_dry: float, t_wet: float, p_hpa: float = 1013.25
) -> float:
  """Calculates psychrometric dew point using the Magnus-Tetens formula."""
  try:
    ew_tw = 6.1078 * (10 ** ((7.5 * t_wet) / (237.3 + t_wet)))
    e = ew_tw - 0.000662 * p_hpa * (t_dry - t_wet)
    if e <= 0:
      return t_wet
    log_e = math.log10(e / 6.1078)
    return round((237.3 * log_e) / (7.5 - log_e), 1)
  except Exception:
    return t_wet


def normalize_visibility_meters(visibility_val) -> float:
  """Converts visibility input (km or m) to standard METAR meters."""
  if visibility_val is None:
    return 9999.0
  val = float(visibility_val)
  return val * 1000.0 if val <= 50.0 else val


def parse_metar_cloud_layers(
    cloud_cover_oktas,
    vertical_vis,
    low_cover_1,
    low_base_1,
    low_type_1,
    extra_layers=None,
) -> list:
  """Builds layer tuples or vertical visibility codes for METAR generation."""
  layers = []
  c_ok = "" if cloud_cover_oktas is None else str(cloud_cover_oktas).strip()

  if c_ok in ("/", "9"):
    if vertical_vis not in (None, "", "None", "/"):
      vv_ft = float(vertical_vis) * 3.28084
      layers.append(f"VV{int(math.ceil(vv_ft / 100.0)):03d}")
    else:
      layers.append("VV///")
    return layers

  if c_ok in ("", "0", "0.0"):
    return layers

  def _append_layer(cov, base, ctype):
    if cov is None or base is None:
      return
    cov_s = str(cov).strip()
    base_s = str(base).strip()
    if cov_s in ("", "None", "/") or base_s in ("", "None", "/"):
      return
    try:
      ok_val = int(float(cov_s))
      if ok_val > 0:
        layers.append((ok_val, float(base_s), ctype))
    except (ValueError, TypeError):
      pass

  _append_layer(low_cover_1, low_base_1, low_type_1)

  if extra_layers:
    for item in extra_layers:
      if isinstance(item, (list, tuple)) and len(item) >= 3:
        _append_layer(item[0], item[1], item[2])

  return layers


def _clear_extra_cloud_layers(payload: dict, prefix: str) -> None:
  """Mengosongkan layer tambahan (2 dan 3) agar tidak ada sisa data lama."""
  for layer in (2, 3):
    payload[f"{prefix}_type_{layer}"] = ""
    payload[f"{prefix}_cover_{layer}"] = ""
    payload[f"{prefix}_dir_{layer}"] = None
  for layer in (1, 2):
    payload[f"{prefix}_base_{layer}"] = None
  payload[f"{prefix}_base_3"] = None


def apply_sky_condition_rules(payload: dict, c_oktas) -> None:
  """Enforces standard BMKG rules for clear sky (0), obscured (9), or indiscernible (/)."""
  if c_oktas is None:
    return
  c_ok = str(c_oktas).strip()

  if c_ok == "/":
    val, dir_val, c_type = "/", 9, "/"
  elif c_ok == "9":
    val, dir_val, c_type = 9, 9, "/"
  elif c_ok in ("0", "0.0"):
    val, dir_val, c_type = "0", 0, "0"
  else:
    return

  for prefix, key_type in CLOUD_GROUP_SPECS:
    payload[f"{prefix}_type_{key_type}"] = c_type
    payload[f"{prefix}_cover_oktas"] = val
    payload[f"{prefix}_type_1"] = c_type
    payload[f"{prefix}_cover_1"] = val
    payload[f"{prefix}_dir_1"] = dir_val
    _clear_extra_cloud_layers(payload, prefix)


def compute_psychrometric_rh(
    t_dry: float, t_wet: float, pressure_hpa: float = 1010.0
) -> float:
  """Menghitung Kelembapan Relatif (RH %) dari Suhu Bola Kering & Bola Basah (Standar WMO)."""
  es_dry = 6.112 * np.exp((17.67 * t_dry) / (t_dry + 243.5))
  es_wet = 6.112 * np.exp((17.67 * t_wet) / (t_wet + 243.5))
  gamma = 0.00066 * (1.0 + 0.00115 * t_wet)
  e_actual = es_wet - gamma * pressure_hpa * (t_dry - t_wet)
  rh = (e_actual / es_dry) * 100.0
  return round(max(0.0, min(100.0, rh)), 1)


@st.cache_data(ttl=900, show_spinner=False)
def get_cached_sidebar_forecast(lat: float, lon: float):
  raw = fetch_hybrid_ensemble_forecast(lat, lon)
  if not raw:
    return None
  df_fc = parse_ensemble_hourly_table(raw)
  return get_current_synoptic_target(df_fc)