import argparse
import base64
import copy
import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
import xml.etree.ElementTree as ET
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

IS_FROZEN = getattr(sys, "frozen", False)
BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
RUNTIME_DIR = Path(sys.executable).resolve().parent if IS_FROZEN else Path(__file__).resolve().parent

DATA_DIR = RUNTIME_DIR / "data"
CVS_DIR = DATA_DIR / "cvs"
UPLOADS_DIR = DATA_DIR / "uploads"
OUTPUT_DIR = DATA_DIR / "output"

TEMPLATE_SRC = BUNDLE_DIR / "templates" / "cv_ats.typ"
STATIC_DIR = BUNDLE_DIR / "static"

PREVIEW_JSON = DATA_DIR / "_preview.json"
PREVIEW_PDF = DATA_DIR / "_preview.pdf"
SYNCED_TEMPLATE = DATA_DIR / "_cv_ats.typ"

MAX_UPLOAD_BYTES = 10 * 1024 * 1024

DEFAULT_MODELS = {
    "openai": "gpt-4o-mini",
    "xai": "grok-3-mini",
    "google": "gemini-2.5-flash",
    "anthropic": "claude-sonnet-4-20250514",
}


def create_blank_cv(lang: str = "fr") -> dict:
    is_en = lang == "en"
    return {
        "schema_version": 2,
        "lang": "en" if is_en else "fr",
        "accent_color": "#1b4965",
        "muted_color": "#4b5563",
        "text_color": "#1f2937",
        "font_size": 9.0,
        "margin_v": 0.95,
        "margin_h": 1.25,
        "header": {
            "name": "",
            "title": "",
            "contact": [],
            "meta": [],
            "summary": "",
            "show_photo": False,
            "photo": "",
        },
        "blocks": [
            {
                "id": "exp",
                "title": "EXPERIENCE" if is_en else "EXPÉRIENCES PROFESSIONNELLES",
                "type": "entries",
                "items": [],
            },
            {
                "id": "skills",
                "title": "SKILLS" if is_en else "COMPÉTENCES",
                "type": "key_values",
                "items": [],
            },
            {
                "id": "edu",
                "title": "EDUCATION" if is_en else "FORMATION",
                "type": "entries",
                "items": [],
            },
            {
                "id": "certs",
                "title": "CERTIFICATIONS & LANGUAGES" if is_en else "CERTIFICATIONS & LANGUES",
                "type": "list",
                "items": [],
            },
        ],
    }


