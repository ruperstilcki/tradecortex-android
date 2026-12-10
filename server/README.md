# TradeCortex server

Agent koji radi 24/7: vesti, LLM analiza, kvant model, mock trgovina i API za Android aplikaciju.
Šta radi i zašto: [../SPEC.md](../SPEC.md). Redosled: [../ROADMAP.md](../ROADMAP.md).

## Razvoj

Lokalno nema Python pip-a, pa sve ide kroz Docker:

```bash
cd server
docker build --target test -t tradecortex-server-test . && docker run --rm tradecortex-server-test   # testovi
cp .env.example .env    # popuni TC_SECRET_KEY, TC_GOOGLE_CLIENT_IDS, TC_ADMIN_EMAILS
docker compose -f docker-compose.yml -f compose.local.yml up --build api   # http://127.0.0.1:8000/health
```

Aplikacija na emulatoru ili telefonu na USB-u vidi lokalni server preko `adb reverse tcp:8000 tcp:8000` (ponovi posle svakog restarta emulatora), sa `api.baseUrl=http://127.0.0.1:8000` u `local.properties`; debug build dozvoljava http samo ka localhost-u.
`10.0.2.2` ne radi pouzdano: na novijim emulatorima saobraćaj aplikacije ide preko Wi‑Fi interfejsa i ne stiže do računara.

Nova zavisnost: dodaj je u `requirements.in` (ili `requirements-dev.in`), pa ponovo napravi lock fajlove:

```bash
docker run --rm -v "$PWD":/w -w /w -u "$(id -u):$(id -g)" -e HOME=/tmp python:3.12-slim sh -c \
  "pip install -q --user -r requirements.in && pip freeze --user > requirements.lock && \
   pip install -q --user -r requirements-dev.in && pip freeze --user | grep -vxFf requirements.lock > requirements-dev.lock"
```

## Postavljanje (jednom)

Redosled je i u ROADMAP faza 6. Svaki korak je ručni posao u pregledaču.

### 1. Oracle Cloud (besplatan server)

1. Napravi nalog na cloud.oracle.com. **Home region biraj u EU** (npr. Frankfurt, Amsterdam, Stockholm, Milan): ne može se kasnije promeniti, a Binance blokira US adrese.
2. Ostaje besplatan nalog, **bez Pay As You Go** (odluka 8. dec 2026). Bez njega ništa ne može da se naplati: kad prođe 30 dana probe ili se potroši 300 $ bonusa, plaćene usluge prestaju, a Always Free ostaje.
   Pay As You Go (☰ → Billing & Cost Management → Upgrade and Manage Payment; privremena autorizacija 100 $, dan-dva) uzimamo tek ako stigne mejl da je mašina neaktivna ili ako A1 kapaciteta nema; tada prvo podesi budžet sa upozorenjem na 1 $.
   Bonus od 300 $ dok traje: OCI Generative AI kao dodatni sistemski model (tip `openai`, adresa `https://inference.generativeai.<region>.oci.oraclecloud.com/openai/v1`, API ključ). Kad bonus istekne, model prestaje da radi i lanac prelazi na Gemini.
3. Compute → Instances → Create: Image **Canonical Ubuntu 26.04** (ne Minimal; Docker ga zvanično podržava i na ARM-u), Shape **VM.Standard.A1.Flex** (Ampere ARM), 2 OCPU, 12 GB RAM. Sačuvaj SSH ključ.
   Ako piše „Out of capacity“, probaj drugi Availability Domain ili kasnije.
4. Na mašini (SSH): instaliraj Docker: `curl -fsSL https://get.docker.com | sh && sudo usermod -aG docker $USER`, pa se ponovo prijavi.
5. Nijedan port ne treba otvarati: saobraćaj ide kroz Cloudflare Tunnel.

### 2. Domen i Cloudflare Tunnel

