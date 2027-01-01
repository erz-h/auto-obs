"""tab_autopilot.py
Modul antarmuka Tab 2: Kontrol Operasional Autopilot (SYNOP / ME-48 & METAR).
"""

from datetime import datetime, timezone
import streamlit as st


def render_tab_autopilot(autopilot):
  """Merender seluruh kontrol engine autopilot dan status transmisi."""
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
        last_me48 = autopilot.last_me48_sent or (
            "Menunggu menit :00..."
            if synop_active
            else "Mode SYNOP dimatikan"
        )
        last_metar = autopilot.last_metar_sent or (
            "Menunggu menit :00 / :30..."
            if metar_active
            else "Mode METAR dimatikan"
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