def normalize_cv_schema(raw: dict) -> dict:
    """Normalise un JSON (v1 ou v2) vers le schema v2 a blocs dynamiques."""
    if not isinstance(raw, dict):
        return create_blank_cv()

    if raw.get("schema_version") == 2 and isinstance(raw.get("header"), dict) and isinstance(raw.get("blocks"), list):
        base = create_blank_cv(raw.get("lang", "fr"))
        for k in ("lang", "accent_color", "muted_color", "text_color", "font_size", "margin_v", "margin_h"):
            if k in raw and raw[k] not in (None, ""):
                base[k] = raw[k]
        hdr = raw["header"]
        base["header"]["name"] = str(hdr.get("name", ""))
        base["header"]["title"] = str(hdr.get("title", ""))
        base["header"]["contact"] = [str(x) for x in hdr.get("contact", []) if str(x).strip()]
        base["header"]["meta"] = [str(x) for x in hdr.get("meta", []) if str(x).strip()]
        base["header"]["summary"] = str(hdr.get("summary", ""))
        base["header"]["show_photo"] = bool(hdr.get("show_photo", False))
        base["header"]["photo"] = str(hdr.get("photo", ""))

        clean_blocks = []
        for idx, b in enumerate(raw["blocks"]):
            if not isinstance(b, dict):
                continue
            b_type = b.get("type", "entries")
            if b_type not in ("entries", "key_values", "list", "text"):
                b_type = "entries"
            blk = {
                "id": str(b.get("id") or f"blk_{idx}"),
                "title": str(b.get("title", "")),
                "type": b_type,
            }
            if b_type == "text":
                blk["content"] = str(b.get("content", ""))
            elif b_type == "list":
                blk["items"] = [str(x) for x in b.get("items", [])]
            elif b_type == "key_values":
                blk["items"] = [
                    {
                        "label": str(it.get("label", "")),
                        "value": str(it.get("value", "")),
                    }
                    for it in b.get("items", [])
                    if isinstance(it, dict)
                ]
            else:
                entries = []
                for it in b.get("items", []):
                    if not isinstance(it, dict):
                        continue
                    bullets = [
                        {"lead": str(bl.get("lead", "")), "text": str(bl.get("text", ""))}
                        for bl in it.get("bullets", [])
                        if isinstance(bl, dict)
                    ]
                    entries.append(
                        {
                            "title": str(it.get("title", "")),
                            "subtitle": str(it.get("subtitle", "")),
                            "location": str(it.get("location", "")),
                            "tag": str(it.get("tag", "")),
                            "dates": str(it.get("dates", "")),
                            "context": str(it.get("context", "")),
                            "bullets": bullets,
                        }
                    )
                blk["items"] = entries
            clean_blocks.append(blk)
        base["blocks"] = clean_blocks
        return base

    # Migration depuis ancien schema v1 eventuel
    cv = create_blank_cv(raw.get("lang", "fr"))
    for k in ("lang", "accent_color", "muted_color", "text_color", "font_size", "margin_v", "margin_h"):
        if k in raw and raw[k] not in (None, ""):
            cv[k] = raw[k]
    cv["header"]["name"] = str(raw.get("name", ""))
    cv["header"]["title"] = str(raw.get("title", ""))
    cv["header"]["contact"] = [str(x) for x in raw.get("contact", [])]
    cv["header"]["meta"] = [str(x) for x in raw.get("meta", [])]
    cv["header"]["summary"] = str(raw.get("summary", ""))
    cv["header"]["show_photo"] = bool(raw.get("show_photo", False))
    cv["header"]["photo"] = str(raw.get("photo", ""))

    blocks = []
    if raw.get("experiences"):
        blocks.append(
            {
                "id": "exp",
                "title": "EXPERIENCE" if cv["lang"] == "en" else "EXPÉRIENCES PROFESSIONNELLES",
                "type": "entries",
                "items": [
                    {
                        "title": str(e.get("role", "")),
                        "subtitle": str(e.get("company", "")),
                        "location": str(e.get("location", "")),
                        "tag": str(e.get("contract", "")),
                        "dates": str(e.get("dates", "")),
                        "context": str(e.get("context", "")),
                        "bullets": e.get("bullets", []),
                    }
                    for e in raw.get("experiences", [])
                ],
            }
        )
    if raw.get("projects"):
        blocks.append(
            {
                "id": "proj",
                "title": "PROJECTS" if cv["lang"] == "en" else "PROJETS",
                "type": "entries",
                "items": [
                    {
                        "title": str(p.get("name", "")),
                        "subtitle": "",
                        "location": "",
                        "tag": "",
                        "dates": str(p.get("dates", "")),
                        "context": str(p.get("description", "")),
                        "bullets": [],
                    }
                    for p in raw.get("projects", [])
                ],
            }
        )
    if raw.get("skills"):
        blocks.append(
            {
                "id": "skills",
                "title": "SKILLS" if cv["lang"] == "en" else "COMPÉTENCES",
                "type": "key_values",
                "items": [
                    {"label": str(s.get("category", "")), "value": str(s.get("items", ""))}
                    for s in raw.get("skills", [])
                ],
            }
        )
    if raw.get("education"):
        blocks.append(
            {
                "id": "edu",
                "title": "EDUCATION" if cv["lang"] == "en" else "FORMATION",
                "type": "entries",
                "items": [
                    {
                        "title": str(ed.get("degree", "")),
                        "subtitle": str(ed.get("school", "")),
                        "location": "",
                        "tag": "",
                        "dates": str(ed.get("dates", "")),
                        "context": str(ed.get("details", "")),
                        "bullets": [],
                    }
                    for ed in raw.get("education", [])
                ],
            }
        )
    certs = [str(c) for c in raw.get("certifications", []) if str(c).strip()]
    if raw.get("languages"):
        prefix = "Languages: " if cv["lang"] == "en" else "Langues : "
        certs.append(prefix + str(raw["languages"]))
    if certs:
        blocks.append(
            {
                "id": "certs",
                "title": "CERTIFICATIONS & LANGUAGES" if cv["lang"] == "en" else "CERTIFICATIONS & LANGUES",
                "type": "list",
                "items": certs,
            }
        )
    if blocks:
        cv["blocks"] = blocks
    return cv


