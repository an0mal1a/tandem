"""Secuencia de primer contacto: formato del borrador, firma, pie legal y fechas.

El redactor (agente outreach-writer) deja prospects/<slug>/outreach/secuencia-AAAA-MM-DD.md:

    # Secuencia de contacto: Nombre

    Para: info@negocio.com
    Ángulo: ...
    Lector: ...

    ## Email 1 · día 0
    Asuntos:
    1. ...
    2. ...
    3. ...

    Cuerpo:
    Hola, equipo de ...:
    ...

    ## Email 2 · día 4
    Cuerpo:
    ...

    ## Email 3 · día 11 · cierre
    Cuerpo:
    ...

    ## WhatsApp (opcional)
    ...

    ---
    ## Notas internas (no se envían)

Si el negocio no publica email pero tiene un móvil, el borrador lleva «Canal: whatsapp» y solo la
sección «## WhatsApp» (un mensaje). Ver playbooks/whatsapp-style.md. Para un mensaje directo por
Instagram o Facebook: «Canal: instagram» (o facebook), «Para:» con el enlace al perfil y la sección
«## Mensaje por redes». Ver playbooks/social-style.md.

El cuerpo NO lleva firma ni línea de baja: las añade la herramienta al enviar
(config/outreach.yaml; si la firma tiene versión HTML, el email sale en texto + HTML). En
WhatsApp tampoco: la bandeja añade la línea de procedencia y de «no vuelvo a escribir». También
se leen los borradores antiguos (email-*.md, un solo email).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from html import escape
from pathlib import Path

import yaml

import common
import phones
import social

STEP_RX = re.compile(r"^##\s+Email\s+(\d+)\s*[·\-–|]\s*d[ií]a\s+(\d+)(.*)$", re.I)
HEADER_RX = re.compile(r"^(Para|Ángulo|Angulo|Lector|Canal|Objetivo)\s*:\s*(.+)$", re.I)
SIGNOFF_RX = re.compile(r"^\s*(un saludo|saludos|un abrazo|gracias|atentamente)\b", re.I)
EMAIL_RX = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
CHANNELS = ("email", "whatsapp", "social")
# Los que envía Pablo a mano desde su móvil o su cuenta: la bandeja abre el chat y él lo marca.
MANUAL_CHANNELS = ("whatsapp", "social")
CHANNEL_LABELS = {"email": "Email", "whatsapp": "WhatsApp", "social": "Redes"}
SOCIAL_RX = re.compile(r"instagram|facebook|redes|red social|messenger|\bdm\b", re.I)
# Línea final de todo WhatsApp comercial (procedencia del número y cómo pedir que no se escriba
# más). Se usa si config/outreach.yaml no trae sender.whatsapp_footer.
WHATSAPP_FOOTER = "He visto este número en {source}. Si no os interesa, decídmelo y no vuelvo a escribiros."
# Línea final de un mensaje directo por Instagram o Facebook (sender.social_footer). No dice de
# dónde sale el contacto: le escribes a su propio perfil.
SOCIAL_FOOTER = "Si no os interesa, decídmelo y no vuelvo a escribiros."
# Objetivo del primer contacto (lo que busca el redactor). Se usan si config/outreach.yaml no trae
# «objectives». Cada uno: label, goal (instrucciones para quien redacta), intro (puede presentarse
# al empezar) y words (longitudes que sustituyen a las generales: first, followup, whatsapp).
DEFAULT_OBJECTIVES = {
    "boceto": {
        "label": "Mejoras y boceto gratis",
        "goal": "Preséntate en una frase adaptada a su sector («Soy Pablo, diseño webs para empresas de eventos y "
                "bodas») y di algo bueno y concreto de su negocio que sea verdad. Cuenta lo que se puede mejorar (hasta "
                "3 hechos probados) como lo vive su cliente y lo que le obliga a hacer («quien llega desde el teléfono "
                "tiene que bajar para ver vuestros servicios»), y por qué importa en su negocio, con prudencia («con "
                "una pareja que decide en pocos segundos, eso puede costaros consultas»). Después, la solución que ya "
                "has pensado, que responde a eso mismo («He pensado en una portada móvil que muestre...»), y ofrece "
                "mandarles un boceto sin ningún compromiso, con el plazo del perfil si lo hay. Termina con una pregunta "
                "corta de sí («¿Os lo envío?»). Nada de «he apuntado unas cosas» ni de mandar notas. Sin precios ni "
                "presupuestos.",
        "intro": True,
        "words": {"first": [50, 120], "whatsapp": [20, 60], "social": [20, 55]},
    },
    "contacto": {
        "label": "Contacto inicial",
        "goal": "Conseguir una respuesta y abrir conversación, sin vender todavía. Cuenta un hecho probado de su web "
                "o su ficha y ofrece algo pequeño y útil (unas notas, un vídeo corto). No digas que vendes webs ni "
                "hables de precios o presupuestos.",
    },
    "venta": {
        "label": "Venta directa",
        "goal": "Que quede claro desde el principio quién eres y qué les propones hacer. Preséntate en una frase, "
                "cuenta lo que has visto (un hecho probado), lo que harías tú en concreto y ofrece un boceto o una "
                "propuesta sin compromiso. Habla de lo que harías, no de lo que está mal en lo suyo.",
        "intro": True,
        "words": {"first": [50, 120], "whatsapp": [20, 60], "social": [20, 55]},
    },
}


@dataclass
class Step:
    number: int
    day: int
    body: str
    subjects: list[str] = field(default_factory=list)
    closing: bool = False


@dataclass
class Sequence:
    to: str = ""
    angle: str = ""
    reader: str = ""
    steps: list[Step] = field(default_factory=list)
    whatsapp: str = ""
    social: str = ""
    notes: str = ""
    legacy: bool = False
    channel: str = "email"
    phone: str = ""
    profile: str = ""
    objective: str = ""


def load_outreach() -> dict:
    return yaml.safe_load(common.config_file("outreach.yaml").read_text(encoding="utf-8")) or {}


DEFAULT_INTRO = "hago webs y programas a medida"


def identity(cfg: dict) -> tuple[str, str]:
    """(nombre de pila, qué hace) de quien escribe, para presentarse: sender.name y sender.intro."""
    sender = cfg.get("sender") or {}
    name = str(sender.get("name") or "").strip().split(" ")[0] or "yo"
    return name, " ".join(str(sender.get("intro") or DEFAULT_INTRO).split())


def objectives(cfg: dict) -> dict[str, dict]:
    """Objetivos de primer contacto de config/outreach.yaml (o los de serie), por clave."""
    found = cfg.get("objectives")
    if isinstance(found, dict):
        found = {str(k).strip().lower(): v for k, v in found.items() if isinstance(v, dict)}
    return found or DEFAULT_OBJECTIVES


def objective(cfg: dict, key: str | None = "") -> tuple[str, dict]:
    """(clave, objetivo). Acepta la clave o el nombre («venta» o «Venta directa»); si no existe, el de
    writer.objective y, si tampoco, el primero."""
    options = objectives(cfg)
    wanted = " ".join(str(key or "").split()).lower()
    for name, item in options.items():
        if wanted and wanted in (name, str(item.get("label") or "").lower()):
            return name, item
    default = str((cfg.get("writer") or {}).get("objective") or "").strip().lower()
    name = default if default in options else next(iter(options))
    return name, options[name]


def with_objective(cfg: dict, key: str | None = "") -> dict:
    """cfg con las longitudes del objetivo (words) encima de las generales."""
    words = objective(cfg, key)[1].get("words") or {}
    if not words:
        return cfg
    return {**cfg, "words": {**(cfg.get("words") or {}), **words}}


def _public_part(text: str) -> tuple[str, str]:
    """Separa lo que se puede enviar de las notas internas (desde una línea '---')."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.strip() == "---" or re.match(r"^##\s+(notas internas|respaldo)", line, re.I):
            return "\n".join(lines[:i]), "\n".join(lines[i:])
    return text, ""


