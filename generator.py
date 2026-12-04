"""Logika inti: ekstraksi materi, pemanggilan LLM (Groq API), dan validasi hasil."""
import json
import re

import requests

API_URL = "https://api.groq.com/openai/v1/chat/completions"
MODELS_URL = "https://api.groq.com/openai/v1/models"
MODELS = ["openai/gpt-oss-120b", "openai/gpt-oss-20b"]  # pengganti Llama 3.x yang sudah dihentikan Groq
BLOOM = {
    "C1": "Mengingat",
    "C2": "Memahami",
    "C3": "Menerapkan",
    "C4": "Menganalisis",
    "C5": "Mengevaluasi",
    "C6": "Mencipta",
}
MAX_CHARS = 12000  # batas materi yang dikirim (menjaga batas token model)
MAX_PDF_PAGES = 30

SYSTEM_PROMPT = """Kamu adalah perancang asesmen pendidikan berpengalaman.
Tugasmu membuat soal HANYA berdasarkan materi yang diberikan pengguna.
Aturan:
1. Jangan menambahkan fakta di luar materi.
2. Setiap soal diberi level Taksonomi Bloom (C1-C6) dan tingkat kesulitan (Mudah/Sedang/Sulit).
3. Soal pilihan ganda: tepat 4 pilihan, satu kunci benar (A/B/C/D), pengecoh masuk akal.
4. Soal esai: sertakan kunci jawaban/rubrik singkat pada field "kunci".
5. Sertakan pembahasan singkat untuk setiap soal.
6. Keluarkan HANYA JSON valid, tanpa teks lain, dengan skema:
{"soal":[{"tipe":"pilihan_ganda"|"esai","pertanyaan":"...","pilihan":["...","...","...","..."],
"kunci":"A"|"B"|"C"|"D"|"<kunci esai>","pembahasan":"...","bloom":"C1".."C6","kesulitan":"Mudah"|"Sedang"|"Sulit"}]}
Untuk tipe esai, field "pilihan" berupa list kosong []."""


class GeneratorError(Exception):
    """Galat yang pesannya aman ditampilkan ke pengguna."""


def extract_text(uploaded_file) -> str:
    """Membaca teks dari file PDF/TXT yang diunggah."""
    name = uploaded_file.name.lower()
    if name.endswith(".txt"):
        return uploaded_file.getvalue().decode("utf-8", errors="ignore")
    if name.endswith(".pdf"):
        try:
            from pypdf import PdfReader

            reader = PdfReader(uploaded_file)
            pages = reader.pages[:MAX_PDF_PAGES]
            text = "\n".join((p.extract_text() or "") for p in pages)
        except Exception as exc:
            raise GeneratorError(f"PDF tidak dapat dibaca ({type(exc).__name__}).") from exc
        if not text.strip():
            raise GeneratorError("PDF tidak memuat teks (mungkin hasil scan). Salin-tempel materi secara manual.")
        return text
    raise GeneratorError("Format file tidak didukung. Gunakan PDF atau TXT.")


def build_user_prompt(materi, jumlah, jenis, bloom_levels, kesulitan, bahasa):
    if jenis == "Pilihan Ganda":
        komposisi = f"{jumlah} soal pilihan ganda"
    elif jenis == "Esai":
        komposisi = f"{jumlah} soal esai"
    else:
        pg = max(1, round(jumlah * 0.7))
        komposisi = f"{pg} soal pilihan ganda dan {max(jumlah - pg, 1)} soal esai"
    levels = ", ".join(f"{k} ({BLOOM[k]})" for k in bloom_levels)
    return (
        f"Buat {komposisi} dalam bahasa {bahasa}.\n"
        f"Level Taksonomi Bloom yang digunakan (distribusikan merata): {levels}.\n"
        f"Tingkat kesulitan: {kesulitan}.\n\n"
        f"MATERI:\n\"\"\"\n{materi[:MAX_CHARS]}\n\"\"\""
    )


_EXCLUDE = ("whisper", "tts", "guard", "safeguard", "orpheus", "embed", "compound")


def list_models(api_key):
    """Mengambil daftar model chat yang aktif dari Groq; jika gagal pakai daftar bawaan."""
    try:
        resp = requests.get(MODELS_URL, headers={"Authorization": f"Bearer {api_key}"}, timeout=15)
        if resp.status_code != 200:
            return list(MODELS)
        ids = [m["id"] for m in resp.json().get("data", [])
               if m.get("active", True) and not any(x in m["id"].lower() for x in _EXCLUDE)]
    except Exception:
        return list(MODELS)
    if not ids:
        return list(MODELS)
    pilihan = [m for m in MODELS if m in ids]
    return pilihan + sorted(x for x in ids if x not in pilihan)


class ModelNotFound(GeneratorError):
    """Model tidak tersedia (HTTP 404) — coba model cadangan."""


