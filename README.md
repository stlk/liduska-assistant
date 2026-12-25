# Liduščina asistentka pro Claude Code

Malý displej s očima, který ukazuje, co zrovna dělá Claude Code: přemýšlí, má hotovo, něco se nepovedlo, nebo potřebuje odpověď. Umí také krátké zprávy, ukazatel průběhu a vlastní obrázky a animace.

📄 **[Uvítací dopis a návod (PDF)](docs/navod.pdf)**

<p align="center"><img src="docs/faces.png" alt="Nálady asistentky" width="640"></p>

## Hardware

- ESP32-C3 (`esp32-c3-devkitm-1`), napájení přes USB-C
- OLED SSD1306 128×64, I²C na adrese `0x3C`: SDA = GPIO3, SCL = GPIO4

## Instalace (Windows, WSL, macOS, Linux)

Je to plugin pro Claude Code. V Claude Code napiš:

```
/plugin marketplace add stlk/liduska-assistant
/plugin install liduska-assistant@liduska-assistant
```

Z terminálu jde totéž přes `claude plugin marketplace add stlk/liduska-assistant` a `claude plugin install liduska-assistant@liduska-assistant`.

- **Windows:** potřebuje Git for Windows (Claude Code ho stejně doporučuje); skripty běží v Git Bash.
- **WSL:** Claude Code ve WSL má vlastní nastavení, plugin se instaluje uvnitř WSL. Adresu displeje (`.local`, kterou WSL sama nenajde) si zjistí přes Windows a uloží do `~/.cache/liduska-host`.
- **Soukromý repozitář:** Claude Code použije tvoje přihlášení ke gitu. Nejjednodušší je `gh auth login` a `gh auth setup-git`; bez SSH klíče ještě nastav `CLAUDE_CODE_PLUGIN_PREFER_HTTPS=1`.
- **Obrázky a animace** potřebují [uv](https://docs.astral.sh/uv/): `winget install astral-sh.uv` na Windows, `curl -LsSf https://astral.sh/uv/install.sh | sh` jinde.
- **Aktualizace:** `/plugin marketplace update liduska-assistant`, nebo v `/plugin` → Marketplaces zapni automatické aktualizace.

Plugin přidá skill, příkaz `liduska` (do PATH Claudova Bash nástroje) a hooky, díky kterým displej sleduje Claude Code sám:

| Událost | Displej |
|---|---|
| začátek session | klidná |
| odeslaný prompt | přemýšlí, místo pusy běží čas a nástroj, který Claude zrovna používá („Bash · 2:14“) |
| Claude čeká na povolení | překvapená + „Můžu použít Bash?“ s názvem projektu v titulku, po odpovědi zpět |
| Claude skončil | po delší práci (od 30 s, `LIDUSKA_HAPPY_AFTER`) šťastná a po minutě klidná, po rychlé odpovědi rovnou klidná |
| chyba (StopFailure) | smutná + zpráva |
| konec session | ospalá |

Když běží víc session najednou, displej ukazuje tu nejnaléhavější: čekání na odpověď, pak přemýšlení, chybu, hotovo a klid; ospalá je, až když neběží žádná. Dvě a víc pracujících session ukazují tečky v levém horním rohu.

### Limity

`liduska usage` ukáže, kolik zbývá z pětihodinového a týdenního limitu a kdy se obnoví. Displej je sám na pár vteřin ukáže, když některý limit překročí 75, 90 nebo 100 %; nad 90 % se asistentka potí a na 100 % napíše, kdy bude Claude zase k dispozici. S `LIDUSKA_USAGE_ON_DONE=1` je ukáže i po každé delší práci.

Čísla zná jen stavový řádek Claude Code a ten plugin nastavit neumí. Přidej proto do `~/.claude/settings.json`:

```json
"statusLine": { "type": "command", "command": "bash ~/.claude/liduska-statusline" }
```

Máš-li už vlastní stavový řádek, předej jeho příkaz jako argument: `"bash ~/.claude/liduska-statusline 'původní příkaz'"`. Soubor `~/.claude/liduska-statusline` vytvoří plugin při startu session. Limity mají jen předplatitelské účty a objeví se až po první Claudově odpovědi.

Hooky běží asynchronně, Claude nikdy nezdrží a bez displeje nic nedělají. Ztlumit je jde proměnnou `LIDUSKA_HOOKS=0`, vypnout nebo odebrat celý plugin v `/plugin`.

## Příkazy

Claude je má k dispozici sám. Ve vlastním terminálu je spustíš přes `bash skills/liduska-assistant/scripts/liduska …` z tohoto repozitáře.

```bash
liduska mood happy                         # neutral, happy, sad, angry, surprised, sleepy, thinking
liduska say -t "Testy" "142 prošlo, 3 selhaly"
liduska progress 60                        # off = schovat
liduska talk on
liduska image examples/heart.gif --seconds 10
liduska usage                              # limity Claude
liduska clear
liduska info                               # kolik snímků se teď vejde do RAM
liduska look                               # fotka displeje z kamery (LIDUSKA_CAM, LIDUSKA_CAM_ROTATE)
```

Adresa zařízení je `liduska-assistant.local`; jinou nastavíš proměnnou `LIDUSKA_HOST`.

## HTTP API

Webové rozhraní a REST API ESPHome (`web_server` v3) na portu 80, bez Home Assistanta:

| Požadavek | Co dělá |
|---|---|
| `POST /select/Mood/set?option=happy` | nálada |
| `POST /text/Title/set?value=…`, `POST /text/Message/set?value=…` | zpráva (max. 64 / 255 znaků) |
| `POST /number/Message%20Seconds/set?value=15` | jak dlouho zpráva zůstane (0 = co nejdéle, tedy 10 minut) |
| `POST /number/Progress/set?value=60` | průběh, −1 schová |
| `POST /switch/Talking/turn_on` | mluvení |
| `POST /button/Clear/press` | zpět na obličej |
| `POST /liduska/image?fps=8&seconds=0&loop=1` | obrázek / animace, tělo `application/octet-stream` |
| `GET /liduska/info` | rozměry, paměť, `allowed_frames` |
| `POST /liduska/clear` | smaže obrázek |
| `POST /liduska/usage?h5=62&h5s=5400&h5r=14:30&w=18&ws=300000&wr=po 9:00&show=10` | limity: procenta, vteřiny do obnovení a čas obnovení jako text; `show` = na kolik vteřin je ukázat |
| `POST /text/Caption/set?value=Bash`, `POST /number/Sessions/set?value=2` | popisek pod přemýšlejícím obličejem, počet pracujících session |

Snímek má 128×64 px, 1 bit na pixel, řádek po řádku, nejvyšší bit = pixel vlevo, tj. 1024 B. Animace se drží jen v RAM: nejvýš 48 snímků a firmware odmítne nahrání, po kterém by zbylo méně než 40 kB haldy. `liduska image` si limit zjistí a delší animaci rovnoměrně prořeďí.

Živý obraz, snímek po snímku: jeden požadavek drží obsluhu asi 67 ms, ať nese 6 bajtů nebo celý snímek, takže přes jedno spojení projde kolem 13 snímků za sekundu. Požadavky se ale odbavují souběžně – třemi spojeními naráz se dostanete na ~38 snímků za sekundu a strop pak přebírá samotný panel: `update_interval: 33ms`, tedy 30 fps. Hotový příklad je v [`ekvalizer/`](ekvalizer/): sloupce poskakující do rytmu hudby z počítače, na 30 fps.

OLED se vypaluje, proto se obličej pořád trochu hýbe a pomalu putuje po displeji. Cokoli, co stojí (zpráva, nehybný obrázek, poslední snímek animace s `--once`), se nejpozději po 10 minutách vrátí na obličej; mění se to v `static_seconds` ve firmwaru. Animací ve smyčce se limit netýká.

Po 30 minutách bez jakéhokoli příkazu se displej úplně vypne (`away_minutes` ve firmwaru, stav je v `GET /binary_sensor/Away`) a první další příkaz ho zase probudí. Dokud asistentka přemýšlí, zůstává zapnutý.

## Firmware

```bash
cp secrets.example.yaml secrets.yaml      # Wi-Fi; bez ní se po minutě objeví síť „Liduska Setup“
esphome run liduska-assistant.yaml        # poprvé přes USB, pak přes Wi-Fi
```

- `liduska-assistant.yaml`: konfigurace ESPHome, obličej se kreslí v lambdě displeje
- `components/liduska_image/`: vlastní komponenta pro nahrávání obrázků a animací
- `.claude-plugin/`, `hooks/`, `bin/`: plugin pro Claude Code
- `skills/liduska-assistant/`: skill, CLI `liduska`, hook, stavový řádek a převod obrázků
- `docs/`: dopis (`navod.src.html` → `tools/build_letter.py` → `navod.html`, `navod.pdf`)
- `examples/`: ukázkové animace (`tools/make_examples.py`)

Dopis se přegeneruje takto:

```bash
uv run --with pillow python tools/build_letter.py . .esphome/font   # fonty stáhne první build firmwaru
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new --no-pdf-header-footer \
  --print-to-pdf=docs/navod.pdf "file://$PWD/docs/navod.html"
```
