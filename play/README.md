# TradeCortex: objava na Google Play

Sve za objavu je u ovom folderu. Tekstovi za prodavnicu su na engleskom (`listing/en-US`) i srpskom (`listing/sr`), a uputstvo je na srpskom.
Server (Oracle, Cloudflare Tunnel, Google prijava, Gemini ključ) je opisan u [../server/README.md](../server/README.md) i ide **pre** ovoga: aplikacija bez servera ne radi.

| Šta | Gde |
|---|---|
| Naziv, kratak i pun opis | `listing/<jezik>/title.txt`, `short_description.txt`, `full_description.txt` |
| Ikonica 512×512, baner 1024×500, snimci ekrana | `listing/en-US/images/` (vidi korak 4.4) |
| „Šta je novo“ za sledeće izdanje | `whatsnew/whatsnew-en-US` (najviše 500 znakova) |
| Pravne stranice | `site/` (politika privatnosti, uslovi, brisanje naloga) |

Redosled: **1** sajt → **2** server (server/README.md) → **3** upload ključ → **4** telefon: prvi admin, sistemski model, nalog za recenzente → **5** Play Console i prvo izdanje → **6** automatsko slanje sa GitHub-a.

---

## 1. Sajt sa pravnim stranicama (GitHub Pages)

Repo `ruperstilcki/tradecortex-android` (javan, kao ostali). GitHub → repo → **Settings → Pages** → Source **Deploy from a branch**, Branch `main`, folder `/ (root)` → Save. `.nojekyll` u korenu je već tu. Adrese:

- https://ruperstilcki.github.io/tradecortex-android/play/site/privacy.html
- https://ruperstilcki.github.io/tradecortex-android/play/site/terms.html
- https://ruperstilcki.github.io/tradecortex-android/play/site/account-deletion.html

Aplikacija otvara iste stranice (`legal.baseUrl`, podrazumevano `https://ruperstilcki.github.io/tradecortex-android/play/site`).
Kad menjaš uslove: promeni datum „Effective / Važi od“ i verziju, pa u aplikaciji Admin → Config podigni **Terms version**, da svi ponovo prihvate.

## 2. Server

Ceo postupak je u `server/README.md` (koraci 1–6). Na kraju moraš imati:

```properties
# local.properties (nije u git-u)
api.baseUrl=https://api.<tvoj-domen>
google.webClientId=....apps.googleusercontent.com   # Web client iz Google Cloud-a, isti kao TC_GOOGLE_CLIENT_IDS
```

## 3. Upload ključ (jednom)

Iz korena projekta, u običnom terminalu (pita lozinku; izmisli jaku i sačuvaj je u password manager):

```bash
cd ~/Projects/AndroidStudioProjects/TradeCortex
/snap/android-studio/current/jbr/bin/keytool -genkeypair -v -keystore upload-keystore.jks -alias upload \
  -keyalg RSA -keysize 4096 -validity 10000 -dname "CN=Aleksandar Djordjevic"
```

Pa napravi `keystore.properties` (u korenu, nije u git-u):

```properties
storeFile=upload-keystore.jks
storePassword=<lozinka>
keyAlias=upload
keyPassword=<lozinka>
```

**Napravi rezervnu kopiju oba fajla** (USB i password manager). SHA-1 upload ključa ide u Google Cloud kao Android klijent `TradeCortex upload` (server/README.md, korak 3):

```bash
/snap/android-studio/current/jbr/bin/keytool -list -v -keystore upload-keystore.jks -alias upload | grep SHA1
```

## 4. Telefon: prvi admin, sistemski model i nalog za recenzente

1. Telefon na USB-u (Developer options → USB debugging): `./gradlew installDebug`. Prijavi se adresom koja je u `TC_ADMIN_EMAILS`: ona je odmah odobrena i admin.
2. Podešavanja → Admin → **Models** → Add model: Google Gemini, ključ iz AI Studio-a, uloga **analysis** (vesti). Drugi model (može isti ključ) sa ulogom **decisions** (provera kupovina). Bez sistemskog modela vesti se ne analiziraju i agent ne kupuje.
3. Na telefonu (ili u emulatoru) se jednom prijavi nalogom za recenzente `ruperstilcki.review@gmail.com`, pa ga sa admin naloga odobri: Admin → **Users** → Approve. Google-ov recenzent mora odmah da uđe, a novi nalozi inače čekaju na listi.
4. Snimci ekrana za prodavnicu (bez lažnih podataka) su u `listing/en-US/images/phoneScreenshots/`. Play prima najviše odnos 2:1, pa se telefon od 1080×2400 privremeno prebaci na 1080×2160: `adb shell wm size 1080x2160`, snimanje `adb exec-out screencap -p > N_ime.png`, na kraju `adb shell wm size reset`. Kad agent napravi odluke i trgovine, dodaj i te ekrane. Ikonica (`icon.png`, 512×512) i baner (`featureGraphic.png`, 1024×500) su nacrtani iz ikonice aplikacije.

## 5. Play Console i prvo izdanje

