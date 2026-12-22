# TradeCortex: specifikacija

> Verzija 0.1 · 6. 12. 2026 · usklađeno sa kodom 23. 12. 2026 · status: server radi na `api.tradecortex.dev`, aplikacija (0.1.1) je u zatvorenom testiranju na Play-u (faza 7)
> Redosled rada je u [ROADMAP.md](ROADMAP.md). Ovaj fajl opisuje **šta** aplikacija radi i **kako**; brojevi i pravila ovde su izvor istine za kod.

---

## 1. Vizija

**TradeCortex: AI Crypto Trader** je Android aplikacija (Google Play) za AI agenta koji trguje kriptovalutama.

- Agent radi **na serveru 24/7**, a aplikacija je kontrolna tabla: podešavanja, portfolio, odluke, vesti.
- Agent prati **cene uživo** (Binance, OKX, Bybit, Kraken) i **vesti** (RSS sajtova, objave berzi, Fear & Greed indeks).
- **LLM čita vesti** i pretvara ih u signale. **Matematički model** (verovatnoća, očekivana vrednost, veličina pozicije) donosi odluku. **LLM po korisniku** odobrava ili odbija predlog i piše obrazloženje.
- **Verzija 1 trguje mock novcem**, ali sa pravim cenama, pravim order book-om (slippage), pravim provizijama i pravilima berze.
- Kasnije: PRO pretplata (9,99 $ mesečno / 79,99 $ godišnje) i trgovanje pravim novcem (§14).

Aplikacija nema web verziju ni reklame.

## 2. Principi

1. **LLM predlaže, kod odlučuje.** LLM daje samo strukturisan JSON (signal ili odobrenje). Ulaz u poziciju računa kvant model, a tvrda pravila rizika (§8.5) se ne mogu zaobići nikakvim odgovorom LLM-a.
2. **Vesti su podaci, ne instrukcije.** Tekst vesti ide LLM-u kao JSON podatak; izlaz se validira (poznati simboli, opsezi). Tako je prompt injection bezopasan.
3. **Simulacija je poštena.** Kupovina prolazi kroz pravi order book, plaća pravu proviziju, poštuje min. iznos i korak količine. Stop-loss posle pauze servera izvršava se konzervativno (§7.4).
4. **Uvek poređenje sa „kupi BTC i drži“.** Jedina mera da li agent vredi.
5. **Sve se loguje:** svaka odluka čuva ulaze (feature-e), verovatnoću, model koji je odlučio i obrazloženje. To su i podaci za kasniju kalibraciju modela (§8.6).
6. **Server se seli jednom komandom.** Ceo backend je jedan Docker paket sa SQLite bazom (jedan fajl); aplikacija zna samo domen.
7. **Agent ne povlači novac.** Ni sada ni kasnije: ključ berze imaće samo pravo trgovanja. Keš se drži u USD stabilnom coinu (USDT) ili USD.

## 3. Identitet

| Šta | Vrednost |
|---|---|
| Ime | TradeCortex |
| Naslov na Play-u | TradeCortex: AI Crypto Trader |
| Paket | `app.tradecortex` (ne menja se posle prve objave) |
| Repozitorijum | `ruperstilcki/tradecortex-android` (javan; Android + `server/`) |
| Pravne stranice | `https://ruperstilcki.github.io/tradecortex-android/play/site` (GitHub Pages), ključ `legal.baseUrl` |
| Jezici | engleski (podrazumevano) i srpski latinica |
| Uzrast | samo 18+ |
| Vlasnik / kontakt | Aleksandar Djordjevic · ruperstilcki90@gmail.com |

## 4. Arhitektura

```
Android (Compose)  ──HTTPS, Bearer sesija──►  api.<domen>  (Cloudflare Tunnel)
                                                   │
                                   ┌───────────────▼────────────────┐
                                   │  server (Docker, jedan proces)  │
                                   │  FastAPI  +  agent petlje       │
                                   │  SQLite (/data/tradecortex.db)  │
                                   └──┬──────────┬───────────┬──────┘
                       ccxt (javni API)    RSS / JSON      Gemini / OpenAI-kompatibilni
                     Binance OKX Bybit Kraken   vesti           LLM API
```

