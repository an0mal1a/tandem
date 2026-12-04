"""Descubrimiento de empresas y búsqueda de su web oficial."""
from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urlsplit

import httpx
import yaml

from common import CONFIG

DIRECTORY_DOMAINS = (
    "instagram.com", "facebook.com", "tiktok.com", "linkedin.com", "whatsapp.com", "wa.me",
    "linktr.ee", "beacons.ai", "google.com", "google.es", "maps.app.goo.gl", "tripadvisor.com",
    "tripadvisor.es", "booking.com", "airbnb.com", "airbnb.es", "clickandboat.com", "samboat.com",
    "nautal.com", "getyourguide.com", "viator.com", "civitatis.com", "doctoralia.es", "topdoctors.es",
    "miodottore.it", "fresha.com", "treatwell.es", "idealista.com", "fotocasa.es", "paginasamarillas.es",
    "yelp.es", "yelp.com", "youtube.com", "x.com", "twitter.com", "vrbo.com", "listado.mercadolibre.com",
    "rentbyowner.com", "expedia.com", "escapadarural.com",
)
PLACE_WORDS = {"ibiza", "eivissa", "baleares", "balears", "sant", "santa", "san"}
GENERIC_BRAND_WORDS = PLACE_WORDS | {
    "clinica", "dental", "centro", "fisioterapia", "charter", "boat", "rental", "rent",
    "villa", "villas", "property", "management", "boats", "excursiones", "medical",
}