1. **Create app**: App name `TradeCortex: AI Crypto Trader` (iz `listing/en-US/title.txt`), Default language English (United States) – en-US, **App**, **Free**, potvrde → Create app.
2. **Store settings**: App category **Finance**, Contact details: e-mail `ruperstilcki90@gmail.com`, website `https://ruperstilcki.github.io/tradecortex-android/play/site/`.
3. **Main store listing**: tekstovi iz `listing/en-US/` (Add translations → Serbian, iz `listing/sr/`), slike iz `listing/en-US/images/`.
4. **App content**:
   - **Privacy policy**: `https://ruperstilcki.github.io/tradecortex-android/play/site/privacy.html`
   - **App access** („Sign-in details“): All or some functionality is restricted → **+ Add new instructions**. Adresa `ruperstilcki.review@gmail.com` i njena lozinka (upisuješ je ti, ne šalji je nikome), uz uputstvo:
     „Tap ‘Sign in with Google’ and sign in with the Google account above. Confirm you are 18+ and accept the terms; the account is already approved. The Overview tab shows the agent: tap ‘Start agent’. All trading is simulated (paper money).“
   - **Ads**: **No, my app does not contain ads**.
   - **Content rating** (upitnik): kategorija „All other app types“; nema nasilja, kockanja, korisničke komunikacije ni deljenja lokacije. Trgovina je simulacija, ne kockanje.
   - **Target audience**: samo **18 and over**.
   - **Financial features**: aplikacija ne nudi finansijske usluge (nema pravog novca, berze ni novčanika; samo simulacija). Izaberi opciju koja to kaže. Kad dođe trgovina pravim novcem (SPEC §14), ovo se menja i treba pravni savet pre objave.
   - **Data safety**:
     - Personal info: **Name**, **Email address**, **User IDs** (svrha: Account management, App functionality)
     - App activity: **App interactions** (podešavanja agenta, trgovine), **Other user-generated content** (sopstveni AI ključevi)
     - Location: **Approximate location**, samo zbog IP adrese u tehničkim zapisima servera (svrha: Fraud prevention, security, and compliance)
     - Ništa se ne deli sa trećim stranama i ne prodaje; sve je šifrovano u prenosu; brisanje je moguće (u aplikaciji i preko stranice).
   - **Data deletion**: `https://ruperstilcki.github.io/tradecortex-android/play/site/account-deletion.html`
   - Government apps, News, Health: ne.
5. **Prvi AAB ručno** (Google ne prima prvi build preko API-ja). Lokalni build ima `versionCode` 1, a GitHub posle šalje veće brojeve (broj commit-a). `api.baseUrl` i `google.webClientId` moraju biti u `local.properties`:
   ```bash
   export JAVA_HOME=/snap/android-studio/current/jbr
   ./gradlew bundleRelease
   # app/build/outputs/bundle/release/app-release.aab
   ```
   Test and release → Testing → **Closed testing** → Closed testing – Alpha → Manage track: Countries / regions, Testers (lista sa 12+ testera), pa **Create new release** → otpremi AAB → Next → Save → Publishing overview → **Send changes for review**.
6. Posle otpremanja: Play Console → **Protected with Play** → Play Store protection → Manage Play app signing → **App signing key certificate**: svaki SHA-1 koji tu piše (classical, PQC i ključ za Android 16 i starije) dodaj u Google Cloud kao poseban **Android** klijent za `app.tradecortex`. Bez toga prijava ne radi u verziji sa Play-a: Google odbije posle izbora naloga (u logu „This android application is not registered to use OAuth2.0“, pa „[16] Account reauth failed.“).
   Provera na telefonu sa verzijom sa Play-a (pokazuje otisak koji Google zaista proverava; Android 16 dobija ključ „za Android 16 i starije“):
   ```bash
   adb pull $(adb shell pm path app.tradecortex | sed -n 's/^package://p' | grep base.apk) /tmp/play-base.apk
   JAVA_HOME=/snap/android-studio/current/jbr PATH=/snap/android-studio/current/jbr/bin:$PATH ~/Android/Sdk/build-tools/36.0.0/apksigner verify --print-certs /tmp/play-base.apk | grep SHA-1
   ```
7. Lični developer nalog: pre produkcije je obavezno **zatvoreno testiranje sa najmanje 12 testera, 14 dana zaredom**. Testere odobravaš u Admin → Users (ili uključi Admin → Config → „Approve new users automatically“).

## 6. Automatsko slanje sa GitHub-a

Svaki `git push` na `main` koji menja aplikaciju pokreće `.github/workflows/play.yml`: testovi → AAB potpisan upload ključem → **Closed testing – Alpha**. Promene u `server/` pokreću `.github/workflows/server.yml` (testovi servera); server se ažurira ručno (`git pull && docker compose up -d --build` na serveru).

- `versionCode` je broj commit-a na `main`; `versionName` je `appVersion` u `gradle.properties` (menjaš ručno).
- Dok fale `API_BASE_URL` i `GOOGLE_WEB_CLIENT_ID`, workflow ništa ne gradi (žuto upozorenje). Dok fali Play ključ, napravi AAB ali ga ne šalje.

```bash
base64 -w0 upload-keystore.jks | gh secret set SIGNING_KEYSTORE_BASE64
grep storePassword keystore.properties | cut -d= -f2- | tr -d '\n' | gh secret set SIGNING_STORE_PASSWORD
grep keyPassword keystore.properties | cut -d= -f2- | tr -d '\n' | gh secret set SIGNING_KEY_PASSWORD
printf upload | gh secret set SIGNING_KEY_ALIAS
gh secret set API_BASE_URL           # isto kao api.baseUrl
gh secret set GOOGLE_WEB_CLIENT_ID   # isto kao google.webClientId
gh variable set PLAY_TRACK --body alpha
gh variable set PLAY_RELEASE_STATUS --body draft   # dok aplikacija ne prođe prvi pregled; posle: gh variable delete PLAY_RELEASE_STATUS
```

Play ključ: isti service account kao za ostale aplikacije (`github-play-upload@familytreeatlas-play.iam.gserviceaccount.com`):
1. Play Console → **Users and permissions** → service account → App permissions → **Add app** → TradeCortex → **Release apps to testing tracks** → Apply → Save changes.
2. `gh secret set PLAY_SERVICE_ACCOUNT_JSON < ~/Downloads/<kljuc>.json`