def _strip_signoff(body: str) -> str:
    lines = body.strip().splitlines()
    for i, line in enumerate(lines):
        if SIGNOFF_RX.match(line):
            return "\n".join(lines[:i]).strip()
    return body.strip()


def _subjects(block: str) -> list[str]:
    return [re.sub(r"^\s*\d+[.)]\s*", "", line).strip() for line in block.splitlines()
            if re.match(r"^\s*\d+[.)]\s*\S", line)]


def parse(text: str) -> Sequence:
    public, notes = _public_part(text)
    has_steps = any(STEP_RX.match(line.strip()) for line in public.splitlines())
    if not has_steps and re.search(r"^##\s+Cuerpo", public, re.M | re.I):
        return parse_legacy(text)
    seq = Sequence(notes=notes)
    current: dict | None = None
    blocks: list[dict] = []
    section = None
    for raw in public.splitlines():
        line = raw.rstrip()
        step = STEP_RX.match(line.strip())
        if step:
            current = {"number": int(step.group(1)), "day": int(step.group(2)),
                       "closing": "cierre" in step.group(3).lower(), "subjects": "", "body": ""}
            blocks.append(current)
            section = None
            continue
        if line.startswith("## "):
            current = None
            title = line.lower()
            section = "whatsapp" if "whatsapp" in title else ("social" if SOCIAL_RX.search(title) else None)
            continue
        if current is None:
            if section == "whatsapp":
                seq.whatsapp += line + "\n"
            elif section == "social":
                seq.social += line + "\n"
            elif header := HEADER_RX.match(line.strip()):
                key, value = header.group(1).lower(), header.group(2).strip()
                if key == "para":
                    found = EMAIL_RX.search(value)
                    seq.to = found.group(0).lower() if found else ""
                    seq.profile = "" if found else social.normalize(value)
                    seq.phone = "" if found or seq.profile else phones.normalize(value)
                elif key == "canal":
                    lowered = value.lower()
                    seq.channel = ("whatsapp" if "whatsapp" in lowered else
                                   "social" if SOCIAL_RX.search(lowered) else "email")
                elif key == "objetivo":
                    seq.objective = value
                elif key.startswith("ángulo") or key.startswith("angulo"):
                    seq.angle = value
                elif key == "lector":
                    seq.reader = value
            continue
        stripped = line.strip()
        if re.match(r"^asuntos?\s*:", stripped, re.I):
            section = "subjects"
            rest = stripped.split(":", 1)[1].strip()
            if rest:
                current["subjects"] += "1. " + rest + "\n"
            continue
        if re.match(r"^cuerpo\s*:", stripped, re.I):
            section = "body"
            rest = stripped.split(":", 1)[1].strip()
            if rest:
                current["body"] += rest + "\n"
            continue
        if section in ("subjects", "body"):
            current[section] += line + "\n"
    for block in blocks:
        seq.steps.append(Step(block["number"], block["day"], _strip_signoff(block["body"]),
                              _subjects(block["subjects"]), block["closing"]))
    seq.steps.sort(key=lambda s: s.number)
    seq.whatsapp = seq.whatsapp.strip()
    seq.social = seq.social.strip()
    if not seq.steps and seq.channel == "email":
        seq.channel = "whatsapp" if seq.whatsapp else ("social" if seq.social else "email")
    return seq


