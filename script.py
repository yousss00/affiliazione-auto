import os
import re
import html
import feedparser
from google import genai

# 1. Configurazione da variabili d'ambiente su GitHub
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
AMAZON_TAG = os.environ.get("AMAZON_TAG", "tuoid-21").strip()
RSS_URL = os.environ.get("RSS_URL", "").strip()

if not GEMINI_API_KEY or not RSS_URL:
    raise ValueError("Mancano GEMINI_API_KEY o RSS_URL nelle variabili d'ambiente.")

client = genai.Client(api_key=GEMINI_API_KEY)


def crea_link_amazon_italia(testo_o_url: str, tag: str) -> str:
    """
    Cerca il codice ASIN (10 caratteri alfanumerici tipici di Amazon, es. B09XYZ1234)
    nel link o nel testo del feed (inclusi i link di CamelCamelCamel)
    e crea il link pulito per Amazon.it con il tuo tag.
    """
    if not testo_o_url:
        return ""
    match = re.search(r"(?:/dp/|/gp/product/|/product/|/ASIN/|asin=)([A-Z0-9]{10})", testo_o_url, re.IGNORECASE)
    if match:
        asin = match.group(1).upper()
        return f"https://www.amazon.it/dp/{asin}?tag={tag}"
    return ""


def genera_scheda_offerta(titolo: str, sintesi: str) -> str:
    """Chiede a Gemini di scrivere una micro-recensione utile in italiano."""
    prompt = (
        "Sei un esperto di acquisti online in Italia. Scrivi in italiano massimo 3 frasi brevi "
        "su questo prodotto in offerta: spiega a chi serve davvero e un consiglio pratico prima di comprarlo. "
        "Non inventare prezzi e non usare toni esagerati.\n"
        f"Prodotto: {titolo}\n"
        f"Dettagli dal feed: {sintesi}"
    )
    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
    )
    return (response.text or "").strip()


def costruisci_pagina():
    feed = feedparser.parse(RSS_URL)
    cards_html = []

    for voce in feed.entries[:12]:
        titolo_grezzo = voce.get("title", "Offerta Amazon")
        sintesi_grezza = voce.get("summary", "")
        link_grezzo = voce.get("link", "")

        # Cerchiamo il codice prodotto Amazon sia nel link sia nella descrizione
        link_affiliato = crea_link_amazon_italia(link_grezzo, AMAZON_TAG)
        if not link_affiliato:
            link_affiliato = crea_link_amazon_italia(sintesi_grezza, AMAZON_TAG)

        # Se non troviamo un prodotto Amazon valido, saltiamo la voce
        if not link_affiliato:
            continue

        titolo = html.escape(titolo_grezzo)
        try:
            testo_ai = html.escape(genera_scheda_offerta(titolo_grezzo, sintesi_grezza))
        except Exception:
            testo_ai = html.escape("Prodotto selezionato tra i cali di prezzo su Amazon Italia. Verifica disponibilità e dettagli direttamente nella scheda ufficiale.")

        card = f"""
        <article class="card">
          <span class="badge">Offerta Amazon.it</span>
          <h2>{titolo}</h2>
          <p>{testo_ai}</p>
          <a class="btn" href="{html.escape(link_affiliato)}" target="_blank" rel="nofollow sponsored noopener">
            Verifica prezzo su Amazon.it &rarr;
          </a>
        </article>
        """
        cards_html.append(card)

    if not cards_html:
        cards_html.append("<p>Nessuna nuova offerta trovata in questo ciclo. Riprova al prossimo aggiornamento.</p>")

    pagina = f"""<!DOCTYPE html>
<html lang="it">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Migliori Offerte Amazon Italia - Selezione Automatica</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; max-width: 840px; margin: 32px auto; padding: 0 16px; background: #f3f4f6; color: #1f2937; }}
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