1. Kupi domen na Cloudflare Registrar-u (dash.cloudflare.com, email mora biti potvrđen): **Domain Registration → Register Domains** → pretraga → **Purchase**.
   **Payment option: 1 year**, kontakt podaci (u javnom WHOIS-u su sakriveni), plaćanje → **Complete purchase**. Cloudflare naplaćuje samo cenu registra, bez marže.
2. Odmah posle kupovine: **Manage Domains** → domen → isključi **Auto-renew** (podrazumevano je uključen; mora se isključiti najkasnije 30 dana pre isteka).
   Potvrdi i ICANN mejl za verifikaciju registranta, inače registar blokira domen.
   Bez auto-renew Cloudflare ništa ne naplaćuje: šalje podsetnike, posle isteka domen još 40 dana može ručno da se obnovi, a posle 75 dana se oslobađa.
3. Cloudflare (nivo naloga, ne domena) → **Networking → Tunnels → Create Tunnel** → ime `tradecortex` → okruženje **Docker**. Kopiraj **token** (dugačak niz posle `--token`) u fajl, ne u chat.
4. Tunel → **Routes → Add route → Published application**: subdomain `api`, domain tvoj domen, Service URL **`http://api:8000`**; HTTP Host Header ostaje prazan.

### 3. Google prijava

Google Cloud Console → novi projekat **TradeCortex** → Google Auth Platform:
1. Branding: ime aplikacije, kontakt `ruperstilcki90@gmail.com`.
2. Clients → Create → **Web application** (ime „TradeCortex web“). Njegov Client ID ide i u server (`TC_GOOGLE_CLIENT_IDS`) i u aplikaciju (`google.webClientId`).
3. Clients → Create → **Android**: paket `app.tradecortex` i SHA-1 debug ključa (`./gradlew signingReport`). Kasnije još jedan za upload ključ i za Play App Signing.
4. Audience: dok je u „Testing“, dodaj test korisnike (svoj nalog i testere).

### 4. LLM ključ za sistemske modele

Google AI Studio (aistudio.google.com) → Get API key. Ključ ne ide u `.env`: unosiš ga u aplikaciji, Podešavanja → Admin → Sistemski modeli (šifruje se na serveru).
Preporuka: jedan brzi model sa ulogom „analiza“ i jedan jači sa ulogom „odluke“, plus rezervni.

### 5. Pokretanje

```bash
git clone https://github.com/ruperstilcki/tradecortex-android.git && cd tradecortex-android/server
cp .env.example .env && nano .env    # TC_SECRET_KEY, TC_GOOGLE_CLIENT_IDS, TC_ADMIN_EMAILS, TC_UID/TC_GID (id -u, id -g), TUNNEL_TOKEN
mkdir -p data && docker compose up -d --build
curl https://api.<domen>/health      # {"ok":true,...}
```

Ažuriranje: `git pull && docker compose up -d --build`.

### 6. Rezervna kopija (cron)

```bash
crontab -e
# svaki dan u 03:15, čuva 7 dana u data/backups
15 3 * * * cd $HOME/tradecortex-android/server && docker compose exec -T api python -m tradecortex.backup /data/backups 7 >> backup.log 2>&1
```

## Selidba na drugi server

```bash
docker compose down                      # stari server
scp -r data .env novi-server:~/tradecortex-android/server/
docker compose up -d --build             # novi server (isti TUNNEL_TOKEN → isti domen)
```

Aplikacija se ne menja: zna samo `https://api.<domen>`. Ugasi stari server tek kad novi radi (ne pokreći oba istovremeno sa istim tunelom).

## Petlje agenta

| Petlja | Interval | Šta |
|---|---|---|
| news | 60 s | preuzima izvore kojima je došlo vreme |
| analysis | 60 s | do 5 serija po 8 vesti kroz sistemske `analysis` modele |
| monitor | 20 s | SL, TP, trailing, vremenski stop; nadoknada iz sveća posle pauze |
| agent | 30 s | procene korisnika kojima je došao red (ili ih je pokrenula jaka vest) |
| snapshots | 1 h | vrednost portfolija i benchmark |
