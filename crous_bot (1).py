#!/usr/bin/env python3
"""
Bot de notification pour les logements Crous (trouverunlogement.lescrous.fr)

Fonctionnement :
- Interroge une ou plusieurs URLs de recherche (celles que tu obtiens en
  filtrant ville / prix / type de logement directement sur le site).
- Parcourt les pages de résultats.
- Compare avec les logements déjà vus (stockés dans seen_ids.json).
- Envoie un message Telegram pour chaque nouveau logement détecté.

Installation :
    pip install requests beautifulsoup4

Configuration : voir config.json (à copier depuis config.example.json)

Usage :
    python crous_bot.py            # tourne en continu (boucle + sleep)
    python crous_bot.py --once     # une seule vérification puis quitte
                                    # (pratique pour un cron)
"""

import argparse
import json
import logging
import re
import sys
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse, parse_qs, urlencode, urlunparse

import requests
from bs4 import BeautifulSoup

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("crous_bot")

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"
STATE_PATH = BASE_DIR / "seen_ids.json"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    )
}

ACCOMMODATION_RE = re.compile(r"/accommodations/(\d+)")
PRICE_RE = re.compile(r"\d[\d\s.,]*\s?€(?:\s?(?:à|-)\s?\d[\d\s.,]*\s?€)?")


def load_config():
    if not CONFIG_PATH.exists():
        log.error(
            "Fichier config.json introuvable. Copie config.example.json "
            "vers config.json et remplis-le."
        )
        sys.exit(1)
    with open(CONFIG_PATH, encoding="utf-8") as f:
        config = json.load(f)

    # Le token et le chat_id peuvent être fournis par variables d'environnement
    # (ex: secrets GitHub Actions) plutôt que par config.json. Pratique quand
    # config.json est versionné publiquement et ne doit pas contenir de secrets.
    import os
    env_token = os.environ.get("TELEGRAM_BOT_TOKEN")
    env_chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if env_token:
        config["telegram_bot_token"] = env_token
    if env_chat_id:
        config["telegram_chat_id"] = env_chat_id

    if not config.get("telegram_bot_token") or not config.get("telegram_chat_id"):
        log.error(
            "telegram_bot_token / telegram_chat_id manquants (config.json ou "
            "variables d'environnement TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID)."
        )
        sys.exit(1)

    return config


def load_state():
    if STATE_PATH.exists():
        with open(STATE_PATH, encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_state(state):
    with open(STATE_PATH, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def set_page_param(url, page):
    parsed = urlparse(url)
    qs = parse_qs(parsed.query)
    qs["page"] = [str(page)]
    new_query = urlencode(qs, doseq=True)
    return urlunparse(parsed._replace(query=new_query))


def fetch_page(url):
    resp = requests.get(url, headers=HEADERS, timeout=20)
    resp.raise_for_status()
    return resp.text


def parse_listings(html, base_url):
    """Retourne un dict {id: {title, url, price, address}} pour une page."""
    soup = BeautifulSoup(html, "html.parser")
    listings = {}

    for a in soup.select('a[href*="/accommodations/"]'):
        href = a.get("href", "")
        m = ACCOMMODATION_RE.search(href)
        if not m:
            continue
        listing_id = m.group(1)
        if listing_id in listings:
            continue  # plusieurs <a> (image + titre) pointent vers la même annonce

        full_url = urljoin(base_url, href)
        title = a.get_text(strip=True)

        # On remonte dans l'arbre HTML pour récupérer le bloc complet
        # de l'annonce (prix, adresse), sans dépendre d'une classe CSS précise.
        card = a
        for _ in range(4):
            if card.parent is None:
                break
            card = card.parent

        card_text = card.get_text(" ", strip=True)
        price_match = PRICE_RE.search(card_text)
        price = price_match.group(0) if price_match else "prix non trouvé"

        listings[listing_id] = {
            "title": title or "Logement Crous",
            "url": full_url,
            "price": price,
        }

    return listings


def fetch_all_listings(search_url, max_pages=10):
    """Parcourt les pages de résultats jusqu'à épuisement ou max_pages."""
    all_listings = {}
    previous_ids = set()

    for page in range(1, max_pages + 1):
        page_url = set_page_param(search_url, page)
        try:
            html = fetch_page(page_url)
        except requests.RequestException as e:
            log.warning("Erreur réseau sur %s : %s", page_url, e)
            break

        page_listings = parse_listings(html, page_url)
        if not page_listings:
            break

        ids = set(page_listings.keys())
        if ids and ids <= previous_ids:
            # la page renvoie les mêmes résultats que la précédente
            # (on est allé au-delà de la dernière page) -> on arrête
            break

        all_listings.update(page_listings)
        previous_ids = ids

        # petite pause pour rester poli avec le serveur
        time.sleep(1)

    return all_listings


def send_telegram_message(token, chat_id, text):
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": False,
    }
    resp = requests.post(url, data=payload, timeout=20)
    if not resp.ok:
        log.error("Échec envoi Telegram (%s) : %s", resp.status_code, resp.text)


def format_message(listing):
    return (
        f"🏠 <b>{listing['title']}</b>\n"
        f"💶 {listing['price']}\n"
        f"🔗 {listing['url']}"
    )


def check_once(config, state):
    token = config["telegram_bot_token"]
    chat_id = config["telegram_chat_id"]
    max_pages = config.get("max_pages", 10)
    notify_on_first_run = config.get("notify_on_first_run", False)

    for search in config["search_urls"]:
        # search peut être une simple string (URL) ou un dict {"name":..., "url":...}
        if isinstance(search, dict):
            name = search.get("name", search["url"])
            url = search["url"]
        else:
            name = search
            url = search

        log.info("Vérification : %s", name)
        current = fetch_all_listings(url, max_pages=max_pages)
        log.info("  -> %d logement(s) trouvé(s)", len(current))

        seen_ids = set(state.get(url, []))
        first_run = url not in state

        new_ids = [lid for lid in current if lid not in seen_ids]

        if new_ids and (not first_run or notify_on_first_run):
            for lid in new_ids:
                log.info("  Nouveau logement : %s (%s)", current[lid]["title"], lid)
                send_telegram_message(token, chat_id, format_message(current[lid]))
                time.sleep(0.5)  # éviter le rate-limit Telegram
        elif first_run:
            log.info("  Premier passage sur cette recherche : état initialisé, pas de notification.")

        state[url] = list(current.keys())

    save_state(state)


def main():
    parser = argparse.ArgumentParser(description="Bot de notification logements Crous")
    parser.add_argument(
        "--once", action="store_true", help="Effectue une seule vérification puis quitte"
    )
    args = parser.parse_args()

    config = load_config()
    state = load_state()
    interval = config.get("poll_interval_seconds", 120)

    if args.once:
        check_once(config, state)
        return

    log.info("Démarrage de la boucle de surveillance (intervalle : %ds)", interval)
    while True:
        try:
            check_once(config, state)
        except Exception:
            log.exception("Erreur pendant la vérification, on continue la boucle.")
        time.sleep(interval)


if __name__ == "__main__":
    main()
