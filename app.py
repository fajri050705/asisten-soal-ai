"""Asisten Pembuat Soal & Evaluasi Otomatis (Tema A) — Streamlit + Groq API."""
import json
import os

import streamlit as st

st.set_page_config(page_title="Asisten Pembuat Soal AI", page_icon="📝", layout="wide")

try:
    from generator import (BLOOM, MODELS, GeneratorError, extract_text, generate_questions,
                           list_models, to_text)
except Exception:  # tampilkan error di halaman, jangan biarkan layar putih
    import traceback
    st.error("Gagal memuat generator.py. Periksa isi file tersebut (lihat detail di bawah).")
    st.code(traceback.format_exc())
    st.stop()


@st.cache_data(ttl=3600, show_spinner=False)
def get_models(key: str):
    return list_models(key) if key else list(MODELS)


def get_api_key(manual: str) -> str:
    """Urutan: st.secrets → environment/.env → input manual di sidebar. Tidak ada hardcode."""
    try:
        key = st.secrets.get("GROQ_API_KEY", "")
        if key:
            return key
    except Exception:
        pass
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    return os.environ.get("GROQ_API_KEY", "") or manual.strip()


# ------------------------------------------------------------- SIDEBAR
with st.sidebar:
    st.header("⚙️ Pengaturan")
    manual_key = st.text_input("API Key Groq (opsional)", type="password",
                               help="Kosongkan jika sudah diatur di st.secrets / .env.")
    api_key = get_api_key(manual_key)
    st.caption("🔑 API key terdeteksi" if api_key else "⚠️ API key belum diatur")
    daftar_model = get_models(api_key)
    model = st.selectbox("Model (Groq)", daftar_model,
                         help="Daftar diambil otomatis dari Groq. Model 120B lebih akurat, 20B lebih cepat.")
    temperature = st.slider("Temperature", 0.0, 1.0, 0.4, 0.1,
                            help="Rendah = konsisten & faktual, tinggi = lebih variatif.")
    jenis = st.selectbox("Jenis soal", ["Pilihan Ganda", "Esai", "Campuran (PG + Esai)"])
    jumlah = st.slider("Jumlah soal", 3, 15, 5)
    bloom_sel = st.multiselect("Level Taksonomi Bloom", list(BLOOM), default=["C1", "C2", "C3"],
                               format_func=lambda k: f"{k} - {BLOOM[k]}")
    kesulitan = st.selectbox("Tingkat kesulitan", ["Campuran", "Mudah", "Sedang", "Sulit"])
    bahasa = st.selectbox("Bahasa soal", ["Indonesia", "Inggris"])

# ---------------------------------------------------------------- HEADER
st.title("📝 Asisten Pembuat Soal & Evaluasi Otomatis")
st.markdown(
    "**Cara pakai:** (1) atur opsi di sidebar → (2) tempel ringkasan materi atau unggah PDF/TXT di tab *Input Materi* "
    "→ (3) klik **Generate Soal** → (4) lihat soal, kunci & level Bloom di tab *Hasil Soal* → "
    "(5) kerjakan latihan di tab *Latihan & Evaluasi*."
)

tab_input, tab_hasil, tab_eval = st.tabs(["1️⃣ Input Materi", "2️⃣ Hasil Soal", "3️⃣ Latihan & Evaluasi"])

# ------------------------------------------------------------ TAB INPUT
with tab_input:
    col1, col2 = st.columns([3, 2])
    with col1:
        teks = st.text_area("Ringkasan materi pelajaran", height=300, max_chars=12000,
                            placeholder="Tempel materi di sini (minimal ±200 karakter)...")
    with col2:
        file = st.file_uploader("…atau unggah file materi", type=["pdf", "txt"])
        st.caption("Maks. 30 halaman PDF. Materi dipotong ±12.000 karakter agar sesuai batas token model.")

    if st.button("🚀 Generate Soal", type="primary"):
        materi = (teks or "").strip()
        galat = None
        if file is not None:
            try:
                materi = (materi + "\n\n" + extract_text(file)).strip()
            except GeneratorError as e:
                galat = str(e)
        if galat:
            st.error(galat)
        elif not materi:
            st.error("Materi masih kosong. Tempel teks atau unggah file terlebih dahulu.")
        elif len(materi) < 200:
            st.error("Materi terlalu pendek (minimal ±200 karakter) agar soal bermakna.")
        elif not bloom_sel:
            st.error("Pilih minimal satu level Taksonomi Bloom di sidebar.")
        elif not api_key:
            st.error("API key belum diatur. Isi di sidebar atau lewat st.secrets.")
        else:
            with st.spinner("AI sedang menyusun soal..."):
                try:
                    st.session_state["soal"] = generate_questions(
                        api_key, model, temperature, materi, jumlah, jenis, bloom_sel, kesulitan, bahasa,
                        fallbacks=daftar_model,
                    )
                    for k in [k for k in st.session_state if k.startswith("ev_")] + ["eval_done"]:
                        st.session_state.pop(k, None)
                    st.success(f"✅ {len(st.session_state['soal'])} soal berhasil dibuat! Buka tab *Hasil Soal*.")
                except GeneratorError as e:
                    st.error(str(e))