def words(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode().lower()
    return " ".join(re.findall(r"[a-z0-9]+", normalized))


def website_url(value: str) -> str:
    raw = value.strip()
    if not raw or any(c.isspace() or ord(c) < 32 for c in raw) or "\\" in raw:
        return ""
    if raw.startswith("//"):
        raw = "https:" + raw
    elif "://" not in raw:
        raw = "https://" + raw
    try:
        url = urlsplit(raw)
        if (url.scheme not in {"https", "http"} or not url.hostname or "." not in url.hostname
                or url.username is not None or url.password is not None
                or url.port not in (None, 443 if url.scheme == "https" else 80)):
            return ""
    except ValueError:
        return ""
    return url._replace(fragment="").geturl()


def is_directory(url: str) -> bool:
    host = (urlsplit(url).hostname or "").rstrip(".").lower()
    return any(host == domain or host.endswith("." + domain) for domain in DIRECTORY_DOMAINS)


@dataclass(frozen=True)
class Business:
    name: str
    town: str
    sector: str
    url: str = ""
    listing_url: str = ""
    address: str = ""
    source_id: str = ""
    source: str = "csv"
    reviews: int = 0
    claimed: bool = False
    has_hours: bool = False
    seasonal: bool = False
    category: str = ""
    category_ids: tuple[str, ...] = ()
    phone: str = ""
    rating: float = 0.0
    photos: int = 0
    description: str = ""
    hours: str = ""
    # Web que indicó Pablo en la bandeja porque la de la ficha no era la suya (p. ej. enlaza a Facebook).
    # Manda sobre `url` al escanear; `url` sigue siendo lo que publica Google.
    manual_url: str = ""

    @property
    def identity(self) -> str:
        location = words(self.address or self.town)
        normalized = f"{words(self.name)}|{location}"
        return hashlib.sha256(normalized.encode()).hexdigest()[:24]

    @property
    def key(self) -> str:
        if not self.source_id:
            return self.identity
        return hashlib.sha256(f"{self.source}:{self.source_id}".encode()).hexdigest()[:24]


def load_settings(path: Path | None = None) -> dict:
    settings = yaml.safe_load((path or CONFIG / "ibiza.yaml").read_text(encoding="utf-8")) or {}
    settings.setdefault("zones", {})
    settings.setdefault("sectors", {})
    if settings["zones"] is None:
        settings["zones"] = {}
    return settings


def csv_businesses(path: Path, settings: dict):
    with path.open(encoding="utf-8-sig", newline="") as file:
        rows = csv.DictReader(file)
        if not rows.fieldnames or not {"name", "url"}.intersection(rows.fieldnames):
            raise ValueError("El CSV necesita la columna name o url.")
        for line, row in enumerate(rows, 2):
            url = website_url(row.get("url") or "")
            name = (row.get("name") or "").strip()
            if not name and url:
                name = (urlsplit(url).hostname or "").removeprefix("www.")
            if not name:
                continue
            sector = (row.get("sector") or "").strip()
            if sector and sector not in settings["sectors"]:
                raise ValueError(f"CSV, línea {line}: sector desconocido «{sector}».")
            try:
                reviews = max(0, int(row.get("reviews") or 0))
            except ValueError as exc:
                raise ValueError(f"CSV, línea {line}: reviews debe ser un número entero.") from exc
            category = (row.get("category") or "").strip()
            yield Business(
                name=name, town=(row.get("town") or "Ibiza").strip(), sector=sector,
                url=url, listing_url=website_url(row.get("gbp") or ""),
                address=(row.get("address") or "").strip(), reviews=reviews,
                category=category, category_ids=(category,) if category else (),
                phone=(row.get("phone") or "").strip(),
            )


class ProviderError(RuntimeError):
    pass


class BudgetReached(ProviderError):
    pass


class DataForSEO:
    def __init__(self, client: httpx.Client, max_calls: int):
        self.client = client
        self.max_calls = max_calls
        self.calls = 0
        self.cost = 0.0

    @classmethod
    def connect(cls, max_calls: int, env=None) -> DataForSEO:
        """`env` sustituye a las variables de entorno del proceso (las claves de una cuenta)."""
        env = os.environ if env is None else env
        user = env.get("DATAFORSEO_USERNAME") or env.get("DATAFORSEO_LOGIN")
        password = env.get("DATAFORSEO_PASSWORD")
        if not user or not password:
            raise ProviderError("Faltan el usuario y la contraseña de DataForSEO (DATAFORSEO_USERNAME y "
                                "DATAFORSEO_PASSWORD, o Ajustes › Claves y correo). Para probar sin API, usa --csv.")
        client = httpx.Client(base_url="https://api.dataforseo.com/v3/", auth=(user, password), timeout=35)
        return cls(client, max_calls)

    def _status(self, data: dict) -> list[dict]:
        task = (data.get("tasks") or [{}])[0]
        for status in (data, task):
            if status.get("status_code") != 20000:
                raise ProviderError(f"DataForSEO {status.get('status_code')}: {status.get('status_message')}")
        return task.get("result") or []

    def categories(self) -> dict[str, int]:
        """Categorías de Google con el número de negocios de cada una. DataForSEO no lo cobra."""
        try:
            response = self.client.get("business_data/business_listings/categories")
            response.raise_for_status()
            data = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise ProviderError(f"DataForSEO no devolvió el listado de categorías: {exc}") from exc
        rows = []
        for row in self._status(data):
            rows.extend(row.get("items") or [row])
        return {row["category_name"]: int(row.get("business_count") or 0)
                for row in rows if isinstance(row, dict) and row.get("category_name")}

    def _request(self, endpoint: str, payload: dict) -> list[dict]:
        if self.calls >= self.max_calls:
            raise BudgetReached(f"Se alcanzó el límite de {self.max_calls} peticiones de DataForSEO.")
        self.calls += 1
        try:
            response = self.client.post(endpoint, json=[payload])
            response.raise_for_status()
            data = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise ProviderError(f"DataForSEO no respondió correctamente en {endpoint}: {exc}") from exc
        self.cost += float(data.get("cost") or 0)
        return self._status(data)

    def request(self, endpoint: str, payload: dict) -> list[dict]:
        """Una petición de pago a cualquier endpoint (la fase 2 de tools/seo_data.py), con el mismo tope."""
        return self._request(endpoint, payload)

    def discover(self, town: str, coordinates: str, sector: str, categories: list[str],
                 limit: int, offset: int, exclude: tuple[str, ...] | list[str] = ()) -> tuple[list[Business], int]:
        """Una página de fichas de la zona. Se quedan fuera las que caen lejos del círculo de la zona
        y las de los lugares de `exclude` (search.exclude_places)."""
        results = self._request("business_data/business_listings/search/live", {
            "categories": categories, "location_coordinate": coordinates, "limit": limit,
            "offset": offset, "order_by": ["rating.votes_count,desc"],
        })
        result = results[0] if results else {}
        items = result.get("items") or []
        area = zone_area(coordinates)
        businesses = [business for item in items if (business := from_listing(item, town, sector, area, exclude))]
        total = result.get("total_count")
        more = len(items) == limit and (total is None or offset + len(items) < total)
        return businesses, offset + len(items) if more else 0

    def search_websites(self, business: Business, settings: dict) -> list[dict]:
        """`settings` es la sección search de la configuración (search.region se añade a la búsqueda)."""
        term = " ".join(part for part in (business.name, business.town, str(settings.get("region") or "")) if part)
        results = self._request("serp/google/organic/live/advanced", {
            "keyword": term[:250], "location_code": settings["location_code"],
            "language_code": settings["language_code"], "depth": 10,
        })
        return [item for result in results for item in result.get("items") or []
                if item.get("type") == "organic"]


DAYS = (("monday", "lunes"), ("tuesday", "martes"), ("wednesday", "miércoles"), ("thursday", "jueves"),
        ("friday", "viernes"), ("saturday", "sábado"), ("sunday", "domingo"))


def _clock(value: dict | None) -> str:
    value = value or {}
    return f"{int(value.get('hour') or 0):02d}:{int(value.get('minute') or 0):02d}"


def summarize_hours(timetable: dict) -> str:
    days = []
    for key, label in DAYS:
        slots = [slot for slot in timetable.get(key) or [] if isinstance(slot, dict)]
        if slots:
            days.append(f"{label} " + ", ".join(f"{_clock(s.get('open'))}-{_clock(s.get('close'))}" for s in slots))
    return "; ".join(days)


def zone_area(coordinates: str) -> tuple[float, float, float] | None:
    """«38.98,1.43,24» -> (latitud, longitud, radio en km). None si no se entiende."""
    try:
        lat, lon, radius = (float(part) for part in str(coordinates).split(","))
    except ValueError:
        return None
    return lat, lon, radius


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distancia entre dos puntos sobre la Tierra (fórmula del semiverseno)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dlat, dlon = p2 - p1, math.radians(lon2 - lon1)
    h = math.sin(dlat / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlon / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def from_listing(item: dict, fallback_town: str, sector: str, area: tuple[float, float, float] | None = None,
                 exclude: tuple[str, ...] | list[str] = ()) -> Business | None:
    """La ficha como Business, o None si no sirve: cerrada para siempre, fuera de España, en un lugar
    de `exclude` o a más de un 10 % del radio de la zona (`area`)."""
    name = (item.get("title") or "").strip()
    address = item.get("address") or ""
    info = item.get("address_info") or {}
    # La API anida el horario y el estado en work_time.work_hours.
    hours = (item.get("work_time") or {}).get("work_hours") or item.get("work_hours") or {}
    status = hours.get("current_status") or item.get("current_status")
    country = (info.get("country_code") or "ES").upper()
    if not name or status == "closed_forever" or country != "ES":
        return None
    where = words(f"{address} {info.get('city') or ''}")
    if any(words(place) and words(place) in where for place in exclude):
        return None
    lat, lon = item.get("latitude"), item.get("longitude")
    if area and lat is not None and lon is not None and distance_km(area[0], area[1], lat, lon) > area[2] * 1.1:
        return None
    place_id = item.get("place_id") or ""
    cid = str(item.get("cid") or "")
    listing = ""
    if place_id:
        listing = f"https://www.google.com/maps/search/?api=1&query={quote(name)}&query_place_id={quote(place_id)}"
    elif cid.isdigit():
        listing = f"https://www.google.com/maps?cid={cid}"
    rating = item.get("rating") or {}
    timetable = hours.get("timetable") or {}
    category_ids = tuple(c for c in item.get("category_ids") or [] if isinstance(c, str) and c)
    return Business(
        name=name, town=info.get("city") or fallback_town, sector=sector,
        url=website_url(item.get("url") or item.get("domain") or ""), listing_url=listing,
        address=address, source_id=place_id or cid, source="dataforseo",
        reviews=int(rating.get("votes_count") or 0), claimed=item.get("is_claimed") is True,
        has_hours=any(timetable.values()), seasonal=status == "temporarily_closed",
        category=(item.get("category") or "").strip(), category_ids=category_ids,
        phone=(item.get("phone") or "").strip(), rating=float(rating.get("value") or 0),
        photos=int(item.get("total_photos") or 0), description=(item.get("description") or "").strip()[:600],
        hours=summarize_hours(timetable),
    )


class CategoryCache:
    """Listado gratuito de categorías de DataForSEO, guardado 30 días para validar la configuración."""

    MAX_AGE = timedelta(days=30)

    def __init__(self, path: Path):
        self.path = path

    def load(self, provider: DataForSEO | None = None, refresh: bool = False) -> dict[str, int]:
        if self.path.exists() and not refresh:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            fetched = datetime.fromisoformat(data["fetched_at"])
            if provider is None or datetime.now(timezone.utc) - fetched < self.MAX_AGE:
                return data["categories"]
        if provider is None:
            return {}
        categories = provider.categories()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"fetched_at": datetime.now(timezone.utc).isoformat(),
                                         "categories": categories}, ensure_ascii=False), encoding="utf-8")
        return categories


def unknown_categories(settings: dict, known: dict[str, int]) -> dict[str, list[str]]:
    """Categorías configuradas que DataForSEO no reconoce, por sector."""
    if not known:
        return {}
    missing = {}
    for key, sector in settings["sectors"].items():
        bad = [c for c in sector["categories"] if c not in known]
        if bad:
            missing[key] = bad
    return missing
