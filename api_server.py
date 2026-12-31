from datetime import datetime, timezone
import logging
import os
import re
import sqlite3
from typing import Any, Dict, List, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from pydantic import BaseModel, Field

from db import DB_PATH, init_db, log_metar_bulletin, save_local_observation

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s"
)
logger = logging.getLogger("WAGB_API_Server")

# Kunci rahasia API (bisa diganti lewat environment variable WAGB_API_KEY)
API_SECRET_KEY = os.getenv("WAGB_API_KEY", "WAGB-SECRET-KEY-2026")

# Pastikan tabel database tersedia saat API menyala
init_db(DB_PATH)

app = FastAPI(
    title="BMKG WAGB Observation API Server",
    description=(
        "API penerima data METAR & SYNOP/ME-48 dari web eksternal ke database"
        " lokal SQLite (station_me48.db)."
    ),
    version="1.0.0",
)


# --- KEAMANAN (API KEY) ---
def verify_api_key(x_api_key: str = Header(default="")) -> str:
  if x_api_key != API_SECRET_KEY:
    raise HTTPException(
        status_code=401,
        detail="Unauthorized: Header X-API-Key tidak valid atau kosong.",
    )
  return x_api_key


# --- HELPER DATABASE ---
def _connect_db() -> sqlite3.Connection:
  conn = sqlite3.connect(DB_PATH, timeout=30.0)
  conn.execute("PRAGMA journal_mode=WAL;")
  conn.execute("PRAGMA synchronous=NORMAL;")
  conn.row_factory = sqlite3.Row
  return conn


def extract_iso_from_metar(metar_code: str) -> str:
  """Mengambil grup DDHHMMZ dari sandi METAR dan mengubahnya ke format ISO UTC."""
  now_utc = datetime.now(timezone.utc)
  match = re.search(r"\b(\d{2})(\d{2})(\d{2})Z\b", metar_code)
  if match:
    day, hour, minute = match.groups()
    return f"{now_utc.strftime('%Y-%m')}-{day}T{hour}:{minute}:00Z"
  return now_utc.strftime("%Y-%m-%dT%H:%M:00Z")


# --- MODEL PAYLOAD ---
class MetarPayload(BaseModel):
  metar_code: str = Field(
      ...,
      description=(
          "Sandi METAR lengkap, mis. METAR WAGB 170400Z 00000KT 8000 FEW015"
          " 31/25 Q1009 NOSIG="
      ),
  )
  wmo_bulletin: Optional[str] = Field(
      default=None,
      description="Buletin WMO SAID40 opsional. Jika kosong akan dirakit otomatis.",
  )
  station_icao: str = Field(default="WAGB")
  bulletin_ts: Optional[str] = Field(
      default=None,
      description="Timestamp ISO UTC opsional (mis. 2026-12-17T04:00:00Z).",
  )
  sent_status: int = Field(
      default=1, description="1 = sudah terkirim ke GTS, 0 = lokal/belum."
  )


class SynopObservationPayload(BaseModel):
  data_timestamp: str = Field(
      ..., description="Timestamp ISO UTC, mis. 2026-12-17T03:00:00Z"
  )
  encoded_synop: str = Field(default="")
  encoded_metar: str = Field(default="")
  synced_to_bmkg: int = Field(default=1)
  extra_fields: Dict[str, Any] = Field(
      default_factory=dict,
      description="Field opsional ME-48 tambahan (mis. temp_drybulb_c_tttttt).",
  )


# --- ENDPOINTS ---
@app.get("/api/health")
def health_check():
  """Cek apakah API server dan database lokal dalam kondisi sehat."""
  try:
    with _connect_db() as conn:
      conn.execute("SELECT 1")
    return {
        "status": "ok",
        "service": "WAGB_API_Server",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    }
  except Exception as err:
    raise HTTPException(status_code=500, detail=f"Database error: {err}")


@app.post("/api/metar", dependencies=[Depends(verify_api_key)])
def receive_metar(payload: MetarPayload):
  """Menerima hasil input METAR dari web lain dan menyimpannya ke metar_logs."""
  clean_metar = payload.metar_code.strip()
  if not clean_metar:
    raise HTTPException(status_code=400, detail="metar_code tidak boleh kosong.")

  iso_ts = payload.bulletin_ts or extract_iso_from_metar(clean_metar)

  if payload.wmo_bulletin:
    bulletin = payload.wmo_bulletin.strip()
  else:
    match = re.search(r"\b(\d{6})Z\b", clean_metar)
    ddhhmm = (
        match.group(1)
        if match
        else datetime.now(timezone.utc).strftime("%d%H%M")
    )
    bulletin = f"SAID40 {payload.station_icao} {ddhhmm}\n{clean_metar}"

  try:
    log_metar_bulletin(
        bulletin_ts=iso_ts,
        metar_code=clean_metar,
        wmo_bulletin=bulletin,
        sent_status=payload.sent_status,
        station_icao=payload.station_icao,
        db_path=DB_PATH,
    )
    logger.info(f"📥 [API METAR] Tersimpan {iso_ts}: {clean_metar}")
    return {
        "status": "saved",
        "station_icao": payload.station_icao,
        "bulletin_ts": iso_ts,
        "metar_code": clean_metar,
        "wmo_bulletin": bulletin,
    }
  except Exception as err:
    logger.error(f"Gagal menyimpan METAR dari API: {err}")
    raise HTTPException(status_code=500, detail=str(err))


@app.get("/api/metar/latest", dependencies=[Depends(verify_api_key)])
def get_latest_metar(limit: int = Query(default=10, ge=1, le=100)):
  """Mengambil riwayat METAR terbaru dari tabel metar_logs."""
  try:
    with _connect_db() as conn:
      cursor = conn.cursor()
      cursor.execute(
          "SELECT * FROM metar_logs ORDER BY bulletin_timestamp DESC LIMIT ?",
          (limit,),
      )
      rows = [dict(r) for r in cursor.fetchall()]
    return {"count": len(rows), "data": rows}
  except Exception as err:
    raise HTTPException(status_code=500, detail=str(err))


@app.post("/api/synop", dependencies=[Depends(verify_api_key)])
def receive_synop(payload: SynopObservationPayload):
  """Opsional: menerima data ME-48 / SYNOP dari web lain ke me48_observations."""
  record = {"data_timestamp": payload.data_timestamp, **payload.extra_fields}
  try:
    save_local_observation(
        record=record,
        encoded_synop=payload.encoded_synop.strip(),
        encoded_metar=payload.encoded_metar.strip(),
        synced=payload.synced_to_bmkg,
        db_path=DB_PATH,
    )
    logger.info(f"📥 [API SYNOP] Tersimpan {payload.data_timestamp}")
    return {
        "status": "saved",
        "data_timestamp": payload.data_timestamp,
        "encoded_synop": payload.encoded_synop.strip(),
    }
  except Exception as err:
    logger.error(f"Gagal menyimpan SYNOP dari API: {err}")
    raise HTTPException(status_code=500, detail=str(err))