# ------------------------------------------------------------ TAB HASIL
with tab_hasil:
    soal = st.session_state.get("soal")
    if not soal:
        st.info("Belum ada soal. Buat soal terlebih dahulu di tab *Input Materi*.")
    else:
        pg = sum(s["tipe"] == "pilihan_ganda" for s in soal)
        c1, c2, c3 = st.columns(3)
        c1.metric("Total soal", len(soal))
        c2.metric("Pilihan ganda", pg)
        c3.metric("Esai", len(soal) - pg)

        for i, s in enumerate(soal, 1):
            with st.expander(f"Soal {i} • {s['bloom']} {BLOOM[s['bloom']]} • {s['kesulitan']}", expanded=(i == 1)):
                st.markdown(f"**{s['pertanyaan']}**")
                for k, o in zip("ABCD", s["pilihan"]):
                    st.write(f"{k}. {o}")
                st.success(f"**Kunci:** {s['kunci']}")
                if s["pembahasan"]:
                    st.caption(f"Pembahasan: {s['pembahasan']}")

        d1, d2 = st.columns(2)
        d1.download_button("⬇️ Unduh (.txt)", to_text(soal), "soal.txt")
        d2.download_button("⬇️ Unduh (.json)", json.dumps(soal, ensure_ascii=False, indent=2), "soal.json")
        st.caption("⚠️ Soal dibuat AI dan dapat keliru. Guru wajib memeriksa sebelum dipakai.")

# ------------------------------------------------------------- TAB EVAL
with tab_eval:
    soal = st.session_state.get("soal") or []
    pg_list = [(i, s) for i, s in enumerate(soal) if s["tipe"] == "pilihan_ganda"]
    if not pg_list:
        st.info("Latihan tersedia jika ada soal pilihan ganda. Buat soal terlebih dahulu.")
    else:
        selesai = st.session_state.get("eval_done", False)
        with st.form("form_eval"):
            for n, (i, s) in enumerate(pg_list, 1):
                st.markdown(f"**{n}. {s['pertanyaan']}**")
                st.radio("Jawaban", range(4), index=None, key=f"ev_{i}", label_visibility="collapsed",
                         format_func=lambda k, s=s: f"{'ABCD'[k]}. {s['pilihan'][k]}", disabled=selesai)
            kirim = st.form_submit_button("Kumpulkan Jawaban", disabled=selesai)
        if kirim:
            st.session_state["eval_done"] = True
            st.rerun()

        if selesai:
            benar, per_bloom = 0, {}
            for n, (i, s) in enumerate(pg_list, 1):
                pil = st.session_state.get(f"ev_{i}")
                ok = pil is not None and "ABCD"[pil] == s["kunci"]
                benar += ok
                b = per_bloom.setdefault(s["bloom"], [0, 0])
                b[0] += ok
                b[1] += 1
                st.write(f"{'✅' if ok else '❌'} Soal {n} — kunci: **{s['kunci']}**. {s['pembahasan']}")
            st.metric("Skor", f"{round(benar / len(pg_list) * 100)} / 100", f"{benar} dari {len(pg_list)} benar")
            st.subheader("Ketercapaian per level Bloom")
            for k, (b, t) in sorted(per_bloom.items()):
                st.progress(b / t, text=f"{k} {BLOOM[k]}: {b}/{t}")
            if st.button("🔄 Ulangi latihan"):
                for k in [k for k in st.session_state if k.startswith("ev_")] + ["eval_done"]:
                    st.session_state.pop(k, None)
                st.rerun()