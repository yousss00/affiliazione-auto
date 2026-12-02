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

MAX_OFFERTE = 16
MAX_VOCI_PER_FEED = 30
DIMENSIONE_BLOCCO = 4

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
    pulito = pulito.strip()
    return pulito if pulito else titolo.strip()


def genera_descrizione_singola(titolo: str, sintesi: str) -> str:
    prompt = (
        "Scrivi in italiano massimo 2 frasi brevi e utili su questo prodotto in offerta su Amazon. "
        "Indica a chi è adatto e un consiglio pratico prima dell'acquisto. Non inventare prezzi.\n"
        f"Prodotto: {titolo}\n"
        f"Dettagli: {sintesi[:200]}"
    )
    for modello in ("gemini-2.5-flash", "gemini-2.0-flash"):
        try:
            resp = client.models.generate_content(model=modello, contents=prompt)
            testo = (resp.text or "").strip()
            if testo:
                return testo
        except Exception:
            time.sleep(1.5)
    return "Offerta segnalata su Amazon Italia. Verifica disponibilità e dettagli nella scheda prodotto."


def genera_descrizioni_blocco(prodotti: list[dict]) -> list[str]:
    fallback = [
        "Offerta segnalata su Amazon Italia. Controlla disponibilità e varianti prima dell'acquisto."
        for _ in prodotti
    ]

    righe = []
    for idx, p in enumerate(prodotti, start=1):
        sintesi_breve = re.sub(r"\s+", " ", p["sintesi"])[:150]
        righe.append(f"{idx}. {p['titolo']} ({sintesi_breve})")

    elenco = "\n".join(righe)
    n = len(prodotti)

    prompt = (
        f"Per ciascuno di questi {n} prodotti, scrivi in italiano 1-2 frasi brevi e concrete "
        "su utilità e cosa controllare prima dell'acquisto. Non inventare prezzi.\n"
        f"Rispondi ESCLUSIVAMENTE con un array JSON di {n} stringhe, senza altro testo.\n\n"
        f"{elenco}"
    )

    for modello in ("gemini-2.5-flash", "gemini-2.0-flash"):
        try:
            resp = client.models.generate_content(model=modello, contents=prompt)
            grezzo = (resp.text or "").strip()
            grezzo = re.sub(r"^```(?:json)?\s*|\s*```$", "", grezzo, flags=re.IGNORECASE).strip()
            match_arr = re.search(r"\[.*\]", grezzo, flags=re.DOTALL)
            if match_arr:
                dati = json.loads(match_arr.group(0))
                if isinstance(dati, list) and len(dati) == n:
                    return [str(x).strip() or fallback[i] for i, x in enumerate(dati)]
        except Exception:
            time.sleep(1.5)

    # Ripiego sicuro: se il JSON a blocchi non torna, prova singolarmente i primi o usa il fallback
    risultato = []
    for p in prodotti:
        risultato.append(genera_descrizione_singola(p["titolo"], p["sintesi"]))
        time.sleep(1.5)
    return risultato


def costruisci_pagina():
    feed_urls = [u.strip() for u in RSS_URL_RAW.split(",") if u.strip()]
    prodotti_raccolti = []
    asin_visti = set()

    for url_feed in feed_urls:
        feed = feedparser.parse(url_feed)

        for voce in feed.entries[:MAX_VOCI_PER_FEED]:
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
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; max-width: 800px; margin: 32px auto; padding: 0 16px; background: #f3f4f6; color: #1f2937; }}
    header {{ margin-bottom: 24px; }}
    h1 {{ margin-bottom: 6px; font-size: 1.8rem; }}
    .sub {{ color: #4b5563; margin-top: 0; }}
    .card {{ background: #ffffff; padding: 20px; border-radius: 12px; margin-bottom: 16px; box-shadow: 0 1px 4px rgba(0,0,0,0.08); }}
    .badge {{ display: inline-block; background: #fef3c7; color: #92400e; font-size: 0.75rem; font-weight: 700; padding: 4px 8px; border-radius: 6px; margin-bottom: 8px; }}
    h2 {{ margin: 4px 0 10px; font-size: 1.15rem; line-height: 1.4; }}
    p {{ line-height: 1.55; color: #374151; }}
    .btn {{ display: inline-block; margin-top: 8px; padding: 10px 18px; background: #ff9900; color: #111827; font-weight: 700; text-decoration: none; border-radius: 8px; }}
    .btn:hover {{ background: #f59e0b; }}
    footer {{ font-size: 0.85rem; color: #6b7280; margin-top: 36px; border-top: 1px solid #d1d5db; padding-top: 16px; }}
  </style>
</head>
<body>
  <header>
    <h1>Migliori Offerte Amazon Italia</h1>
    <p class="sub">Selezione automatica dei ribassi più interessanti su Amazon.it</p>
  </header>
  {''.join(cards_html)}
  <footer>
    In qualità di Affiliato Amazon io ricevo un guadagno dagli acquisti idonei. I prezzi e la disponibilità possono variare in qualsiasi momento su Amazon.it.
  </footer>
</body>
</html>
"""

    with open("index.html", "w", encoding="utf-8") as f:
        f.write(pagina)


if __name__ == "__main__":
    costruisci_pagina()
