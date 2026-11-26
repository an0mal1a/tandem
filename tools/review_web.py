"""Bandeja de revisión local."""
from __future__ import annotations

import re
import secrets
from pathlib import Path

from flask import Flask, abort, flash, redirect, render_template, request, send_from_directory, session, url_for

from discovery import website_url
from review_queue import DECISIONS, ReviewQueue

PAGE_SIZE = 10
TABS = {
    "pending": "Por revisar",
    "interested": "Me interesan",
    "later": "Para después",
    "discarded": "Descartados",
    "all": "Todos",
}
VERDICTS = {
    "no_website": ("Web propia no localizada", "amber"),
    "redesign": ("Candidata a rediseño", "teal"),
    "improve": ("Mejoras concretas", "teal"),
    "keep": ("Mantener", "neutral"),
    "unverified": ("Por verificar", "neutral"),
}
ASSET_PATTERN = re.compile(r"[a-f0-9]{24}/[a-f0-9]{32}/(?:mobile|desktop)-fold\.png\Z")


def create_app(queue: ReviewQueue, settings: dict) -> Flask:
    templates = Path(__file__).resolve().parent.parent / "templates"
    app = Flask(__name__, template_folder=str(templates), static_folder=str(templates / "review-static"))
    app.config.update(
        SECRET_KEY=secrets.token_bytes(32),
        SESSION_COOKIE_SAMESITE="Strict",
        TRUSTED_HOSTS=["127.0.0.1", "localhost"],
        MAX_CONTENT_LENGTH=4096,
    )

    @app.after_request
    def no_external_assets(response):
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; style-src 'self'; img-src 'self'; base-uri 'none'; "
            "form-action 'self'; frame-ancestors 'none'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if response.mimetype == "text/html":
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/")
    def index():
        tab = request.args.get("tab", "pending")
        if tab not in TABS:
            abort(404)
        page = request.args.get("page", 1, type=int)
        if not 1 <= page <= 100_000:
            abort(404)
        if tab == "pending":
            page = 1
        cards, more = queue.cards(tab, PAGE_SIZE, page)
        if page > 1 and not cards:
            return redirect(url_for("index", tab=tab, page=page - 1))
        if "token" not in session:
            session["token"] = secrets.token_urlsafe(32)
        for card in cards:
            business = card["business"]
            review = card["review"]
            business["listing_url"] = website_url(business["listing_url"])
            review["website"] = website_url(review["website"])
            card["sector"] = settings["sectors"].get(business["sector"], {}).get("label", "")
            card["verdict"], card["tone"] = VERDICTS[review["status"]]
            card["captures"] = {
                kind: url_for("capture", path=f"{card['id']}/{review['capture_id']}/{kind}-fold.png")
                for kind in review["screenshots"]
            }
        summary = queue.summary()
        if summary["last_run"]:
            summary["last_run"] = summary["last_run"][:10]
        return render_template("review.html", cards=cards, tabs=TABS, tab=tab, page=page, more=more and tab != "pending",
                               summary=summary, token=session["token"])

    @app.post("/decision/<lead_id>")
    def decision(lead_id: str):
        token = request.form.get("token", "")
        expected = session.get("token")
        if not expected or not token.isascii() or not secrets.compare_digest(token, expected):
            abort(403)
        action = request.form.get("decision")
        tab = request.form.get("tab", "pending")
        if action not in DECISIONS or tab not in TABS:
            abort(400)
        if not queue.decide(lead_id, action):
            abort(404)
        flash({
            "interested": "Guardado en Me interesan.",
            "later": "Guardado en Para después.",
            "discarded": "Negocio descartado.",
            "pending": "El negocio vuelve a la bandeja.",
        }[action])
        return redirect(url_for("index", tab=tab), code=303)

    @app.get("/captures/<path:path>")
    def capture(path: str):
        if not ASSET_PATTERN.fullmatch(path):
            abort(404)
        return send_from_directory(queue.assets, path, mimetype="image/png", max_age=86400)

    return app
