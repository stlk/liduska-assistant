# Liduščin displej — stav prací

Poslední aktualizace: **26. 12. 2026**

Záznam toho, co se na displeji a kolem něj dělalo, včetně měření a slepých uliček.

---

## Co je hotové a běží

| Věc | Stav | Kde to je |
|---|---|---|
| Ekvalizér reagující na zvuk | běží, 29,5 fps | `liduska-assistant\ekvalizer\eq.py` |
| Automatické spouštění po přihlášení | úloha Plánovače `Liduska ekvalizer` | odklad 30 s, skrytě, restart až 5× |
| Firmware s `power_save_mode: none` | nahraný v displeji | commit `e93f301` |
| Status line s limity Claude Code | zapojená | `~/.claude/liduska-statusline` |
| `uv` 0.14.0 | nainstalováno (winget) | potřebné pro obrázky na displeji |

Displej: ESP32-C3, OLED 128×64, `192.168.111.59` / `liduska-assistant.local`.

---

## 1. Srdíčko na displeji

První úkol. Obrázky vyžadují `uv`, který chyběl → `winget install astral-sh.uv`.
Pak `liduska image examples/heart.gif --seconds 0` (12 snímků, 12 fps, ve smyčce).

## 2. Limity Claude Code na displeji

`liduska usage` vracelo `?`, protože čísla o limitech existují jen ve status line
a plugin se na ni nenapojil — vlastní status line (`statusline.sh`) už existovala.

Řešení: vytvořen launcher `~/.claude/liduska-statusline` (stejný obsah, jaký si
plugin píše sám při startu session, aby ho nepřepisoval) a v `settings.json`
přepojen `statusLine.command` tak, že původní skript dostává jako argument:

```json
"command": "bash ~/.claude/liduska-statusline 'bash \"C:/Users/lidmi/.claude/statusline.sh\"'"
```

Záloha původního nastavení: `~/.claude/settings.json.bak-20261225-145821`.
Projevilo se to hned, bez restartu session.

## 3. Ekvalizér

Zadání: poskakující sloupce do rytmu hudby ze Spotify.

**Jak to funguje.** Odposlech toho, co jde do reproduktorů (WASAPI loopback,
knihovna `soundcard`) → FFT → 16 pásem logaritmicky od 45 Hz do 16 kHz →
sloupce 7 px s plovoucími čepičkami → `POST /liduska/image` jako 1bitový
snímek 128×64. Rychlý náběh, pomalý pád a automatická citlivost (AGC).

**Vývoj rychlosti:**

| Verze | fps | Co se změnilo |
|---|---|---|
| `eq.py.v1` | ~6 | nové TCP spojení pro každý snímek |
| `eq.py.v2` | 10,7 | jedno držené spojení, čtení zvuku po 512 vzorcích |
| `eq.py.v3` | 29,6 | **3 souběžná spojení** |
| `eq.py` | 29,5 | odolnost vůči výpadkům + log + autostart |

**Chování:** ticho přes 30 s → displej se uvolní a vrátí obličej; hudba →
sloupce zase naskočí. Při přepnutí na sluchátka se zvukovka otevře znovu,
při výpadku displeje se zkouší dál, jen pomaleji.

**Ovládání:** `spustit.cmd`, `zastavit.cmd`, log v `eq.log` (rotace při 2 MB).
Od 25. 12. žije skript v repu ve složce `ekvalizer/`, viz kapitola 5.
Zrušení autostartu: `Unregister-ScheduledTask -TaskName "Liduska ekvalizer" -Confirm:$false`

## 4. Firmware — co se opravdu ukázalo

Hypotéza byla, že snímkování brzdí úsporný režim wifi. **Byla jen zčásti správná**
a stojí za to si to pamatovat:

| | před | po `power_save_mode: none` |
|---|---|---|
| ping | 60 ms (23–104) | **5 ms** (2–17) ✅ |
| HTTP požadavek | 67 ms | 63–76 ms ❌ beze změny |