def _api_message(resp) -> str:
    try:
        return str(resp.json()["error"]["message"])[:200]
    except Exception:
        return ""


def _request(api_key, model, temperature, user_prompt):
    payload = {
        "model": model,
        "temperature": temperature,
        "max_tokens": 8000,  # model gpt-oss memakai sebagian token untuk "berpikir"
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
    }
    if model.startswith("openai/gpt-oss"):
        payload["reasoning_effort"] = "low"  # lebih cepat & hemat token
    try:
        resp = requests.post(
            API_URL,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json=payload,
            timeout=90,
        )
    except requests.Timeout as exc:
        raise GeneratorError("Server AI tidak merespons (timeout). Coba lagi.") from exc
    except requests.RequestException as exc:
        raise GeneratorError("Gagal terhubung ke server AI. Periksa koneksi internet.") from exc

    if resp.status_code == 401:
        raise GeneratorError("API key tidak valid atau ditolak.")
    if resp.status_code == 404:
        raise ModelNotFound(f"Model '{model}' tidak tersedia. {_api_message(resp)}")
    if resp.status_code == 429:
        raise GeneratorError("Batas pemakaian API tercapai. Tunggu sebentar lalu coba lagi.")
    if resp.status_code != 200:
        raise GeneratorError(f"API mengembalikan galat (kode {resp.status_code}). {_api_message(resp)}")
    try:
        return resp.json()["choices"][0]["message"]["content"]
    except (KeyError, IndexError, ValueError) as exc:
        raise GeneratorError("Respons API tidak sesuai format.") from exc


def call_llm(api_key, model, temperature, user_prompt, fallbacks=None):
    """Memanggil model terpilih; jika tidak tersedia (404) otomatis mencoba model lain."""
    urutan = ([model] + [x for x in (fallbacks or MODELS) if x != model])[:4]
    terakhir = None
    for m in urutan:
        try:
            return _request(api_key, m, temperature, user_prompt)
        except ModelNotFound as exc:
            terakhir = exc
    raise GeneratorError(f"Semua model tidak tersedia. Periksa console.groq.com/docs/models. ({terakhir})")


def _strip_prefix(opt: str) -> str:
    return re.sub(r"^\s*[A-Da-d][\.\)]\s*", "", str(opt)).strip()


def parse_questions(raw: str):
    """Mengurai & memvalidasi JSON dari model; soal rusak dibuang."""
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", raw, re.S)
        if not m:
            raise GeneratorError("Model tidak mengembalikan JSON yang valid. Coba generate ulang.")
        try:
            data = json.loads(m.group(0))
        except json.JSONDecodeError as exc:
            raise GeneratorError("Model tidak mengembalikan JSON yang valid. Coba generate ulang.") from exc

    hasil = []
    for item in data.get("soal", []):
        try:
            tipe = "esai" if item.get("tipe") == "esai" else "pilihan_ganda"
            s = {
                "tipe": tipe,
                "pertanyaan": str(item["pertanyaan"]).strip(),
                "pembahasan": str(item.get("pembahasan", "")).strip(),
                "bloom": item.get("bloom") if item.get("bloom") in BLOOM else "C2",
                "kesulitan": item.get("kesulitan") if item.get("kesulitan") in ("Mudah", "Sedang", "Sulit") else "Sedang",
            }
            if tipe == "pilihan_ganda":
                opsi = [_strip_prefix(o) for o in item["pilihan"]]
                kunci = str(item["kunci"]).strip().upper()[:1]
                if len(opsi) != 4 or kunci not in "ABCD" or not kunci:
                    continue
                s["pilihan"], s["kunci"] = opsi, kunci
            else:
                s["pilihan"], s["kunci"] = [], str(item.get("kunci", "")).strip()
            if s["pertanyaan"]:
                hasil.append(s)
        except (KeyError, TypeError):
            continue
    if not hasil:
        raise GeneratorError("Tidak ada soal valid yang dihasilkan. Coba generate ulang atau perjelas materi.")
    return hasil


def generate_questions(api_key, model, temperature, materi, jumlah, jenis, bloom_levels, kesulitan, bahasa, fallbacks=None):
    prompt = build_user_prompt(materi, jumlah, jenis, bloom_levels, kesulitan, bahasa)
    return parse_questions(call_llm(api_key, model, temperature, prompt, fallbacks))


def to_text(soal) -> str:
    """Format teks untuk diunduh."""
    out = []
    for i, s in enumerate(soal, 1):
        out.append(f"{i}. [{s['bloom']} - {BLOOM[s['bloom']]} | {s['kesulitan']}] {s['pertanyaan']}")
        for k, o in zip("ABCD", s["pilihan"]):
            out.append(f"   {k}. {o}")
        out.append(f"   Kunci: {s['kunci']}")
        out.append(f"   Pembahasan: {s['pembahasan']}\n")
    return "\n".join(out)