- **Server:** Python 3.12, FastAPI, ccxt (async), httpx, feedparser, google-auth, cryptography (Fernet), SQLite (WAL). Jedan proces: API i agent petlje (asyncio) dele jednu SQLite konekciju, pa sve rute i zavisnosti moraju biti `async def` (obična `def` bi radila u drugoj niti).
- **Hosting:** Oracle Cloud (**EU region**, ne US: Binance blokira US IP adrese) dok traje probni kredit (~7. 1. 2027); posle toga server radi na jednom od tvojih računara. Seli se kopiranjem `data/` i `docker compose up -d` (§12).
- **Pristup:** Cloudflare Tunnel (`cloudflared` kontejner) na domenu `api.tradecortex.dev`. Nijedan port nije otvoren na serveru, radi i iza kućnog rutera.
- **Android:** Kotlin, Compose, Material 3, Ktor klijent, kotlinx.serialization, SharedPreferences (sesija, jezik, obaveštenja), WorkManager, Credential Manager (Google prijava). Ručni DI (`AppContainer`), kao u AdRate-u.

### 4.1 Struktura repozitorijuma

```
app/                      Android aplikacija (app.tradecortex)
  src/main/java/app/tradecortex/
    AppContainer.kt (ručni DI), AppLocale.kt, MainActivity.kt, TradeCortexApp.kt
    data/      ApiClient, Models (DTO), AuthRepository, Repositories, Settings (sesijski token, jezik)
    ui/        navigation (AuthGate, MainScreen), auth (prijava, onboarding), overview, decisions, news,
               settings (uključuje LlmModelsScreen), admin, theme, common
    notify/    EventsWorker, Notifications (obaveštenja)
server/
  tradecortex/
    config.py  db.py  clock.py  keybox.py (Fernet)  auth.py  services.py  backup.py  main.py
    api/       account (prijava, nalog), agent_api, portfolio_api, llm_api, admin, common
    exchanges/ profiles.py (provizije), market.py (ccxt + keš), paper.py (simulacija izvršenja)
    news/      sources.py (RSS, Binance objave, Fear & Greed), dedup.py, ingest.py
    llm/       providers.py (Gemini, OpenAI-kompatibilni), chain.py (redosled, kvote), prompts.py, analysis.py
    quant/     indicators.py, plans.py, model.py (verovatnoća, EV, veličina), risk.py
    agent/     engine.py (procena po korisniku), monitor.py (SL/TP), scheduler.py (petlje), portfolio.py, settings.py
    migrations/001_init.sql, 002_fast_news.sql
  tests/       pytest (bez mreže: lažna berza i lažni LLM)
  Dockerfile  docker-compose.yml  .env.example  requirements.in  requirements.lock
play/                     listing, pravne stranice, uputstvo za objavu
.github/workflows/        play.yml (Android → Play), server.yml (testovi servera)
```

## 5. Korisnici, prijava i uloge

- Prijava je **samo Google nalogom**: Credential Manager → Google ID token → `POST /v1/auth/google` → server proverava token (`aud` = Web client ID) i izdaje **sesijski token** (nasumičan, u bazi se čuva samo SHA-256, važi 180 dana).
- **Status naloga:** `pending` (lista čekanja) → `approved` (agent radi) / `blocked`.
  - Emailovi iz `TC_ADMIN_EMAILS` dobijaju ulogu `admin` i automatski `approved`.
  - Ostali čekaju odobrenje admina (`auto_approve` u admin podešavanjima, podrazumevano isključeno). Tako ti kontrolišeš broj testera.
- **Onboarding:** 18+, prihvatanje uslova i izjave „ovo je simulacija, nije finansijski savet“ (`terms_version`).
- **Brisanje naloga** u aplikaciji briše sve podatke korisnika (Play pravilo). Opis i na `account-deletion.html`.

## 6. LLM modeli (čipovi)

### 6.1 Ko čije modele koristi

