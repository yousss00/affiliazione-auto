import os
import re
import time
import html
import json
import feedparser
from google import genai

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
AMAZON_TAG = os.environ.get("AMAZON_TAG", "tuoid-21").strip()
RSS_URL_RAW = os.environ.get("RSS_URL", "").strip()

MAX_OFFERTE = 20
DIMENSIONE_BLOCCO = 5

if not GEMINI_API_KEY or not RSS_URL_RAW:
    raise ValueError("Mancano GEMINI_API_KEY o RSS_URL nelle variabili d'ambiente.")

client = genai.Client(api_key=GEMINI_API_KEY)


def estrai_asin(testo: str) -> str:
    if not testo:
        return ""
    match = re.search(
        r"(?:/dp/|/gp/product/|/product/|/ASIN/|asin=|/d/)([A-Z0-9]{10})(?:[/?#&\"'\s]|$)",
        testo,
        re.IGNORECASE,
    )
    if match:
        return match.group(1).upper()

    match_b0 = re.search(r"\b(B0[A-Z0-9]{8})\b", testo)
    if match_b0:
        return match_b0.group(1).upper()

    return ""


def pulisci_titolo(titolo: str) -> str:
    pulito = re.split(r"\s+-\s+down\s+", titolo, maxsplit=1, flags=re.IGNORECASE)[0]
    return pulito.strip() or titolo.strip()


def genera_descrizioni_blocco(prodotti: list[dict]) -> list[str]:
    """Chiede a Gemini una frase/due brevi per un gruppo di prodotti in una sola richiesta."""
    fallback = [
        "Offerta segnalata su Amazon Italia. Controlla disponibilità, varianti e condizioni attuali prima dell'acquisto."
        for _ in prodotti
    ]

    elenco_testo = "\n".join(
        f"{idx + 1}. Titolo: {p['titolo']} | Info: {p['sintesi'][:180]}"
        for idx, p in enumerate(prodotti)
    )

    prompt = (
        "Sei un assistente per acquisti online in Italia. Per ciascun prodotto numerato qui sotto, "
        "scrivi in italiano massimo 1-2 frasi brevi e concrete su a chi serve e cosa controllare prima di comprarlo. "
        "Non inventare prezzi e non usare toni esagerati. "
        f"Rispondi SOLO con un array JSON di esattamente {len(prodotti)} stringhe, nello stesso ordine.\n\n"
        f"{elenco_testo}"
    )

    for modello in ("gemini-2.5-flash", "gemini-2.0-flash"):
        try:
            response = client.models.generate_content(
                model=modello,
                contents=prompt,
            )
            grezzo = (response.text or "").strip()
            grezzo = re.sub(r"^```(?:json)?\s*|\s*```$", "", grezzo, flags=re.IGNORECASE).strip()
            dati = json.loads(grezzo)
            if isinstance(dati, list) and len(dati) == len(prodotti):
                return [str(x).strip() or fallback[i] for i, x in enumerate(dati)]
        except Exception:
            time.sleep(2)

    return fallback


def costruisci_pagina():
    feed_urls = [u.strip() for u in RSS_URL_RAW.split(",") if u.strip()]
    prodotti_raccolti = []
    asin_visti = set()

    for url_feed in feed_urls:
        feed = feedparser.parse(url_feed)

        for voce in feed.entries[:40]:
            titolo_grezzo = pulisci_titolo(voce.get("title", "Offerta Amazon"))
            sintesi_grezza = voce.get("summary", "") or voce.get("description", "")
            link_grezzo = voce.get("link", "")

            link_extra = " ".join(
                l.get("href", "") for l in voce.get("links", []) if isinstance(l, dict)
            )
            blocco_ricerca = f"{link_grezzo} {link_extra} {sintesi_grezza}"

            asin = estrai_asin(blocco_ricerca)
            if not asin or asin in asin_visti:
                continue

            asin_visti.add(asin)
            prodotti_raccolti.append({
                "asin": asin,
                "titolo": titolo_grezzo,
                "sintesi": sintesi_grezza,
                "link": f"https://www.amazon.it/dp/{asin}?tag={AMAZON_TAG}",
            })

            if len(prodotti_raccolti) >= MAX_OFFERTE:
                break

        if len(prodotti_raccolti) >= MAX_OFFERTE:
            break

    descrizioni_finali = []
    for i in range(0, len(prodotti_raccolti), DIMENSIONE_BLOCCO):
        blocco = prodotti_raccolti[i:i + DIMENSIONE_BLOCCO]
        descrizioni_finali.extend(genera_descrizioni_blocco(blocco))
        time.sleep(2)

    cards_html = []
    for prod, desc in zip(prodotti_raccolti, descrizioni_finali):
        card = f"""
        <article class="card">
          <span class="badge">Offerta Amazon.it</span>
          <h2>{html.escape(prod['titolo'])}</h2>
          <p>{html.escape(desc)}</p>
          <a class="btn" href="{html.escape(prod['link'])}" target="_blank" rel="nofollow sponsored noopener">
            Verifica prezzo su Amazon.it &rarr;
          </a>
        </article>
        """
        cards_html.append(card)

    if not cards_html:
        cards_html.append(
            "<p>Nessuna nuova offerta con codice prodotto riconosciuto in questo ciclo. Riprova al prossimo aggiornamento.</p>"
        )

    pagina = f"""<!DOCTYPE html>
<html lang="it">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Migliori Offerte Amazon Italia - Selezione Automatica</title>
  <style>
    body {{ font-family: -apple-system
