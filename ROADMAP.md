# TradeCortex: roadmap

> Šta i kako je opisano u [SPEC.md](SPEC.md). Ovde stoji **redosled**.
> Faze idu redom, a svaka se završava nečim što radi.
> **Trenutno (7. 12. 2026):** faze 0–5 su gotove i proverene: 56 testova servera, 9 Android testova, živa provera na 4 berze
> (prava mock kupovina SOL/USDT), aplikacija na emulatoru protiv lokalnog servera, lint bez grešaka, release sa R8.
> **10. 12. 2026:** server radi na https://api.tradecortex.dev (privremena Oracle mašina iz probnog kredita), prijava i sistemski modeli rade sa telefona.
> **Sledeće:** prvo izdanje je odobreno i prijava sa Play-a radi; skupljaju se testeri (12 × 14 dana); kad probni kredit istekne (~7. 1. 2027), server se seli na jedan od tvojih računara.

| Faza | Cilj | Status |
|---|---|---|
| 0 | Osnova projekta | ✅ |
| 1 | Server: berze i simulacija | ✅ |
| 2 | Server: vesti i LLM lanac | ✅ |
| 3 | Server: kvant model i agent | ✅ |
| 4 | Server: API, prijava, admin | ✅ |
| 5 | Android aplikacija | ✅ |
| 6 | Hosting (Oracle + Cloudflare) | 🔄 radi od 10. 12.; ostaje selidba |
| 7 | Zatvoreno testiranje na Play-u | 🔄 |
| 8 | PRO pretplata | ⏳ kasnije |
| 9 | Pravi novac | ⏳ kasnije |

---

## Faza 0: Osnova projekta

- [x] Git repozitorijum (`main`), Gradle kostur kao u AdRate-u, verzija iz `gradle.properties`
- [x] SPEC.md i ROADMAP.md
- [x] `server/`: Python paket, Dockerfile, docker-compose, `requirements.lock`, pytest
- [x] `.github/workflows/server.yml` (testovi servera) i `play.yml` (Android → Play)

## Faza 1: Server: berze i simulacija

- [x] Profili berzi (Binance, OKX, Bybit, Kraken) i efektivne provizije (BNB popust)
- [x] ccxt tržišni podaci (samo spot) sa kešom: pravila, order book, sveće, tickeri
- [x] Simulacija market naloga kroz order book (korak količine, min. iznos, dubina)
- [x] Portfolio, pozicije, trgovine, benchmark, snimci vrednosti
- [x] Monitor: SL, TP, trailing, vremenski stop; nadoknada posle pauze iz 1m sveća
- [x] Testovi bez mreže (lažna berza)

## Faza 2: Server: vesti i LLM lanac

- [x] Izvori: RSS, Binance objave, Fear & Greed; deduplikacija
- [x] Provajderi: Gemini i OpenAI-kompatibilni; prepoznavanje kvota i grešaka
- [x] Lanac modela: redosled, cooldown, dnevni reset (Pacific / UTC), krediti, loš ključ
- [x] Sistemski i korisnikovi modeli, šifrovani ključevi, dnevni limit po korisniku, `llm_usage`
- [x] Analiza vesti u serijama (do 8), validacija JSON-a, odbacivanje nepoznatih simbola
- [x] Testovi (lažni HTTP odgovori)

## Faza 3: Server: kvant model i agent

- [x] Indikatori: EMA, RSI, ATR, z-skor volumena
- [x] Planovi (dan, nedelja, mesec, tromesečje, pola godine) i risk profili
- [x] Signal vesti (poluživot, novost, duplikati, MARKET), „već uračunato“
- [x] Verovatnoća, prag isplativosti, EV, četvrtina Kelly-ja, ograničenja
- [x] Pravila rizika: dnevni gubitak, drawdown, izloženost, broj pozicija
- [x] LLM odobrenje kandidata; rad bez LLM-a (samo izlazi, a ulazi samo ako korisnik to uključi)
- [x] Planer: ciklus po planu, jaka vest odmah, snimci vrednosti, događaji
- [x] Testovi

## Faza 4: Server: API, prijava, admin

- [x] Google ID token → sesija; lista čekanja; admin emailovi
- [x] Endpointi iz SPEC §11, greške sa stabilnim kodovima
- [x] Brisanje naloga sa svim podacima
- [x] Testovi API-ja (lažna Google provera)

## Faza 5: Android aplikacija

