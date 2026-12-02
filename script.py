import os
import re
import html
import feedparser
from google import genai

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
AMAZON_TAG = os.environ.get("AMAZON_TAG", "tuoid-21").strip()
RSS_URL_RAW = os.environ.get("RSS_URL", "").strip()

if not GEMINI_API_KEY or not RSS_URL_RAW:
    raise ValueError("Mancano GEMINI_API_KEY o RSS_URL nelle variabili d'ambiente.")

client = genai.Client(api_key=GEMINI_API_KEY)


def estrai_asin(testo: str) -> str:
    """Cerca un codice ASIN Amazon (10 caratteri alfanumerici, es. B09XYZ1234) in un testo o URL."""
    if not testo:
        return ""
    # Cerca pattern tipici di URL Amazon o CamelCamelCamel
    match = re.search(r"(?:/dp/|/gp/product/|/product/|/ASIN/|asin=|/d/)([A-Z0-9]{10})(?:[/?#&\"'\s]|$)", testo, re.IGNORECASE)
    if match:
        return match.group(1).upper()

    # Fallback: cerca una parola di 10 caratteri che inizia con B0 (molto comune per i prodotti Amazon)
    match_b0 = re.search(r"\b(B0[A-Z0-9]{8})\b", testo)
    if match_b0:
        return match_b0.group(1).upper()

    return ""


def genera_scheda_offerta(titolo: str, sintesi: str) -> str:
    """Chiede a Gemini una scheda breve e utile in italiano."""
    prompt = (
        "Sei un esperto di acquisti online in Italia. Scrivi in italiano massimo 3 frasi brevi "
        "su questo prodotto in offerta: spiega a chi serve davvero e un consiglio pratico prima di comprarlo. "
        "Non inventare prezzi e non usare toni esagerati.\n"
        f"Prodotto: {titolo}\n"
        f"Dettagli: {sintesi}"
    )
    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
    )
    return (response.text or "").strip()


def costruisci_pagina():
    feed_urls = [u.strip() for u in RSS_URL_RAW.split(",") if u.strip()]
    cards_html = []
    asin_visti = set()

    for url_feed in feed_urls:
        feed = feedparser.parse(url_feed)

        for voce in feed.entries[:20]:
            titolo_grezzo = voce.get("title", "Offerta Amazon")
            sintesi_grezza = voce.get("summary", "") or voce.get("description", "")
            link_grezzo = voce.get("link", "")

            # Raccogliamo eventuale testo extra dai link secondari della voce
            link_extra = " ".join(
                l.get("href", "") for l in voce.get("links", []) if isinstance(l, dict)
            )
            blocco_ricerca = f"{link_grezzo} {link_extra} {sintesi_grezza}"

            asin = estrai_asin(blocco_ricerca)
            if not asin or asin in asin_visti:
                continue

            asin_visti.add(asin)
            link_affiliato = f"https://www.amazon.it/dp/{asin}?tag={AMAZON_TAG}"

            titolo = html.escape(titolo_grezzo)
            try:
                testo_ai = html.escape(genera_scheda_offerta(titolo_grezzo, sintesi_grezza))
            except Exception:
                testo_ai = html.escape(
                    "Prodotto selezionato tra le offerte su Amazon Italia. Verifica disponibilità e dettagli nella scheda ufficiale."
                )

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

            if len(cards_html) >= 12:
                break

        if len(cards_html) >= 12:
            break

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
