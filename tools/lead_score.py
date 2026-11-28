"""Puntuación del prospecto (0-100): ¿merece la pena revisarlo y analizarlo a fondo?

    sector (35)          encaje con lo que vendo: nivel A, B o C de config/ibiza.yaml
    actividad (25)       reseñas, valoración, ficha verificada, fotos y horario
    hueco digital (30)   estado de su web: sin web, web nueva, mejoras, por valorar, mantener
    contacto (10)        email publicado, teléfono, web propia y que no sea una cadena

Penalizaciones que se anotan para el revisor IA:
    - Se anuncia también como competencia (diseño web, software...): -15 en sector.
    - Su sector sale solo de una categoría secundaria: la mitad de los puntos de sector.

Antes de revisar la web, `prescreen` calcula el máximo que podría sacar el negocio. Si ni
con la peor web llegaría a la banda «templado», se descarta sin descargar nada.
"""
from __future__ import annotations

from fnmatch import fnmatch
from math import log1p

from discovery import Business

MAX = {"sector": 35, "activity": 25, "gap": 30, "contact": 10}
GAP = {"redesign": 30, "no_website": 27, "improve": 20, "unverified": 18, "keep": 6}
GAP_KEEP_SOFTWARE = 12
COMPETITOR_PENALTY = 15
BANDS = (("hot", "Caliente"), ("warm", "Templado"), ("cold", "Frío"), ("skip", "Fuera de perfil"))


def band_for(score: int, settings: dict) -> str:
    rules = settings.get("scoring", {})
    if score >= rules.get("hot", 80):
        return "hot"
    if score >= rules.get("warm", 60):
        return "warm"
    return "cold"


def excluded(category: str, settings: dict) -> bool:
    return any(fnmatch(category, pattern) for pattern in settings.get("exclude_categories") or [])


def competitor_categories(business: Business, settings: dict) -> list[str]:
    """Categorías (también secundarias) que lo convierten en competencia directa."""
    patterns = settings.get("competitor_categories") or []
    return [c for c in business.category_ids if any(fnmatch(c, p) for p in patterns)]


def main_sector_match(business: Business, settings: dict) -> bool:
    categories = [c for c in business.category_ids if c]
    return not categories or any(categories[0] in s["categories"] for s in settings["sectors"].values())


def classify(business: Business, settings: dict) -> tuple[str, dict, str]:
    """Sector que le corresponde por su categoría principal, o el motivo de descarte."""
    sectors = settings["sectors"]
    categories = [c for c in business.category_ids if c]
    main = categories[0] if categories else ""
    if main and excluded(main, settings):
        return "", {}, f"Su categoría principal ({business.category or main}) queda fuera del perfil."
    for key, sector in sectors.items():
        if main and main in sector["categories"]:
            return key, sector, ""
    if business.sector in sectors:
        return business.sector, sectors[business.sector], ""
    for category in categories[1:]:
        for key, sector in sectors.items():
            if category in sector["categories"]:
                return key, sector, ""
    if business.source == "csv":
        return "", {}, ""
    return "", {}, "Ninguna de sus categorías encaja con los sectores del perfil."


def _part(key: str, label: str, points: int, detail: str) -> dict:
    return {"key": key, "label": label, "points": max(0, min(points, MAX[key])), "max": MAX[key], "detail": detail}


def _sector_part(business: Business, key: str, sector: dict, settings: dict) -> dict:
    tiers = settings.get("tiers") or {"A": 35, "B": 24, "C": 12}
    if not sector:
        return _part("sector", "Sector", tiers.get("B", 24), "Lista manual sin sector: el encaje está por confirmar.")
    tier = sector.get("tier", "C")
    points = tiers.get(tier, 0)
    detail = f"{sector.get('label', key)} (nivel {tier})"
    if business.source != "csv" and not main_sector_match(business, settings):
        points //= 2
        detail += f", deducido de una categoría secundaria: su actividad principal es {business.category or 'otra'}"
    rivals = competitor_categories(business, settings)
    if rivals:
        points -= COMPETITOR_PENALTY
        detail += f"; también se anuncia como {', '.join(rivals)} (posible competencia)"
    return _part("sector", "Sector", points, detail + ".")


def _activity_part(business: Business, sector: dict) -> dict:
    full = max(int(sector.get("reviews_full") or 60), 1)
    reviews = round(15 * min(1.0, log1p(business.reviews) / log1p(full)))
    rating = 0
    if business.reviews >= 5:
        rating = 4 if business.rating >= 4.5 else 3 if business.rating >= 4.0 else 1 if business.rating >= 3.5 else 0
    photos = 2 if business.photos >= 10 else 1 if business.photos >= 3 else 0
    points = reviews + rating + (3 if business.claimed else 0) + photos + (1 if business.has_hours else 0)
    detail = [f"{business.reviews} reseñas" if business.reviews else "Sin reseñas"]
    if business.rating and business.reviews >= 5:
        detail.append(f"valoración {business.rating:.1f}".replace(".", ","))
    if business.claimed:
        detail.append("ficha verificada")
    if business.photos:
        detail.append(f"{business.photos} fotos")
    if business.has_hours:
        detail.append("publica horario")
    return _part("activity", "Actividad", points, ", ".join(detail).capitalize() + ".")