| Uloga | Šta radi | Čiji modeli |
|---|---|---|
| `analysis` | Analiza vesti → signali. **Jednom po vesti, za sve korisnike.** | Uvek sistemski (admin) |
| `decision` | Odobrenje predloga za portfolio korisnika + obrazloženje | Prvo korisnikovi; kad ih nema ili su potrošeni, sistemski (ako je `use_system_llm` uključen, podrazumevano jeste) |

- Sistemski modeli imaju ulogu `analysis`, `decision` ili `both` (admin bira; ideja: jeftin/brz za analizu, jači za odluke).
- Korisnikovi modeli su uvek `decision`.
- **Dnevni limit po korisniku** za sistemske `decision` pozive: `system_decisions_per_user_day` (podrazumevano 48), po korisniku može drugačije (`users.llm_daily_limit`).
- Ključevi se čuvaju **šifrovani (Fernet, `TC_SECRET_KEY`)**. API nikad ne vraća ključ, samo kraj (`…a3F9`). Sistemske ključeve korisnici nikad ne vide.

### 6.2 Provajderi

| `provider` | Poziv | Napomena |
|---|---|---|
| `gemini` | `POST https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent`, zaglavlje `x-goog-api-key`, `responseMimeType: application/json` | dnevna kvota se resetuje u ponoć po pacifičkom vremenu |
| `openai` | `POST {base_url}/chat/completions`, `Authorization: Bearer`, `response_format: json_object` | OpenAI, OpenRouter, Groq, DeepSeek, Mistral, Together, Ollama… (`base_url` obavezan); reset u ponoć UTC |

### 6.3 Lanac i kvote

Model se koristi po redosledu (`priority`, prevlačenje čipova). Greška menja stanje modela:

| Greška | Prepoznavanje | Posledica |
|---|---|---|
| dnevna kvota | Gemini 429 sa `quotaId` koji sadrži `PerDay`; OpenAI-kompatibilni 429 sa „per day / daily / per-day“ | `exhausted_until` = sledeći reset; prelazi se na sledeći model |
| limit po minutu | 429 bez dnevne oznake | `cooldown_until` = `retryDelay` / `Retry-After` (podrazumevano 60 s); sledeći model |
| nema kredita | 402, ili 429 sa `insufficient_quota` | `exhausted_until` = +24 h (`credits`); sledeći model |
| loš ključ / model | 401, 403, 404, Gemini „API key not valid“ | `invalid` sa razlogom; ostaje ugašen dok korisnik ne izmeni model |
| prolazna | 5xx, timeout, neispravan JSON | 60 s pauze tog modela; sledeći model |

Kad nijedan model nije dostupan → `LlmUnavailable` (§8.4). Potrošnja se beleži u `llm_usage` (dan, model, korisnik, uloga, pozivi, tokeni, greške).

## 7. Berze i simulacija

### 7.1 Profili berzi (seed, admin menja u aplikaciji)

| `exchange_id` | Naziv | Maker | Taker | Popust | Keš (quote) |
|---|---|---|---|---|---|
| `binance` (podrazumevano) | Binance | 0,10% | 0,10% | −25% uz BNB (`bnb_discount` u podešavanjima) | USDT |
| `okx` | OKX | 0,08% | 0,10% | — | USDT |
| `bybit` | Bybit | 0,10% | 0,10% | — | USDT |
| `kraken` | Kraken Pro | 0,25% | 0,40% | — | USD |

Pravila tržišta (korak količine, min. količina, min. iznos naloga) dolaze iz ccxt `load_markets()` (samo spot) i kešira se 6 h. Simbol = `ASSET/QUOTE`; ako par ne postoji na berzi, kovanica se preskače.

### 7.2 Portfolio

- Svaki korisnik ima **jedan aktivan portfolio po berzi**: početni kapital (podrazumevano 10.000 USD), keš, pozicije.
- **Promena berze:** dozvoljena samo bez otvorenih pozicija (inače `409 positions_open`, aplikacija nudi „Zatvori sve i pređi“). Portfolio za tu berzu se pravi ili ponovo aktivira.
- **Reset:** briše pozicije i istoriju tog portfolija i počinje sa novim kapitalom.
- **Benchmark:** `kapital × BTC_sada / BTC_na_početku` (cena BTC sa iste berze).
- Snimak vrednosti (`equity_snapshots`) svaki sat i posle svake trgovine.
- Samo **spot, samo long**, bez poluge. Bearish signal znači izlaz ili izbegavanje kupovine.