def parse_legacy(text: str) -> Sequence:
    """Borrador antiguo: '## Asuntos', '## Cuerpo' y la firma escrita a mano."""
    public, notes = _public_part(text)
    sections: dict[str, str] = {}
    current = None
    header = ""
    for line in public.splitlines():
        if line.startswith("## "):
            current = line[3:].strip().lower()
            sections[current] = ""
        elif current is not None:
            sections[current] += line + "\n"
        else:
            header += line + "\n"
    body = next((v for k, v in sections.items() if k.startswith("cuerpo")), "")
    subjects = _subjects(next((v for k, v in sections.items() if k.startswith("asunto")), ""))
    whatsapp = next((v for k, v in sections.items() if "whatsapp" in k), "")
    to = EMAIL_RX.search(next((l for l in header.splitlines() if l.lower().startswith("para:")), ""))
    angle = next((l.split(":", 1)[1].strip() for l in header.splitlines() if l.lower().startswith(("ángulo:", "angulo:"))), "")
    return Sequence(to=to.group(0).lower() if to else "", angle=angle,
                    steps=[Step(1, 0, _strip_signoff(body), subjects)] if body.strip() else [],
                    whatsapp=whatsapp.strip(), notes=notes, legacy=True)


def latest_draft(slug: str) -> Path | None:
    folder = common.prospect_dir(slug) / "outreach"
    if not folder.is_dir():
        return None
    sequences = sorted(folder.glob("secuencia-*.md"))
    if sequences:
        return sequences[-1]
    emails = sorted(folder.glob("email-*.md"))
    return emails[-1] if emails else None


SIGNATURES = {"completa": ("signature", "signature_html"), "corta": ("short_signature", "short_signature_html")}
SIGNATURE_LABELS = {"": "Sin firma", "corta": "Firma corta", "completa": "Firma completa"}
UNSAFE_TAGS = ("script", "iframe", "object", "embed", "form", "input", "button", "textarea", "select", "link", "meta",
               "base", "frame", "frameset", "applet", "noscript")