def find_typst() -> str:
    exe_name = "typst.exe" if os.name == "nt" else "typst"
    candidates = [
        BUNDLE_DIR / "bin" / exe_name,
        RUNTIME_DIR / "bin" / exe_name,
        RUNTIME_DIR / exe_name,
    ]
    for c in candidates:
        if c.exists():
            return str(c)
    found = shutil.which("typst")
    if found:
        return found
    if os.name == "nt":
        winget_link = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Links" / "typst.exe"
        if winget_link.exists():
            return str(winget_link)
    raise FileNotFoundError(
        "Typst est introuvable. Placez typst.exe dans le dossier bin/ ou installez Typst."
    )


def sanitize_name(name: str) -> str:
    name = name.strip()
    for ext in (".json", ".pdf"):
        if name.lower().endswith(ext):
            name = name[: -len(ext)]
    cleaned = re.sub(r"[^a-zA-Z0-9_\-\sàâäéèêëïîôöùûüçÀÂÄÉÈÊËÏÎÔÖÙÛÜÇ]", "", name)
    cleaned = re.sub(r"\s+", "_", cleaned).strip("_")
    return cleaned or "mon_cv"


def ensure_dirs():
    for d in (DATA_DIR, CVS_DIR, UPLOADS_DIR, OUTPUT_DIR):
        d.mkdir(parents=True, exist_ok=True)


def prepare_preview_json(cv_data: dict) -> dict:
    normalized = normalize_cv_schema(cv_data)
    safe_copy = copy.deepcopy(normalized)
    photo_rel = safe_copy["header"].get("photo", "").strip()
    if photo_rel:
        clean_rel = photo_rel.lstrip("/")
        candidate = (DATA_DIR / clean_rel).resolve()
        if not str(candidate).startswith(str(UPLOADS_DIR.resolve())) or not candidate.exists():
            safe_copy["header"]["show_photo"] = False
            safe_copy["header"]["photo"] = ""
    else:
        safe_copy["header"]["show_photo"] = False
    return safe_copy