Úsporný režim zdržoval **každý povel** o ~60 ms (čip spal mezi majáky routeru) —
to je pryč a displej reaguje okamžitě. **Ale strop snímkování to nebyl.**
Jeden požadavek drží obsluhu ~67 ms, ať nese 6 bajtů nebo celý snímek (změřeno:
GET `/liduska/info` stojí stejně jako POST 1 KiB). Požadavky se ale odbavují
souběžně a škálují skoro lineárně:

| spojení | 1 | 2 | 3 | 4 |
|---|---|---|---|---|
| snímků/s | 13,6 | 26,5 | 38,4 | 44,9 |

Tři spojení stačí na strop samotného panelu: I2C 800 kHz kreslí snímek ~12 ms
a `update_interval: 33ms` = 30 fps.

**Commity v `stlk/liduska-assistant` (main):**

- `e93f301` — přidán `power_save_mode: none`. Popis ale tvrdil, že úsporný režim
  je příčinou stropu ~11 fps. **To bylo chybné**, zjištěno až měřením po nahrání.
- `e613d32` — oprava: komentář ve firmwaru uveden na pravou míru a do README
  doplněno, jak se dostat na vyšší snímkování (souběžná spojení).

Historie se nepřepisovala, aby zůstal dohledatelný omyl i jeho oprava.

---

## 5. Přesun do repa

Ekvalizér se přestěhoval z `C:\Users\lidmi\liduska-ekvalizer` do repa jako
složka `ekvalizer/` (commit `9191992`), aby byla historie verzí v gitu a ne ve
zkopírovaných souborech `eq.py.v1`–`v3`.