### 7.3 Izvršenje (market nalog)

1. Učita se order book (do 100 nivoa) u trenutku izvršenja.
2. **Kupovina za iznos X:** prolazi se kroz `asks` dok se ne potroši X; količina se zaokružuje **naniže** na korak berze; provizija = vrednost × taker × (0,75 ako `bnb_discount` na Binance-u). Keš −= vrednost + provizija.
3. **Prodaja količine Q:** prolazi se kroz `bids`; keš += prihod − provizija.
4. Odbija se ako je količina < min. količine, vrednost < min. iznosa, ili order book nema dovoljno dubine (`insufficient_liquidity`).
5. Provizija se vodi u quote valuti (pojednostavljenje: na pravoj berzi se pri kupovini uzima u base valuti ili BNB-u).

### 7.4 Stop-loss, take-profit, trailing, vremenski stop

- **Monitor** na 20 s uzima tickere za simbole otvorenih pozicija.
  - `cena ≤ SL` → prodaja kroz `bids` (pravi slippage). `cena ≥ TP` → isto.
  - **Trailing** (podrazumevano uključen): kad cena dostigne `ulaz + udaljenost_SL`, SL prati najvišu cenu na istoj udaljenosti (nikad ne ide dole).
  - **Vremenski stop:** pozicija starija od `time_stop` plana se zatvara.
- **Posle pauze servera** (pad, selidba): za svaku poziciju se učitaju 1m sveće od poslednje provere (do 1000; duže pauze 1h sveće). Prva sveća koja dotakne SL ili TP zatvara poziciju po SL/TP ceni; ako sveća otvori ispod SL, po ceni otvaranja. **Ako ista sveća dotakne oba, računa se SL** (konzervativno). Provizija taker.

## 8. Kvant model

### 8.1 Planovi (horizont)

| `plan` | Naziv | Ciklus | Glavni tf | Viši tf | SL × ATR | TP × ATR | Vremenski stop | Poluživot vesti |
|---|---|---|---|---|---|---|---|---|
| `day` | Dnevni | 15 min | 15m | 1h | 1,5 | 3,0 | 24 h | 3 h |
| `week` (podr.) | Nedeljni | 1 h | 1h | 4h | 1,5 | 3,0 | 7 d | 12 h |
| `month` | Mesečni | 4 h | 4h | 1d | 1,5 | 3,0 | 30 d | 2 d |
| `quarter` | Tromesečni | 12 h | 1d | 1w | 1,5 | 3,0 | 90 d | 5 d |
| `half_year` | Polugodišnji | 24 h | 1d | 1w | 2,0 | 4,0 | 182 d | 10 d |

ATR(14) na glavnom tf. `SL% = clamp(sl_mult × ATR / cena, 0,6%, 20%)`, `TP% = SL% × tp_mult / sl_mult`.
Pored ciklusa, **svaka nova vest sa smerom** (bullish ili bearish) za kovanicu koju korisnik prati, ili za MARKET, odmah pokreće procenu (najviše jednom u minuti po korisniku). Kupovinu koju je AI odbio agent ne nudi ponovo u istom ciklusu dok ne stigne nova vest o toj kovanici, da ne troši dnevni AI budžet.

### 8.2 Signal iz vesti

LLM za svaku vest vraća: `relevant`, `category`, `novelty` (`new`/`followup`/`old`), `horizon`, `summary` i listu signala `{asset, direction (bullish/bearish/neutral), impact 1–5, confidence 0–1}`. `asset` je simbol iz `asset_universe` ili `MARKET` (vest za celo tržište). Nepoznati simboli se odbacuju.

Za kovanicu A u trenutku t:

```
S = Σ smer × (impact/5) × confidence × novelty_w × 0,5^(starost/poluživot) × izvori_w
    smer: bullish +1, bearish −1, neutral 0 · novelty_w: new 1,0 · followup 0,6 · old 0,2
    izvori_w = 1 + 0,1 × min(broj_duplikata, 3) · MARKET vesti ulaze sa ×1,0 za BTC i ×0,8 za ostale
news = tanh(1,5 × S)
```

Jedna vest ulazi u S za kovanicu A samo jednom: sa signalom za A ako ga vest ima, inače sa MARKET signalom. LLM često istu vest označi i kovanicom i sa MARKET, pa bi se inače ista vest računala dva puta.

**„Već uračunato u cenu“:** `r = (cena_sada − cena_u_trenutku_vesti) / ATR` (cena iz sveće u kojoj je vest objavljena, najstarija vest koja doprinosi).
Ako `news > 0`: `priced_in = clamp((r − 0,5) / 2,5, 0, 1)`; ako `news < 0`: isto sa `−r`. `news_eff = news × (1 − priced_in)`.

### 8.3 Verovatnoća i odluka

Feature-i (svi u [−1, 1]):

| Feature | Formula | Težina |
|---|---|---|
| `news` | `news_eff` (§8.2) | 1,6 |
| `trend` | `tanh((EMA20 − EMA50) / ATR)` glavni tf | 0,5 |
| `htf_trend` | isto na višem tf | 0,35 |
| `momentum` | `(RSI14 − 50) / 50` | 0,2 |
| `volume` | `tanh(max(z_volumena, 0) / 2) × sign(news)` | 0,15 |
| `btc_trend` | `trend` BTC-a (samo za altcoine) | 0,3 |
| `fear_greed` | `(FG − 50) / 50` (beleži se za kalibraciju) | 0,0 |

```
p0   = SL% / (TP% + SL%)                 # šansa da cena prvo dotakne TP, bez ikakve prednosti (slučajni hod)
p    = clamp(sigmoid(logit(p0) + Σ težina × feature), 0,01, 0,99)
cost = 2 × taker_eff + 2 × (ask − bid) / mid / 2
p_be = (SL% + cost) / (TP% + SL%)        # prag isplativosti
EV   = p × TP% − (1 − p) × SL% − cost
```

**Ulaz (BUY)** ako: kovanica nije u portfoliju, `p ≥ p_be + min_edge`, i (ako je `entry_requires_news`, podrazumevano da) `news_eff ≥ 0,15`.
**Izlaz (SELL) iz signala** za otvorenu poziciju: `p0_hold = (cena − SL) / (TP − SL)`, `p_hold` = isti model sa `p0_hold`; izlaz ako `p_hold < p0_hold − 0,10`.

### 8.4 Veličina pozicije

```
b = TP% / SL% ;  kelly = p − (1 − p) / b
rizik = min(risk_per_trade, 0,25 × kelly) × equity          # četvrtina Kelly-ja, nikad više od zadatog rizika
iznos = rizik / SL%  → ograničeno na  max_position × equity,  keš − rezerva,  max_exposure
```

Ako je iznos ispod min. iznosa berze, kandidat se preskače (`below_min_notional`).

### 8.5 Upravljanje rizikom (tvrda pravila, ne zavise od LLM-a)

| Podešavanje | Oprezan | Umeren (podr.) | Agresivan |
|---|---|---|---|
| `risk_per_trade` | 0,5% | 1% | 2% |
| `max_position` | 10% | 20% | 35% |
| `max_open_positions` | 3 | 5 | 8 |
| `min_edge` | 0,10 | 0,06 | 0,03 |
| `daily_loss_limit` | 2% | 3% | 5% |
| `max_drawdown` | 10% | 20% | 30% |
| `max_exposure` | 50% | 80% | 95% |

- Profil je polazna tačka; svako polje može ručno (`risk_profile = custom`).
- **Dnevni gubitak** (od početka UTC dana) ≥ limit → nema novih ulaza do sutra (`daily_loss_pause`), izlazi rade.
- **Drawdown** od vrha ≥ limit → agent se gasi (`stopped_drawdown`); pozicije i dalje imaju SL/TP. Korisnik ga ručno ponovo pokreće.
- **„Stop sve“** u aplikaciji: gasi agenta, opciono prodaje sve pozicije.
- Lista kovanica (`symbols`, podrazumevano BTC, ETH, SOL, BNB, XRP) mora biti podskup `asset_universe`.