def compile_cv(cv_data: dict) -> tuple[bool, str, int]:
    ensure_dirs()
    typst_bin = find_typst()
    shutil.copy2(TEMPLATE_SRC, SYNCED_TEMPLATE)

    safe_json = prepare_preview_json(cv_data)
    PREVIEW_JSON.write_text(json.dumps(safe_json, ensure_ascii=False, indent=2), encoding="utf-8")

    # Supprimer les anciens PNG de preview
    for old_png in DATA_DIR.glob("_preview_page_*.png"):
        old_png.unlink(missing_ok=True)

    # 1. Compilation PDF
    cmd_pdf = [
        typst_bin,
        "compile",
        "--root",
        str(DATA_DIR),
        "--input",
        "data=/_preview.json",
        str(SYNCED_TEMPLATE),
        str(PREVIEW_PDF),
    ]
    proc_pdf = subprocess.run(cmd_pdf, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc_pdf.returncode != 0:
        return False, proc_pdf.stderr.strip() or proc_pdf.stdout.strip() or "Erreur Typst", 0

    # 2. Compilation PNG par page (pour apercu mobile-friendly fiable)
    cmd_png = [
        typst_bin,
        "compile",
        "--root",
        str(DATA_DIR),
        "--input",
        "data=/_preview.json",
        "--format",
        "png",
        "--ppi",
        "150",
        str(SYNCED_TEMPLATE),
        str(DATA_DIR / "_preview_page_{p}.png"),
    ]
    proc_png = subprocess.run(cmd_png, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc_png.returncode != 0:
        return False, proc_png.stderr.strip() or proc_png.stdout.strip() or "Erreur rendu PNG", 0

    pages = sorted(DATA_DIR.glob("_preview_page_*.png"))
    return True, "OK", len(pages)


def extract_text_from_file(filename: str, raw_bytes: bytes) -> str:
    ext = Path(filename).suffix.lower()
    if ext in (".txt", ".md"):
        return raw_bytes.decode("utf-8", errors="replace")

    if ext == ".docx":
        with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
            xml_bytes = zf.read("word/document.xml")
        root = ET.fromstring(xml_bytes)
        paragraphs = []
        for p in root.iter():
            if p.tag.endswith("}p"):
                texts = [t.text for t in p.iter() if t.tag.endswith("}t") and t.text]
                line = "".join(texts).strip()
                if line:
                    paragraphs.append(line)
        return "\n".join(paragraphs)

    if ext == ".pdf":
        # 1. Essai pypdf
        try:
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(raw_bytes))
            return "\n".join((page.extract_text() or "") for page in reader.pages)
        except ImportError:
            pass
        # 2. Essai PyMuPDF (fitz)
        try:
            import fitz
            doc = fitz.open(stream=raw_bytes, filetype="pdf")
            return "\n".join(page.get_text() for page in doc)
        except ImportError:
            pass
        raise RuntimeError(
            "Aucun lecteur PDF disponible (installez pypdf avec: pip install pypdf)."
        )

    raise ValueError(f"Format non supporté : {ext} (utilisez PDF, DOCX, TXT ou JSON).")


def parse_cv_text_locally(text: str) -> dict:
    """Parseur heuristique hors-ligne pour pre-remplir un CV depuis du texte brut."""
    cv = create_blank_cv("fr")
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return cv

    # Extraction email / telephone / liens
    email_match = re.search(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}", text)
    phone_match = re.search(r"(?:\+?\d{1,3}[\s.-]?)?(?:\(0\)|0)?[1-9](?:[\s.-]?\d{2}){4}", text)
    url_matches = re.findall(r"(?<![@\w.-])(?:https?://)?(?:www\.)?(?:linkedin\.com/in/[^\s,|]+|github\.com/[^\s,|]+|[a-zA-Z0-9\-]+\.[a-z]{2,}(?:/[^\s,|]*)?)", text)
    email_domain = email_match.group(0).split("@", 1)[1].lower() if email_match else ""

    contacts = []
    if email_match:
        contacts.append(email_match.group(0))
    if phone_match:
        contacts.append(phone_match.group(0).strip())
    for u in url_matches:
        if "@" not in u and u.lower() != email_domain and u not in contacts and len(u) < 60:
            contacts.append(u)
            if len(contacts) >= 4:
                break
    cv["header"]["contact"] = contacts

    # Nom & titre probables sur les 2 premieres lignes non-contact
    non_contact = [
        ln for ln in lines[:6]
        if "@" not in ln and not re.search(r"\d{2}[\s.-]\d{2}[\s.-]\d{2}", ln)
    ]
    if non_contact:
        cv["header"]["name"] = non_contact[0][:80]
    if len(non_contact) > 1 and len(non_contact[1]) < 100:
        cv["header"]["title"] = non_contact[1]

    # Decoupage en sections connues
    section_patterns = {
        "exp": re.compile(r"^(?:expériences?(?:\s+professionnelles?)?|experience|parcours\s+professionnel)$", re.I),
        "edu": re.compile(r"^(?:formation|formations|éducation|études|education)$", re.I),
        "skills": re.compile(r"^(?:compétences?(?:\s+techniques)?|skills|savoir-faire|expertises?)$", re.I),
        "certs": re.compile(r"^(?:certifications?(?:\s+et\s+langues)?|langues|certifications?\s*&\s*langues|languages)$", re.I),
        "proj": re.compile(r"^(?:projets?(?:\s+personnels)?|projects)$", re.I),
    }

    buckets = {"intro": [], "exp": [], "edu": [], "skills": [], "certs": [], "proj": []}
    current = "intro"
    for ln in lines[2:]:
        clean_hdr = re.sub(r"[:\-–—•|]+", "", ln).strip()
        matched = None
        for key, pat in section_patterns.items():
            if pat.match(clean_hdr):
                matched = key
                break
        if matched:
            current = matched
        else:
            buckets[current].append(ln)

    if buckets["intro"]:
        intro_clean = [ln for ln in buckets["intro"] if ln not in contacts]
        cv["header"]["summary"] = " ".join(intro_clean[:5])

    # Remplissage blocs
    if buckets["exp"]:
        cv["blocks"][0]["items"] = [
            {
                "title": "Expérience importée (à structurer)",
                "subtitle": "",
                "location": "",
                "tag": "",
                "dates": "",
                "context": "",
                "bullets": [{"lead": "", "text": ln.lstrip("•-* ")} for ln in buckets["exp"][:15]],
            }
        ]
    if buckets["skills"]:
        kv_items = []
        for ln in buckets["skills"][:10]:
            if ":" in ln:
                lbl, val = ln.split(":", 1)
                kv_items.append({"label": lbl.strip("•-* "), "value": val.strip()})
            else:
                kv_items.append({"label": "Compétences", "value": ln.lstrip("•-* ")})
        cv["blocks"][1]["items"] = kv_items
    if buckets["edu"]:
        cv["blocks"][2]["items"] = [
            {
                "title": ln.lstrip("•-* "),
                "subtitle": "",
                "location": "",
                "tag": "",
                "dates": "",
                "context": "",
                "bullets": [],
            }
            for ln in buckets["edu"][:8]
        ]
    if buckets["certs"]:
        cv["blocks"][3]["items"] = [ln.lstrip("•-* ") for ln in buckets["certs"][:10]]
    if buckets["proj"]:
        cv["blocks"].append(
            {
                "id": "proj",
                "title": "PROJETS",
                "type": "list",
                "items": [ln.lstrip("•-* ") for ln in buckets["proj"][:8]],
            }
        )
    return cv


def extract_json_from_llm_output(text: str) -> dict:
    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, re.S)
    if fence:
        cleaned = fence.group(1)
    else:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end != -1 and end > start:
            cleaned = cleaned[start : end + 1]
    return json.loads(cleaned)