def signature(cfg: dict, kind: str) -> tuple[str, str]:
    """(texto, html) de la firma «completa» o «corta» de config/outreach.yaml. Sin texto, se saca del HTML."""
    if kind not in SIGNATURES:
        return "", ""
    sender = cfg.get("sender") or {}
    text_key, html_key = SIGNATURES[kind]
    html = str(sender.get(html_key) or "").strip()
    text = str(sender.get(text_key) or "").strip() or (html_to_text(html) if html else "")
    return text or str(sender.get("name") or "").strip(), html


# La carta HTML: el cuerpo en una columna de 560 px (el ancho de la tarjeta de la firma), con la letra de la
# firma y mucho aire. Todo con estilos en línea y tablas (Gmail ignora <style>; Outlook solo respeta
# tablas) y sin fuentes web: cada cliente usa la primera de la lista que tenga y nadie pide nada a terceros.
LETTER_FONT = "Gantari,'Helvetica Neue',Helvetica,Arial,sans-serif"
LETTER_WIDTH = 560
LETTER_INK = "#1c1b19"      # casi negro, cálido como la tarjeta de la firma
LETTER_MUTED = "#8a857c"    # el pie legal
LETTER_P = "margin:0 0 16px;"


def letter_html(body: str, closing: str, signature_html: str, footer: str) -> str:
    """El email en HTML como una carta: cuerpo, despedida, firma y pie, alineados en la misma columna."""
    text = f"font-family:{LETTER_FONT};font-size:16px;line-height:26px;color:{LETTER_INK};"
    rows = [f'<tr><td style="{text}">\n{text_to_html(body, LETTER_P)}'
            + (f'\n<p style="margin:26px 0 20px;">{escape(closing)}</p>' if closing else "")
            + "\n</td></tr>"]
    rows.append(f"<tr><td>{signature_html}</td></tr>")
    if footer:
        rows.append(f'<tr><td style="padding-top:22px;font-family:{LETTER_FONT};font-size:12px;line-height:18px;'
                    f'color:{LETTER_MUTED};">{escape(footer)}</td></tr>')
    return ('<!doctype html>\n<html lang="es"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta name="color-scheme" content="light"><meta name="supported-color-schemes" content="light">'
            '<title></title></head>\n'
            '<body style="margin:0;padding:0;background-color:#ffffff;">\n'
            '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
            'style="background-color:#ffffff;"><tr><td style="padding:28px 20px 36px;">\n'
            # Outlook (Word) no entiende max-width: le basta el align; los demás encogen la columna en el móvil.
            f'<table role="presentation" width="100%" align="left" cellpadding="0" cellspacing="0" border="0" '
            f'style="width:100%;max-width:{LETTER_WIDTH}px;">\n'
            + "\n".join(rows)
            + "\n</table>\n</td></tr></table>\n</body></html>\n")


def render(body: str, kind: str, cfg: dict, source: str | None = "vuestra web", signoff: bool = True) -> tuple[str, str]:
    """Texto y HTML de lo que se envía: cuerpo, despedida, firma y pie legal.

    `kind` es la firma (completa, corta o vacío). Sin `source` no lleva pie. Solo hay HTML si la
    firma elegida tiene versión HTML: entonces el email sale en texto + HTML (la carta de letter_html)
    con el mismo cuerpo."""
    sig_text, sig_html = signature(cfg, kind)
    sender = cfg.get("sender") or {}
    footer = (str(sender.get("footer") or "").format(source=source or "vuestra web").strip()
              if source is not None else "")
    closing = "Un saludo," if signoff and sig_text else ""
    parts = [body.strip()]
    if sig_text:
        parts.append(f"{closing}\n{sig_text}" if closing else sig_text)
    if footer:
        parts.append(footer)
    text = "\n\n".join(p for p in parts if p) + "\n"
    if not sig_html:
        return text, ""
    return text, letter_html(body, closing, sig_html, footer)


def render_whatsapp(body: str, cfg: dict, source: str = "vuestra ficha de Google") -> str:
    """Lo que se pega en WhatsApp: el mensaje y, aparte, de dónde sale el número y cómo cortar."""
    footer = str((cfg.get("sender") or {}).get("whatsapp_footer") or WHATSAPP_FOOTER)
    footer = footer.format(source=source or "vuestra ficha de Google").strip()
    return "\n\n".join(p for p in (body.strip(), footer) if p)