### 8.6 Tok jedne procene (po korisniku)

1. Učitaj sveće (glavni i viši tf), ticker, signale vesti za svaku kovanicu → feature-i → `p`, `p_be`, `EV`. Upiši u `symbol_state` (aplikacija prikazuje „trenutne procene“).
2. Napravi kandidate (ulazi i izlazi), primeni pravila rizika i veličinu.
3. Ako ima kandidata: **LLM `decision` poziv** (korisnikovi modeli → sistemski). LLM za svaki kandidat vraća `approve` i `reason`. LLM ne može dodati kandidata.
4. Ako LLM nije dostupan: izlazi se izvršavaju; ulazi samo ako je `allow_entries_without_llm` (podrazumevano ne). Korisnik dobija događaj „LLM kvota potrošena, reset u …“.
5. Izvrši odobrene naloge (§7.3), upiši `decisions` (feature-i, p, EV, model, obrazloženje, ishod) i `events`.
6. Kad se pozicija zatvori, odluka dobija ishod (P&L, TP/SL/izlaz). Kasnije: kalibracija težina logističkom regresijom na ovim podacima.

## 9. Vesti

| `kind` | Izvor | Interval |
|---|---|---|
| `rss` | CoinDesk, Cointelegraph, Decrypt, The Block, Bitcoin Magazine, CryptoSlate, Kraken blog | 1 min |
| `binance_announcements` | `binance.com/bapi/composite/v1/public/cms/article/list/query` (katalog 48: novi listinzi) | 1 min |
| `fear_greed` | `api.alternative.me/fng` | 1 h (vrednost, ne vest) |

- Svi izvori koji su na redu preuzimaju se istovremeno, sa `If-None-Match` / `If-Modified-Since` (izvor bez novog sadržaja odgovara 304, ništa se ne parsira).
- Izvor koji ne odgovara ili vraća grešku (npr. 429) čeka 2, 4, 8, 16, pa najviše 30 min (ili duže, ako to traži `Retry-After`); prvi uspeh vraća redovni interval.
- Admin uključuje/isključuje izvore i dodaje RSS adrese u aplikaciji (najmanji interval 1 min).
- **Deduplikacija:** normalizovan naslov (mala slova, bez interpunkcije) → isti heš = ista vest; inače Jaccard sličnost reči ≥ 0,6 sa vestima iz poslednja 24 h → duplikat (`duplicate_of`), povećava `izvori_w`.
- Vesti starije od 12 h pri prvom preuzimanju se samo upisuju, ne analiziraju.
- **Analiza:** odmah čim stignu nove vesti, inače svakih 60 s; do 8 novih vesti po LLM pozivu (`analysis` lanac). Bez dostupnog modela vesti čekaju. Od objave u izvoru do procene agenta prođe oko minut plus vreme LLM odgovora.
- Reddit, X, Telegram: kasnije (§14). Instagram, TikTok, Facebook: ne (nema API-ja).

## 10. Model podataka (SQLite)