- [x] Prijava (Credential Manager), AuthGate, lista čekanja, onboarding (18+, uslovi, izjava)
- [x] Pregled: vrednost, P&L, benchmark grafikon, pozicije, status agenta, „Stop sve“
- [x] Odluke i trgovine, procene po kovanici, vesti
- [x] Podešavanja: berza, plan, rizik, kovanice, portfolio, jezik, pravno, nalog
- [x] LLM čipovi: dodaj, izmeni, uključi/isključi, redosled, stanje kvote
- [x] Admin: korisnici, sistemski modeli, potrošnja, provizije, izvori, podešavanja
- [x] Obaveštenja (`EventsWorker`)
- [x] Engleski i srpski latinica; release build sa R8

## Faza 6: Hosting

Uputstvo korak po korak: `server/README.md`.

- [x] **Ti:** Oracle Cloud nalog (Frankfurt), bez Pay As You Go
- [x] Mašina: E5, 1 OCPU / 6 GB, iz probnog kredita (kredit ističe ~7. 1. 2027)
- [ ] **Ti:** kad kredit istekne, server se seli na jedan od tvojih računara (ne mora biti ovaj); koraci u `server/README.md` → Selidba
- [x] **Ti:** domen tradecortex.dev (godinu dana, bez automatske obnove), Cloudflare Tunnel → `api.tradecortex.dev`
- [x] **Ti:** Google Cloud projekat TradeCortex: OAuth Web klijent + Android debug klijent (upload i Play App Signing SHA-1 u fazi 7)
- [x] **Ti:** Gemini API ključ (projekat „TradeCortex AI“, besplatni nivo); sistemski modeli gemini-3.5-flash-lite, gemini-3.8-flash, gemini-4-hydrogen
- [x] Docker na serveru, `.env`, `docker compose up -d`, `https://api.tradecortex.dev/health` odgovara
- [x] Dnevna rezervna kopija baze (cron 03:15 UTC, 7 dana)

**Gotovo kad:** prijava sa telefona radi, admin dodaje sistemski model, agent analizira vesti i pravi mock trgovine.

## Faza 7: Zatvoreno testiranje na Play-u

- [x] `play/`: listing (en, sr), pravne stranice (privatnost, uslovi, brisanje naloga), uputstvo
- [x] GitHub repo `ruperstilcki/tradecortex-android` (javan) i GitHub Pages za pravne stranice
- [x] Ikonica 512×512, baner 1024×500 i 5 snimaka ekrana sa pravim podacima (dodati Odluke i Trgovine kad ih bude)
- [x] Upload ključ (`upload-keystore.jks` + `keystore.properties`, van git-a); potpisan `bundleRelease` radi
- [x] Google prijava za upload ključ i Play ključeve (klasični, PQC i ključ za Android 16 i starije, dodat 16. 12. 2026 posle neuspele prijave sa Play-a); OAuth aplikacija objavljena (In production)
- [x] Prvo ručno izdanje 0.1.0 (versionCode 1) na Closed testing – Alpha, poslato na pregled 10. 12. 2026, odobreno do 16. 12.; 0.1.1 ide preko CI-ja
- [x] CI tajne, `PLAY_TRACK=alpha`; `PLAY_RELEASE_STATUS` obrisan posle prvog odobrenja (16. 12. 2026), pa CI šalje izdanja testerima
- [x] Sign-in details (nalog za recenzente odobren), Data safety, Content rating, Target audience 18+, Financial features
- [ ] Testeri (12, 14 dana); admin ih odobrava u aplikaciji

## Faza 8: PRO pretplata (kasnije)

- [ ] Play Billing: 9,99 $ mesečno, 79,99 $ godišnje, 7 dana probe
- [ ] Server proverava kupovinu (Play Developer API) i postavlja nivo korisnika
- [ ] Ograničenja besplatnog nivoa (SPEC §14)

## Faza 9: Pravi novac (kasnije)

- [ ] Pravni savet pre javne verzije
- [ ] `BinanceBroker` (isti interfejs kao paper), OCO nalozi, provera stanja
- [ ] Ključ samo sa trgovanjem, IP ograničenje na server, šifrovan
- [ ] Mali iznosi, prvo samo za admina

## Kasnije (TODO)

- Paralelni mod: ista strategija na više berzi istovremeno
- Kalibracija težina modela iz istorije odluka (logistička regresija), Brier skor
- Limit nalozi (maker provizija) za duže planove
- Push obaveštenja (FCM), Telegram kanali, X, Reddit
