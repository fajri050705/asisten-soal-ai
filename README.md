# 📝 Asisten Pembuat Soal & Evaluasi Otomatis (Tema A)

Aplikasi **Streamlit** yang menerima ringkasan materi (teks/PDF) lalu menghasilkan soal pilihan ganda/esai
lengkap dengan **kunci jawaban, pembahasan, level Taksonomi Bloom (C1–C6), dan tingkat kesulitan**.
Tersedia juga mode latihan dengan penilaian otomatis dan analisis ketercapaian per level Bloom.

**Model:** Llama 3.3 70B / Llama 3.1 8B (pretrained, open-weight) melalui **Groq API**,
dengan `system prompt` terstruktur (keluaran JSON) dan parameter `temperature` yang dapat diatur.

## Fitur
- Input materi: `st.text_area` atau `st.file_uploader` (PDF/TXT)
- Sidebar pengaturan: model, temperature, jenis & jumlah soal, level Bloom, kesulitan, bahasa
- `st.tabs`: Input Materi · Hasil Soal · Latihan & Evaluasi
- `st.spinner` saat AI bekerja; penanganan error (input kosong/pendek, API key salah, rate limit, timeout, JSON rusak)
- Unduh soal sebagai `.txt` / `.json`
- Keamanan: API key **tidak** ditulis di kode — memakai `st.secrets` / `.env`

## Struktur
```
├── app.py                         # Antarmuka Streamlit
├── generator.py                   # Prompt, panggilan API, validasi hasil
├── requirements.txt
├── .streamlit/secrets.toml.example
├── .env.example
├── .gitignore                     # secrets.toml & .env tidak ikut ter-commit
└── README.md
```

## Menjalankan Secara Lokal
1. Buat API key gratis di https://console.groq.com (menu *API Keys*).
2. ```bash
   python -m venv .venv
   .venv\Scripts\activate          # Mac/Linux: source .venv/bin/activate
   python -m pip install -r requirements.txt
   ```
3. Salin `.streamlit/secrets.toml.example` → `.streamlit/secrets.toml`, lalu isi `GROQ_API_KEY`.
   (Alternatif: salin `.env.example` → `.env`, atau tempel key di kolom sidebar aplikasi.)
4. ```bash
   python -m streamlit run app.py
   ```
   Buka http://localhost:8501.

## Deployment (Streamlit Community Cloud)
1. Push repositori ke GitHub (**pastikan `secrets.toml` / `.env` tidak ikut**).
2. Buka https://share.streamlit.io → *New app* → pilih repo, branch `main`, file `app.py`.
3. Klik *Advanced settings* → *Secrets*, isi:
   ```toml
   GROQ_API_KEY = "api_key_anda"
   ```
4. Klik *Deploy* → aplikasi memperoleh URL publik `https://<nama-app>.streamlit.app`.

## Keterbatasan
Soal buatan AI dapat mengandung kesalahan/halusinasi; materi dipotong ±12.000 karakter (batas token);
PDF hasil scan tidak terbaca; pemakaian API gratis memiliki batas rate. Guru wajib meninjau soal sebelum dipakai.