def render_social(body: str, cfg: dict, source: str = "") -> str:
    """Lo que se pega en el chat de Instagram o Facebook: el mensaje y la línea para cortar.
    {source} en el pie es la red («Instagram» o «Facebook»)."""
    footer = str((cfg.get("sender") or {}).get("social_footer") or SOCIAL_FOOTER)
    try:
        footer = footer.format(source=source if source in ("Instagram", "Facebook") else "redes").strip()
    except (KeyError, IndexError, ValueError):
        footer = footer.strip()
    return "\n\n".join(p for p in (body.strip(), footer) if p)


def render_manual(kind: str, body: str, cfg: dict, source: str = "") -> str:
    """Texto final de un mensaje que envía Pablo a mano (WhatsApp o redes)."""
    if kind == "social":
        return render_social(body, cfg, source)
    return render_whatsapp(body, cfg, source or "vuestra ficha de Google")


def compose(body: str, step: int, cfg: dict, source: str = "vuestra web") -> str:
    """Cuerpo + despedida + firma + pie legal (procedencia y baja), en texto."""
    return render(body, "completa" if step == 1 else "corta", cfg, source)[0]


def text_to_html(text: str, style: str = "") -> str:
    paragraphs = [p.strip("\n") for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]
    attr = f' style="{style}"' if style else ""
    return "\n".join(f"<p{attr}>{escape(p).replace(chr(10), '<br>')}</p>" for p in paragraphs)


def html_to_text(html: str) -> str:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    for br in soup.find_all("br"):
        br.replace_with("\n")
    for block in soup.find_all(["p", "div", "tr", "li", "table"]):
        block.insert_after("\n")
    lines = [" ".join(line.split()) for line in soup.get_text().split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def clean_html(html: str) -> tuple[str, list[str]]:
    """Firma HTML sin scripts, formularios ni eventos. Devuelve (html, avisos)."""
    from bs4 import BeautifulSoup

    if not html.strip():
        return "", []
    soup = BeautifulSoup(html, "html.parser")
    notes: list[str] = []
    removed = sorted({tag.name for tag in soup.find_all(UNSAFE_TAGS)})
    for tag in soup.find_all(UNSAFE_TAGS):
        tag.decompose()
    if removed:
        notes.append(f"se han quitado etiquetas que no van en un email: {', '.join(removed)}.")
    for tag in soup.find_all(True):
        for attr in list(tag.attrs):
            value = str(tag.attrs[attr]).strip().lower()
            if attr.lower().startswith("on") or (attr.lower() in ("href", "src", "action", "background")
                                                 and value.startswith(("javascript:", "vbscript:"))) or (
                    attr.lower() in ("href", "action") and value.startswith("data:")):
                del tag.attrs[attr]
    for img in soup.find_all("img"):
        src = str(img.get("src") or "")
        size = [str(img.get(a) or "") for a in ("width", "height")]
        if any(s.strip().rstrip("px") in ("0", "1", "2") for s in size if s):
            notes.append("hay una imagen de 1 píxel: suele ser un píxel de seguimiento. Quítala.")
        if src.startswith("data:"):
            notes.append("hay imágenes incrustadas (data:): Gmail no las muestra. Súbelas a tu web y enlázalas.")
        elif src.startswith("http://"):
            notes.append("hay imágenes por http: muchos clientes las bloquean. Usa https.")
        elif src and not src.startswith("https://"):
            notes.append(f"la imagen «{src[:60]}» no es una URL pública (https://...): no se verá.")
        if not img.get("alt"):
            notes.append("hay imágenes sin texto alternativo (alt): se ven vacías cuando el cliente las bloquea.")
    return str(soup).strip(), list(dict.fromkeys(notes))


def next_send_day(start: date, weekdays: list[int] | None) -> date:
    weekdays = weekdays or [0, 1, 2, 3, 4]
    day = start
    for _ in range(8):
        if day.weekday() in weekdays:
            return day
        day += timedelta(days=1)
    return start


def due_date(sent: date | datetime, offset_days: int, weekdays: list[int] | None = None) -> date:
    base = sent.date() if isinstance(sent, datetime) else sent
    return next_send_day(base + timedelta(days=offset_days), weekdays)
