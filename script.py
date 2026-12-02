import os
import re
import time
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


def estrai_immagine_feed(voce) -> str:
    """Prova a recuperare un URL immagine dal feed RSS, se presente."""
    for campo in ("media_content", "media_thumbnail", "enclosures"):
        valore = voce.get(campo)
        if isinstance(valore, list):
            for item in valore:
                if isinstance(item, dict) and item.get("url"):
                    url = item["url"].strip()
                    if url.startswith("http"):
                        return url

    sintesi = voce.get("summary", "") or voce.get("description", "")
    match_img = re.search(r'<img[^>]+src=["\'](https?://[^"\']+)["\']', sintesi, re.IGNORECASE)
    if match_img:
        return match_img.group(1).strip()

    return ""


def pulisci_titolo(titolo: str) -> str:
    """Rimuove la coda tecnica '- down ... to ... from ...' tipica di CamelCamelCamel."""
    pulito = re.split(r"\s+-\s+down\s+", titolo, maxsplit=1, flags=re.IGNORECASE)[0]
    return pulito.strip() or titolo.strip()


def genera_scheda_offerta(titolo: str, sintesi: str) -> str:
    """Chiede a Gemini una scheda breve e utile in italiano."""
    prompt = (
        "Sei un esperto di acquisti online in Italia. Scrivi in italiano massimo 2 frasi brevi "
        "su questo prodotto: spiega a chi è utile e un consiglio pratico prima dell'acquisto. "
        "Non inventare prezzi e non usare toni esagerati.\n"
        f"Prodotto: {titolo}\n"
        f"Dettagli: {sintesi}"
    )
    for modello in ("gemini-2.5-flash", "gemini-2.0-flash"):
        try:
            response = client.models.generate_content(
                model=modello,
                contents=prompt,
            )
            testo = (response.text or "").strip()
            if testo:
                return testo
        except Exception:
            time.sleep(1)
    return "Prodotto selezionato tra le offerte su Amazon Italia. Verifica disponibilità e dettagli nella scheda ufficiale."


def costruisci_pagina():
    feed_urls = [u.strip() for u in RSS_URL_RAW.split(",") if u.strip()]
    cards_html = []
    asin_visti = set()

    for url_feed in feed_urls:
        feed = feedparser.parse(url_feed)

        for voce in feed.entries[:30]:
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
            link_affiliato = f"https://www.amazon.it/dp/{asin}?tag={AMAZON_TAG}"
            img_url = estrai_immagine_feed(voce)

            titolo = html.escape(titolo_grezzo)
            testo_ai = html.escape(genera_scheda_offerta(titolo_grezzo, sintesi_grezza))
            time.sleep(0.5)

            img_html = ""
            if img_url:
                img_html = (
                    f'<img class="prod-img" src="{html.escape(img_url)}" alt="{titolo}" '
                    f'loading="lazy" onerror="this.style.display=\'none\'" />'
                )

            card = f"""
        <article class="card">
          {img_html}
          <div class="card-body">
            <span class="badge">Offerta Amazon.it</span>
            <h2>{titolo}</h2>
            <p>{testo_ai}</p>
            <a class="btn" href="{html.escape(link_affiliato)}" target="_blank" rel="nofollow sponsored noopener">
              Verifica prezzo su Amazon.it &rarr;
            </a>
          </div>
        </article>
        """
            cards_html.append(card)

            if len(cards_html) >= 15:
                break

        if len(cards_html) >= 15:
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
    .card {{ display: flex; gap: 18px; align-items: flex-start; background: #ffffff; padding: 20px; border-radius: 12px; margin-bottom: 16px; box-shadow: 0 1px 4px rgba(0,0,0,0.08); }}
    .prod-img {{ width: 130px; height: 130px; object-fit: contain; background: #f9fafb; border-radius: 8px; padding: 6px; flex-shrink: 0; }}
    .card-body {{ flex: 1; }}
    .badge {{ display: inline-block; background: #fef3c7; color: #92400e; font-size: 0.75rem; font-weight: 700; padding: 4px 8px; border-radius: 6px; margin-bottom: 8px; }}
    h2 {{ margin: 4px 0 10px; font-size: 1.15rem; line-height: 1.4; }}
    p {{ line-height: 1.55; color: #374151; }}
    .btn {{ display: inline-block; margin-top: 8px; padding: 10px 18px; background: #ff9900; color: #111827; font-weight: 700; text-decoration: none; border-radius: 8px; }}
    .btn:hover {{ background: #f59e0b; }}
    footer {{ font-size: 0.85rem; color: #6b7280; margin-top: 36px; border-top: 1px solid #d1d5db; padding-top: 16px; }}
    @media (max-width: 600px) {{
      .card {{ flex-direction: column; }}
      .prod-img {{ width: 100%; height: 180px; }}
    }}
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