def _contact_part(business: Business, website: bool, chain: bool, email: bool | None = None) -> dict:
    """email: True/False si ya se escaneó la web; None antes de escanear (se cuenta como posible)."""
    points = (2 if business.phone else 0) + (2 if website else 0) + (0 if chain else 3) + (3 if email is not False else 0)
    detail = ["email publicado" if email else ("email por buscar" if email is None else "sin email publicado"),
              "teléfono" if business.phone else "sin teléfono en la ficha",
              "web propia" if website else "sin web propia confirmada",
              "cadena: decide la central" if chain else "independiente"]
    return _part("contact", "Contacto", points, ", ".join(detail).capitalize() + ".")


def _gap_part(status: str, sector: dict, renewal_score: int | None, settings: dict | None = None) -> dict:
    # El primer elemento de offer es lo que más le vendería. Si es software, una web que
    # está bien no le quita todo el interés.
    software = (sector.get("offer") or ["web"])[0] == "software"
    if status == "keep":
        points = GAP_KEEP_SOFTWARE if software else GAP["keep"]
        detail = ("La web está bien; el interés está en el software a medida." if software
                  else "La web está bien y no hay mucho que venderle.")
    else:
        points = {**GAP, **((settings or {}).get("scoring", {}).get("gap_points") or {})}.get(status, 0)
        detail = {
            "redesign": "Candidata a web nueva",
            "no_website": "No tiene web propia: solo ficha, redes o portales",
            "improve": "Su web necesita mejoras concretas",
            "unverified": "Web por valorar: la mira el revisor IA con las capturas",
        }.get(status, "Sin valorar")
        if renewal_score is not None and status in {"redesign", "improve"}:
            detail += f" (renovación {renewal_score}/100)"
        detail += "."
    return _part("gap", "Hueco digital", points, detail)


def _active(business: Business) -> bool:
    return business.source == "csv" or business.reviews >= 3 or business.claimed or business.has_hours


def _base(business: Business, settings: dict, chain: bool) -> dict:
    key, sector, reason = classify(business, settings)
    lead = {"sector": key, "sector_label": sector.get("label", ""), "tier": sector.get("tier", ""),
            "pitch": sector.get("pitch", ""), "offer": list(sector.get("offer") or []),
            "skip_reason": reason, "notes": [], "parts": []}
    if business.seasonal:
        lead["notes"].append("Cerrado por temporada: buen momento para preparar la web de la próxima.")
    if chain:
        lead["notes"].append("El mismo nombre aparece en varias fichas: puede ser una cadena.")
    rivals = competitor_categories(business, settings)
    lead["competitor"] = bool(rivals)
    if rivals:
        lead["notes"].append("Se anuncia también como " + ", ".join(rivals) + ": puede hacer webs él mismo.")
    if not reason:
        lead["parts"] = [_sector_part(business, key, sector, settings), _activity_part(business, sector)]
    return lead


def _finish(lead: dict, settings: dict) -> dict:
    lead["score"] = sum(part["points"] for part in lead["parts"]) if not lead["skip_reason"] else 0
    lead["band"] = "skip" if lead["skip_reason"] else band_for(lead["score"], settings)
    return lead


def prescreen(business: Business, settings: dict, chain: bool = False) -> dict:
    """Puntuación sin revisar la web. `skip_reason` vacío significa que merece revisarla."""
    lead = _base(business, settings, chain)
    if lead["skip_reason"]:
        return _finish(lead, settings)
    if not _active(business):
        lead["skip_reason"] = "La ficha no muestra actividad: menos de 3 reseñas, sin verificar y sin horario."
        return _finish(lead, settings)
    contact = _contact_part(business, True, chain, None)
    best = sum(part["points"] for part in lead["parts"]) + contact["points"] + MAX["gap"]
    warm = settings.get("scoring", {}).get("warm", 60)
    if best < warm and business.source != "csv":
        lead["skip_reason"] = f"Aunque su web estuviera en el peor estado, no llegaría a {warm} puntos (máximo {best})."
    lead["parts"].append(_contact_part(business, bool(business.url), chain))
    return _finish(lead, settings)


def score(business: Business, review: dict, settings: dict, chain: bool = False) -> dict:
    """Puntuación final con el resultado de la revisión de la web."""
    lead = _base(business, settings, chain)
    if lead["skip_reason"]:
        return _finish(lead, settings)
    _, sector, _ = classify(business, settings)
    status = review.get("status", "unverified")
    website = status in {"redesign", "improve", "keep", "unverified"} and bool(review.get("website"))
    scan = review.get("scan") or {}
    email = bool(scan.get("emails")) if "emails" in scan else (None if website else False)
    lead["parts"].append(_gap_part(status, sector, review.get("renewal_score"), settings))
    lead["parts"].append(_contact_part(business, website, chain, email))
    return _finish(lead, settings)


def skipped(lead: dict) -> dict:
    """Resultado de una ficha que no se revisa, con el mismo formato que una revisión."""
    return {"status": "skipped", "confidence": "media", "opportunity": lead.get("pitch", ""),
            "evidence": [lead["skip_reason"]], "priority": 0, "website": "", "capture_id": "",
            "screenshots": [], "vision_used": False, "renewal_score": None, "lead": lead}