def call_llm_json(provider: str, api_key: str, model: str, system_prompt: str, user_prompt: str) -> dict:
    provider = (provider or "").strip().lower()
    api_key = (api_key or "").strip()
    if not api_key:
        raise ValueError("Clé API manquante.")
    model = (model or "").strip() or DEFAULT_MODELS.get(provider, "")
    if not model:
        raise ValueError(f"Fournisseur IA inconnu : {provider}")

    if provider in ("openai", "xai"):
        url = (
            "https://api.openai.com/v1/chat/completions"
            if provider == "openai"
            else "https://api.x.ai/v1/chat/completions"
        )
        payload = {
            "model": model,
            "temperature": 0.2,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if provider == "openai":
            payload["response_format"] = {"type": "json_object"}
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        }
        raw_resp = http_post_json(url, payload, headers)
        content = raw_resp["choices"][0]["message"]["content"]
        return extract_json_from_llm_output(content)

    if provider == "google":
        encoded_model = urllib.parse.quote(model, safe="")
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{encoded_model}:generateContent?key={urllib.parse.quote(api_key, safe='')}"
        )
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": 0.2,
                "responseMimeType": "application/json",
            },
        }
        headers = {"Content-Type": "application/json"}
        raw_resp = http_post_json(url, payload, headers)
        parts = raw_resp["candidates"][0]["content"]["parts"]
        content = "".join(p.get("text", "") for p in parts)
        return extract_json_from_llm_output(content)

    if provider == "anthropic":
        url = "https://api.anthropic.com/v1/messages"
        payload = {
            "model": model,
            "max_tokens": 4096,
            "temperature": 0.2,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        }
        headers = {
            "Content-Type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        }
        raw_resp = http_post_json(url, payload, headers)
        blocks = raw_resp.get("content", [])
        content = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
        return extract_json_from_llm_output(content)

    raise ValueError(f"Fournisseur non supporté : {provider}")


def http_post_json(url: str, payload: dict, headers: dict) -> dict:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Erreur API ({e.code}) : {err_body[:400]}")
    except urllib.error.URLError as e:
        raise RuntimeError(f"Erreur réseau : {e.reason}")


SCHEMA_GUIDE = """Format JSON attendu (schema_version: 2) :
{
  "schema_version": 2,
  "lang": "fr" | "en",
  "accent_color": "#1b4965",
  "muted_color": "#4b5563",
  "text_color": "#1f2937",
  "font_size": 8.8,
  "margin_v": 0.9,
  "margin_h": 1.25,
  "header": {
    "name": "Prénom Nom",
    "title": "Titre du poste ciblé",
    "contact": ["email", "téléphone", "ville", "lien"],
    "meta": ["Disponible immédiatement", "Permis B"],
    "summary": "Résumé professionnel percutant (3-4 lignes)",
    "show_photo": false,
    "photo": ""
  },
  "blocks": [
    {
      "id": "exp",
      "title": "EXPÉRIENCES PROFESSIONNELLES",
      "type": "entries",
      "items": [
        {
          "title": "Intitulé du poste",
          "subtitle": "Entreprise",
          "location": "Ville",
          "tag": "CDI / Alternance / Stage",
          "dates": "Mois Année – Mois Année",
          "context": "Courte ligne de contexte optionnelle",
          "bullets": [
            {"lead": "Mot-clé thématique", "text": "Action concrète et résultats mesurés."}
          ]
        }
      ]
    },
    {
      "id": "skills",
      "title": "COMPÉTENCES",
      "type": "key_values",
      "items": [
        {"label": "Catégorie", "value": "Compétence 1, Compétence 2"}
      ]
    },
    {
      "id": "edu",
      "title": "FORMATION",
      "type": "entries",
      "items": [
        {
          "title": "Diplôme",
          "subtitle": "École / Université",
          "location": "",
          "tag": "",
          "dates": "2020 – 2023",
          "context": "Spécialité ou mention",
          "bullets": []
        }
      ]
    },
    {
      "id": "certs",
      "title": "CERTIFICATIONS & LANGUES",
      "type": "list",
      "items": ["Certification — Organisme", "Langues : Français (natif), Anglais (courant)"]
    }
  ]
}"""


class CVLocalHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def _send_json(self, status: int, payload: dict):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_bytes(self, status: int, content_type: str, data: bytes, download_name: str | None = None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        if download_name:
            self.send_header("Content-Disposition", f'attachment; filename="{download_name}"')
        self.end_headers()
        self.wfile.write(data)

    def _read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if length > MAX_UPLOAD_BYTES * 2:
            raise ValueError("Requête trop volumineuse.")
        raw = self.rfile.read(length) if length > 0 else b"{}"
        return json.loads(raw.decode("utf-8"))

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path in ("/", "/index.html"):
            html_file = STATIC_DIR / "index.html"
            self._send_bytes(200, "text/html; charset=utf-8", html_file.read_bytes())
            return

        if path == "/api/blank":
            lang = qs.get("lang", ["fr"])[0]
            self._send_json(200, {"data": create_blank_cv(lang)})
            return

        if path == "/api/cvs":
            ensure_dirs()
            files = sorted(f.name for f in CVS_DIR.glob("*.json") if not f.name.startswith("_"))
            self._send_json(200, {"files": files})
            return

        if path == "/api/cv":
            name = qs.get("name", [""])[0]
            if not name or "/" in name or "\\" in name or name.startswith("_"):
                self._send_json(400, {"error": "Nom de fichier invalide"})
                return
            target = CVS_DIR / name
            if not target.exists():
                self._send_json(404, {"error": "CV introuvable"})
                return
            try:
                raw = json.loads(target.read_text(encoding="utf-8"))
                self._send_json(200, {"name": target.name, "data": normalize_cv_schema(raw)})
            except Exception as e:
                self._send_json(500, {"error": str(e)})
            return

        if path == "/preview/pdf":
            if not PREVIEW_PDF.exists():
                self.send_error(404, "Aucun aperçu généré")
                return
            dl = qs.get("download", ["0"])[0] == "1"
            dl_name = sanitize_name(qs.get("name", ["CV"])[0]) + ".pdf" if dl else None
            self._send_bytes(200, "application/pdf", PREVIEW_PDF.read_bytes(), dl_name)
            return

        if path.startswith("/preview/page/"):
            page_str = path.rsplit("/", 1)[-1]
            if not page_str.isdigit():
                self.send_error(404, "Page invalide")
                return
            img_path = DATA_DIR / f"_preview_page_{int(page_str)}.png"
            if not img_path.exists():
                self.send_error(404, "Image introuvable")
                return
            self._send_bytes(200, "image/png", img_path.read_bytes())
            return

        if path.startswith("/uploads/"):
            fname = Path(path).name
            target = (UPLOADS_DIR / fname).resolve()
            if not str(target).startswith(str(UPLOADS_DIR.resolve())) or not target.exists():
                self.send_error(404, "Image introuvable")
                return
            ext = target.suffix.lower()
            ctype = {
                ".jpg": "image/jpeg",
                ".jpeg": "image/jpeg",
                ".png": "image/png",
                ".webp": "image/webp",
            }.get(ext, "application/octet-stream")
            self._send_bytes(200, ctype, target.read_bytes())
            return

        self.send_error(404, "Not found")

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        try:
            body = self._read_json_body()
        except Exception as e:
            self._send_json(400, {"ok": False, "error": f"Requête invalide : {e}"})
            return

        if path == "/api/save":
            ensure_dirs()
            raw_name = body.get("name", "")
            cv_data = body.get("data")
            if not isinstance(cv_data, dict):
                self._send_json(400, {"ok": False, "error": "Données CV manquantes"})
                return
            safe = sanitize_name(raw_name) + ".json"
            normalized = normalize_cv_schema(cv_data)
            (CVS_DIR / safe).write_text(json.dumps(normalized, ensure_ascii=False, indent=2), encoding="utf-8")
            self._send_json(200, {"ok": True, "name": safe})
            return

        if path == "/api/compile":
            cv_data = body.get("data")
            if not isinstance(cv_data, dict):
                self._send_json(400, {"ok": False, "error": "Données CV manquantes"})
                return
            ensure_dirs()
            normalized = normalize_cv_schema(cv_data)

            saved_name = None
            if body.get("save") and body.get("name"):
                safe = sanitize_name(body["name"]) + ".json"
                (CVS_DIR / safe).write_text(json.dumps(normalized, ensure_ascii=False, indent=2), encoding="utf-8")
                saved_name = safe

            try:
                ok, msg, page_count = compile_cv(normalized)
            except Exception as e:
                self._send_json(500, {"ok": False, "error": str(e)})
                return

            if not ok:
                self._send_json(500, {"ok": False, "error": msg})
                return

            exported_path = None
            if body.get("export"):
                out_base = sanitize_name(body.get("output_name") or body.get("name") or "Mon_CV")
                out_pdf = OUTPUT_DIR / f"{out_base}.pdf"
                shutil.copy2(PREVIEW_PDF, out_pdf)
                exported_path = str(out_pdf)

            ts = int(time.time() * 1000)
            self._send_json(
                200,
                {
                    "ok": True,
                    "pdf_url": f"/preview/pdf?t={ts}",
                    "pages": [f"/preview/page/{i}?t={ts}" for i in range(1, page_count + 1)],
                    "page_count": page_count,
                    "saved_name": saved_name,
                    "exported_path": exported_path,
                },
            )
            return

        if path == "/api/upload-photo":
            ensure_dirs()
            filename = body.get("filename", "photo.jpg")
            b64 = body.get("content_base64", "")
            ext = Path(filename).suffix.lower()
            if ext not in (".jpg", ".jpeg", ".png", ".webp"):
                self._send_json(400, {"ok": False, "error": "Format photo supporté : JPG, PNG ou WEBP."})
                return
            try:
                raw_bytes = base64.b64decode(b64)
            except Exception:
                self._send_json(400, {"ok": False, "error": "Contenu image invalide."})
                return
            if len(raw_bytes) > 5 * 1024 * 1024:
                self._send_json(400, {"ok": False, "error": "Image trop lourde (max 5 Mo)."})
                return
            safe_fname = f"photo_{int(time.time())}{ext}"
            (UPLOADS_DIR / safe_fname).write_bytes(raw_bytes)
            self._send_json(200, {"ok": True, "photo_path": f"/uploads/{safe_fname}"})
            return

        if path == "/api/import-cv":
            filename = body.get("filename", "cv.pdf")
            b64 = body.get("content_base64", "")
            ai_cfg = body.get("ai") or {}
            try:
                raw_bytes = base64.b64decode(b64)
                if len(raw_bytes) > MAX_UPLOAD_BYTES:
                    raise ValueError("Fichier trop lourd (max 10 Mo).")
            except Exception as e:
                self._send_json(400, {"ok": False, "error": f"Fichier invalide : {e}"})
                return

            if Path(filename).suffix.lower() == ".json":
                try:
                    loaded = json.loads(raw_bytes.decode("utf-8"))
                    self._send_json(200, {"ok": True, "data": normalize_cv_schema(loaded), "mode": "json"})
                    return
                except Exception as e:
                    self._send_json(400, {"ok": False, "error": f"JSON invalide : {e}"})
                    return

            try:
                raw_text = extract_text_from_file(filename, raw_bytes)
            except Exception as e:
                self._send_json(400, {"ok": False, "error": str(e)})
                return

            if not raw_text.strip():
                self._send_json(400, {"ok": False, "error": "Aucun texte extractible dans ce fichier."})
                return

            # Si une cle API IA est fournie, extraction structuree par l'IA
            if ai_cfg.get("api_key") and ai_cfg.get("provider"):
                sys_prompt = (
                    "Tu es un extracteur de CV strict. Convertis le texte brut d'un CV en JSON structuré. "
                    "Ne réécris pas, n'invente aucune information absente du texte. Réponds uniquement en JSON valide.\n"
                    + SCHEMA_GUIDE
                )
                usr_prompt = f"Voici le texte extrait de l'ancien CV :\n\n{raw_text[:18000]}"
                try:
                    parsed_cv = call_llm_json(
                        ai_cfg["provider"],
                        ai_cfg["api_key"],
                        ai_cfg.get("model", ""),
                        sys_prompt,
                        usr_prompt,
                    )
                    self._send_json(200, {"ok": True, "data": normalize_cv_schema(parsed_cv), "mode": "ai"})
                    return
                except Exception as e:
                    # Repli sur le parseur local en avertissant
                    parsed_local = parse_cv_text_locally(raw_text)
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "data": parsed_local,
                            "mode": "local_fallback",
                            "warning": f"Extraction IA échouée ({e}), extraction locale utilisée.",
                        },
                    )
                    return

            parsed_local = parse_cv_text_locally(raw_text)
            self._send_json(200, {"ok": True, "data": parsed_local, "mode": "local"})
            return

        if path == "/api/ai-generate":
            provider = body.get("provider", "")
            api_key = body.get("api_key", "")
            model = body.get("model", "")
            job_offer = (body.get("job_offer") or "").strip()
            target_lang = body.get("lang", "fr")
            instructions = (body.get("instructions") or "").strip()
            source_cv = body.get("source_cv") or create_blank_cv(target_lang)

            if not job_offer:
                self._send_json(400, {"ok": False, "error": "Veuillez coller une offre d'emploi."})
                return

            lang_label = "anglais" if target_lang == "en" else "français"
            sys_prompt = (
                "Tu es un expert RH et spécialiste ATS. Ta mission est d'adapter le CV source d'un candidat "
                f"à une offre d'emploi donnée, en {lang_label}, sur 1 page A4 lisible et optimisée ATS.\n"
                "RÈGLES STRICTES :\n"
                "1. N'invente JAMAIS de faux diplômes, fausses entreprises, fausses dates ou compétences absentes du profil source.\n"
                "2. Adapte le titre du poste, l'accroche, la formulation des missions et l'ordre des compétences pour aligner le vocabulaire avec l'offre.\n"
                "3. Si le CV source est presque vide, structure un brouillon cohérent avec les informations disponibles sans inventer d'expériences.\n"
                "4. Réponds UNIQUEMENT avec un objet JSON valide respectant exactement ce schéma :\n"
                + SCHEMA_GUIDE
            )

            clean_source = normalize_cv_schema(source_cv)
            saved_photo = clean_source["header"].get("photo", "")
            saved_show_photo = clean_source["header"].get("show_photo", False)
            saved_accent = clean_source.get("accent_color", "#1b4965")
            saved_muted = clean_source.get("muted_color", "#4b5563")
            saved_text = clean_source.get("text_color", "#1f2937")

            usr_prompt = (
                f"Langue cible : {target_lang}\n"
                + (f"Consignes supplémentaires : {instructions}\n\n" if instructions else "\n")
                + "=== PROFIL SOURCE DU CANDIDAT (JSON) ===\n"
                + json.dumps(clean_source, ensure_ascii=False, indent=2)[:16000]
                + "\n\n=== OFFRE D'EMPLOI ===\n"
                + job_offer[:12000]
            )

            try:
                generated = call_llm_json(provider, api_key, model, sys_prompt, usr_prompt)
                result_cv = normalize_cv_schema(generated)
                result_cv["lang"] = "en" if target_lang == "en" else "fr"
                result_cv["accent_color"] = saved_accent
                result_cv["muted_color"] = saved_muted
                result_cv["text_color"] = saved_text
                result_cv["header"]["photo"] = saved_photo
                result_cv["header"]["show_photo"] = saved_show_photo
                self._send_json(200, {"ok": True, "data": result_cv})
            except Exception as e:
                self._send_json(500, {"ok": False, "error": str(e)})
            return

        self.send_error(404, "Not found")


def main():
    parser = argparse.ArgumentParser(description="CVlocal - Éditeur de CV ATS local")
    parser.add_argument("--port", type=int, default=int(os.environ.get("CVLOCAL_PORT", "8765")))
    parser.add_argument("--no-browser", action="store_true", help="Ne pas ouvrir le navigateur automatiquement")
    args = parser.parse_args()

    ensure_dirs()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), CVLocalHandler)

    local_url = f"http://127.0.0.1:{args.port}"
    print("=" * 52)
    print("  CVlocal - Editeur de CV ATS-friendly")
    print("=" * 52)
    print(f"  URL locale  : {local_url}")
    print(f"  Donnees     : {DATA_DIR}")
    print("  Fermez cette fenetre (ou Ctrl+C) pour arreter.")
    print("=" * 52)
    sys.stdout.flush()

    if not args.no_browser:
        threading.Timer(0.7, lambda: webbrowser.open(local_url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nArret de CVlocal.")
        server.server_close()


if __name__ == "__main__":
    main()