- Úloha Plánovače přepojena na `C:\Users\lidmi\liduska-assistant\ekvalizer\`,
  ověřeno spuštěním (29,6 fps).
- Do `.gitattributes` přidáno `*.cmd text eol=crlf` — repo má globálně LF, což
  `.cmd` souborům rozbíjí parsování (padlo na tom už při jejich prvním psaní).
- `eq.log`, `eq.stop` a dřív i tenhle soubor jsou v `ekvalizer/.gitignore`.
- Stará složka `liduska-ekvalizer` zůstala na disku nepoužívaná (staré verze,
  log, `__pycache__`) — je k smazání.

---

## 6. Texty písní (lyrics)

Na displeji běží text právě hrající skladby, synchronizovaný s hudbou; sloupce
se při tom zmenší na spodních 18 px.

- **Co hraje** se čte z Windows SMTC přes `winsdk` — bez API klíčů a přihlášení,
  včetně pozice ve skladbě. Spotify je vidět jako `Spotify.exe`.
- **Text** z [LRCLIB](https://lrclib.net) podle interpreta/názvu/alba/délky,
  s fulltextem jako zálohou. Ověřeno: P!nk — The Truth About Love i
  Lily Allen — Dallas Major (34 řádků).
- **Písmo**: porovnány Tahoma / Verdana / Segoe UI / Consolas / Arial v náhledu;
  Tahoma 11 bez vyhlazování je nejčitelnější a diakritika sedí.
- Na LRCLIB odchází název skladby a interpret; vypíná `--no-lyrics`.

**Zpožděný text (opraveno).** První verze se ptala na pozici jednou za vteřinu a
brala odpověď jako aktuální. Měření ukázalo, že přehrávač pozici hlásí zřídka a
skokem: za 6 s se změnila dvakrát a poskočila o 4,51 s, zatímco hodiny šly 2,39 s
— údaj tedy bývá i několik vteřin starý. Teď se čte 10x za vteřinu a hodiny se
ukotví v okamžiku změny; zbytková chyba (`drift`) je ±0,03 s. Na zbytek, kdyby
vadil (vyrovnávací paměť zvuku), je `--lyrics-offset`.

**Zádrhel s Pythonem.** `winsdk` nemá balíček pro 3.14, takže skript potřebuje
3.10–3.12. Při přechodu na 3.12 se ukázalo, že **Windows Application Control
blokuje kopie `python.exe`**, které si `uv` dělá pro virtuální prostředí
(`os error 4551`) — a to i ve vlastním `.venv`. Původní podepsaná binárka
se spustit dá, takže knihovny jsou nainstalované v `libs/` (101 MB, mimo git)
a skript si tu složku přidává do `sys.path` sám. Úloha Plánovače teď spouští
`pythonw.exe` z `%APPDATA%\uv\python\cpython-3.12-windows-x86_64-none\`,
ne `uvw.exe`.

---

## 7. Tiché zaseknutí po přepnutí výstupu

**Příznak (26. 12.):** spuštěný Spotify, ale na displeji zůstal obličej. Úloha
Plánovače přitom běžela a proces žil — do logu jen od 25. 12. 23:12 nic nepřišel
a poslední zpráva byla „ticho, displej uvolněn; čekám na hudbu".

**Příčina.** `Capture` hlídalo jen výjimku ze zvukovky (`cap.error`). Jenže když
se přepne výchozí výstup (monitor ↔ sluchátka) nebo se zvukovka uspí, WASAPI
loopback **žádnou výjimku nevyhodí** — `record()` dál vrací samé nuly. Pro
ekvalizér to vypadá jako ticho, takže po 30 s uvolní displej a čeká navěky na
hudbu, která do něj už nikdy nedoteče. V logu to bylo vidět jen jako mlčení
(ve stavu ticha se stavová řádka nepíše) a opakované `data discontinuity in
recording`.

**Oprava — hlídač zvukovky v hlavní smyčce.** Zvukovka se otevře znovu, když:

| spouštěč | jak se pozná |
|---|---|
| výjimka ze zvukovky | `cap.error` (původní chování) |
| zaseknutý proud | `cap.blocks` se 4 s nehnulo |
| přepnutý výstup | `default_speaker_name()` ≠ `cap.device` (kontrola po 2 s) |
| hraje do ticha | SMTC hlásí přehrávání, ale 12 s je `loud < SILENCE_LEVEL` |

Poslední řádek je pojistka pro případ, kdy se jméno výstupu nezmění, a opírá se
o to, že `NowPlaying` stejně už víme, jestli přehrávač hraje. Staré vlákno
dostane `quit = True` a ukončí se, jakmile mu `record()` vrátí řízení (zaseknuté
`record()` nejde přerušit, proto se mezitím otevře nové).

Ověřeno: `Capture` plní `device`, `blocks` rostou, `quit` vlákno ukončí; po
nasazení běží 29,5 fps a hlídač nehlásí plané poplachy.

---

## Co zůstává otevřené

- **Probuzení po dlouhé pauze.** Když displej po 30 minutách ticha úplně usne,
  měl by ho první poslaný snímek probudit. Neověřeno v praxi — kdyby zůstal
  tmavý, je to místo k prozkoumání.
- **Autostart po restartu počítače.** Úloha je nastavená na přihlášení, ale
  skutečným restartem zatím neprošla.
- **Zpoždění textu** proti hudbě zatím nebylo potřeba ladit; kdyby text
  předbíhal nebo se opožďoval, je na to `--lyrics-offset`.
- **Ticho se v logu nepozná od poruchy.** Ve stavu ticha se stavová řádka
  nepíše, takže zaseknutý ekvalizér vypadá v logu stejně jako vypnutá hudba.
  Hlídač to teď spraví sám, ale heartbeat jednou za pár minut by příští
  diagnózu zkrátil.
- **Nápady do zásoby:** jiné styly obrazu (vlnovka, kruhový ekvalizér, VU metr);
  zobrazit i název skladby při jejím začátku.

## Poznámky k prostředí

- `uv` není ve staré session v `PATH`; cesta je
  `C:\Users\lidmi\AppData\Local\Microsoft\WinGet\Packages\astral-sh.uv_Microsoft.Winget.Source_8wekyb3d8bbwe\`
  (`uvw.exe` = běh bez konzolového okna, používá ho Plánovač).
- Klon repa: `C:\Users\lidmi\liduska-assistant`, ekvalizér v `ekvalizer/`.
- Repo nemá žádná GitHub Actions workflow, takže push nic nespouští.