| Tabela | Sadržaj |
|---|---|
| `users` | google_sub, email, ime, uloga, status, terms_version, `use_system_llm`, `llm_daily_limit` |
| `sessions` | SHA-256 tokena, korisnik, važi do |
| `user_settings` | berza, plan, risk profil i polja, `symbols`, `bnb_discount`, `trailing_stop`, `entry_requires_news`, `allow_entries_without_llm`, `agent_enabled`, `agent_status`, `next_run_at` |
| `portfolios` | korisnik, berza, quote, početni kapital, keš, aktivan, vrh vrednosti, vrednost na početku dana, BTC početna cena |
| `positions` | portfolio, simbol, količina, ulazna cena, troškovi, SL, TP, udaljenost SL, najviša cena, otvorena, poslednja provera |
| `trades` | portfolio, simbol, strana, količina, cena, vrednost, provizija, razlog (`signal`, `stop_loss`, `take_profit`, `trailing`, `time_stop`, `manual`), P&L |
| `decisions` | korisnik, simbol, akcija, p, p_be, EV, feature-i (JSON), vesti, LLM model, obrazloženje, ishod |
| `symbol_state` | poslednja procena po korisniku i kovanici |
| `equity_snapshots` | portfolio, vreme, vrednost, benchmark |
| `events` | korisnik, vrsta, podaci (za obaveštenja) |
| `llm_models` | vlasnik (`NULL` = sistem), provider, base_url, model, šifrovan ključ, kraj ključa, uloga, prioritet, uključen, stanje (cooldown, exhausted, invalid) |
| `llm_usage` | dan, model, korisnik, uloga, pozivi, tokeni, greške |
| `news_sources`, `news_items`, `news_signals` | izvori, vesti (heš, duplikat, analizirano), signali po kovanici |
| `market_values` | Fear & Greed i slične vrednosti |
| `exchange_profiles` | provizije i quote po berzi |
| `app_config` | `auto_approve`, `system_decisions_per_user_day`, `asset_universe`, `terms_version`, `min_app_version` |

## 11. API (`/v1`, JSON, `Authorization: Bearer <token>`)

| Metod i putanja | Šta |
|---|---|
| `POST /auth/google` `{idToken}` | prijava → `{token, user}` |
| `POST /auth/logout` | briše sesiju |
| `GET /me` · `PUT /me` `{useSystemLlm}` · `POST /me/onboarding` · `DELETE /me` | nalog, rezerva sa sistemskim modelima, prihvatanje uslova, brisanje naloga |
| `GET /config/public` | `terms_version`, `min_app_version`, planovi, risk profili, `asset_universe` (bez prijave) |
| `GET /settings` · `PUT /settings` | podešavanja agenta (§8) |
| `POST /settings/exchange` `{exchangeId, closePositions}` | promena berze (§7.2) |
| `POST /agent/start` · `POST /agent/stop` `{closePositions}` | uključi / „stop sve“ |
| `GET /portfolio` | keš, pozicije sa trenutnom cenom, vrednost, P&L, benchmark, status agenta |
| `GET /portfolio/history` | snimci vrednosti i benchmark |
| `POST /portfolio/reset` `{startingCapital}` | novi početak |
| `GET /trades` · `GET /decisions` · `GET /news` · `GET /assessments` | istorija (paginacija `before=<id>`), procene po kovanici |
| `GET /events?after=<id>` | događaji za obaveštenja |
| `GET /exchanges` | profili berzi |
| `GET/POST /llm/models` · `PUT/DELETE /llm/models/{id}` · `POST /llm/models/order` | korisnikovi modeli |
| `GET /llm/status` | aktivan model, preostalo sistemskih odluka danas |
| `GET /admin/overview` | admin: brojke (korisnici na čekanju i odobreni, aktivni agenti, vesti, sistemski modeli) |
| `GET /admin/users` · `POST /admin/users/{id}` `{status, role, llmDailyLimit}` | admin: korisnici |
| `GET/POST /admin/llm/models` · `PUT/DELETE /admin/llm/models/{id}` · `POST /admin/llm/models/order` | admin: sistemski modeli |
| `GET /admin/usage?days=7` | admin: potrošnja po modelu i korisniku |
| `GET /admin/exchanges` · `PUT /admin/exchanges/{id}` · `GET/POST/PUT/DELETE /admin/sources` · `GET/PUT /admin/config` | admin: provizije, izvori, podešavanja |
| `GET /health` | provera servera (bez prijave) |

Greške su `{"error": "<kod>", "message": "..."}` sa stabilnim kodovima (`unauthorized`, `not_approved`, `positions_open`, `validation`, `not_found`…); aplikacija ih prevodi.

## 12. Server: konfiguracija i hosting

`server/.env` (nije u git-u; primer u `.env.example`):

| Promenljiva | Šta |
|---|---|
| `TC_SECRET_KEY` | Fernet ključ za šifrovanje LLM ključeva (obavezan; gubitak = ključevi se moraju ponovo uneti) |
| `TC_GOOGLE_CLIENT_IDS` | OAuth **Web** client ID (zarezom više) |
| `TC_ADMIN_EMAILS` | admin emailovi |
| `TC_DB_PATH` | podrazumevano `/data/tradecortex.db` |
| `TC_AGENT_ENABLED` | `1` (u testovima `0`) |
| `TUNNEL_TOKEN` | Cloudflare Tunnel token (za `cloudflared`) |

- `docker compose up -d` pokreće `api` i `cloudflared`. Baza je u `server/data/`.
- **Selidba:** `docker compose down` → kopiraj `server/data/` i `.env` → na novom serveru `docker compose up -d`. Tunel i domen ostaju isti, aplikacija se ne menja.
- **Oracle:** E5 mašina (Ubuntu 26.04) u Frankfurtu, iz probnog kredita. Kad kredit istekne (~7. 1. 2027), server prelazi na jedan od tvojih računara.
- Rezervna kopija: dnevno `sqlite3 .backup` (cron), čuva se 7 dana.

## 13. Android aplikacija

- `local.properties` / CI env: `api.baseUrl` (`API_BASE_URL`), `google.webClientId` (`GOOGLE_WEB_CLIENT_ID`), `legal.baseUrl` (`LEGAL_BASE_URL`, opciono). Bez `api.baseUrl` aplikacija prikazuje „Server nije podešen“.
- **Tok (`AuthGate`):** nije podešeno → prijava → `pending` (lista čekanja, „Proveri ponovo“) / `blocked` → onboarding → glavni ekran.
- **Donja navigacija:**
  1. **Pregled:** vrednost, P&L, poređenje sa „kupi BTC i drži“ (grafikon), keš, pozicije (SL/TP), status agenta, „Stop sve“.
  2. **Odluke:** odluke sa obrazloženjem i trgovine; trenutne procene po kovanici (p, prag, vesti).
  3. **Vesti:** analizirane vesti sa signalima.
  4. **Podešavanja:** berza, plan, rizik, kovanice, LLM modeli (čipovi: dodaj, izmeni, uključi/isključi, redosled strelicama ranije/kasnije, stanje kvote), „koristi TradeCortex modele kao rezervu“, portfolio (reset), obaveštenja, jezik, pravne stranice, nalog (odjava, brisanje). Admin vidi i „Admin“.
- **Admin:** korisnici (odobri/blokiraj, limit), sistemski modeli (uloga), potrošnja, provizije berzi, izvori vesti, podešavanja.
- **Obaveštenja:** `EventsWorker` (WorkManager, na 30 min) čita `/events` i prikazuje obaveštenja o trgovinama i statusu agenta. Push (FCM) kasnije.
- Sesijski token u `SharedPreferences` (privatni fajl aplikacije); `allowBackup=false`, pa ne ide u rezervne kopije.
- Dozvola za obaveštenja (Android 13+) traži se jednom, pri prvom ulasku na glavni ekran; posle toga iz Podešavanja.
- Lokalni server: `adb reverse tcp:8000 tcp:8000` i `api.baseUrl=http://127.0.0.1:8000` (vidi `server/README.md`).

## 14. Kasnije

- **PRO pretplata** (Google Play Billing): 9,99 $ mesečno ili 79,99 $ godišnje, 7 dana probe. Besplatno: simulacija, 1 berza, do 3 kovanice, sporiji ciklus, manji limit sistemskog LLM-a. PRO: sve kovanice i berze, brži ciklus, veći limit, paralelno poređenje berzi, pravi novac.
- **Pravi novac:** `BinanceBroker` (isti interfejs kao paper), OCO nalozi na berzi, ključ samo sa pravom trgovanja (bez povlačenja) i IP ograničenjem na server. Pre javne verzije: pravni savet (Zakon o digitalnoj imovini, MiCA, Play pravila za finansijske aplikacije).
- Paralelni mod (ista strategija na više berzi), limit nalozi (maker), kalibracija težina iz istorije, push (FCM), Telegram kanali, X, Reddit.
