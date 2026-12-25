# Ekvalizér

Sloupce poskakující do rytmu toho, co zrovna hraje v počítači — Spotify, YouTube, cokoli.

Skript odposlechne zvuk mířící do reproduktorů (WASAPI loopback na Windows),
spočítá spektrum a posílá na displej 128×64 jednobitové snímky. Běží na **30 fps**,
tedy na stropu panelu.

Umí k tomu zobrazovat **text právě hrající písně**, synchronizovaný s hudbou:
nahoře běží řádka, která zrovna zní, dole se krčí sloupce.

## Spuštění

```bash
uv run eq.py
```

Potřebuje jen [`uv`](https://docs.astral.sh/uv/); závislosti (`soundcard`, `numpy`)
si stáhne samo podle hlavičky ve skriptu. Displej si najde přes
`liduska-assistant.local`, jinak podle `LIDUSKA_HOST`.

Zastavení: `Ctrl+C`, nebo vytvoř vedle skriptu soubor `eq.stop`.

## Volby

| | |
|---|---|
| `--bars 24` | počet sloupců (výchozí 16) |
| `--conns 3` | kolik spojení posílá souběžně (výchozí 3) |
| `--fps 30` | strop snímkování |
| `--gain 1.5` | citlivost, když sloupce skáčou málo |
| `--demo` | umělé vlny, na zkoušku bez hudby |
| `--log eq.log` | psát hlášky do souboru (pro běh bez konzole) |
| `--no-lyrics` | nezobrazovat text písně |
| `--lyrics-offset 0.3` | posun textu ve vteřinách, když nesedí na hudbu |

## Jak je udělaný

- **Zvuk**: vlastní vlákno čte po 512 vzorcích a drží posledních 2048; starší se
  zahazují, aby obraz nezaostával za hudbou.
- **Spektrum**: FFT → 16 pásem logaritmicky od 45 Hz do 16 kHz, takže basy mají
  vlastní sloupce vlevo. Komprese dynamiky a automatická citlivost (AGC), aby to
  hezky skákalo i u tišších skladeb. Rychlý náběh, pomalý pád, plovoucí čepičky.
- **Odesílání**: jeden požadavek drží obsluhu displeje ~67 ms bez ohledu na
  velikost, takže jedním spojením projde jen ~13 snímků za sekundu. Požadavky se
  ale odbavují souběžně — tři spojení dají ~38 fps a strop pak přebírá panel
  (`update_interval: 33ms`). Vlákna vždy berou nejčerstvější snímek.
- **Ticho**: po 30 s bez zvuku se displej uvolní a vrátí se obličej (OLED se
  vypaluje); při první notě ekvalizér zase naskočí.
- **Odolnost**: přepnutí na sluchátka otevře zvukovku znovu, výpadek displeje
  jen zpomalí pokusy, neukončí běh.

## Text písně

Co hraje, se čte z Windows (System Media Transport Controls), takže to funguje pro
Spotify i cokoli jiného a **nepotřebuje žádné API klíče ani přihlášení**. Kromě
názvu a interpreta to dá i pozici ve skladbě, podle které se text synchronizuje.

Pozor na jednu věc: přehrávač pozici hlásí zřídka a skokem — naměřeno dvakrát za
šest vteřin, přičemž hodnota pak poskočí o 4,5 s. Kdo se ptá jednou za vteřinu a
odpověď bere jako aktuální, míjí se o vteřiny. Proto se tu pozice čte desetkrát
za vteřinu a hodiny se ukotví přesně v okamžiku, kdy se ohlášená hodnota změní;
mezi změnami se dopočítává z hodin. Zbytková chyba je pak **±0,03 s**.

Text se stahuje z [LRCLIB](https://lrclib.net), veřejné databáze synchronizovaných
textů, podle interpreta, názvu, alba a délky; když přesná shoda selže, zkusí se
fulltext. Výsledek se drží v paměti, takže se jedna skladba nehledá opakovaně.
Když se text nenajde, zůstanou jen sloupce přes celý displej.

> Na LRCLIB odchází název skladby a interpret, tedy informace o tom, co se zrovna
> poslouchá. Vypne se to přepínačem `--no-lyrics`.

Řádka zmizí, když ji další nevystřídá do 8 vteřin — kvůli pauzám mezi slokami
i kvůli vypalování OLEDu. Když text proti hudbě předbíhá nebo se opožďuje, srovná
to `--lyrics-offset`.

Písmo je Tahoma 11 bez vyhlazování (na jednobitovém panelu je čitelnější než
Segoe UI nebo Arial), text se zalamuje na nejvýš tři řádky a vystředí.
Diakritika funguje.

## Automatické spouštění (Windows)

`spustit.cmd` a `zastavit.cmd` ovládají úlohu Plánovače, která ekvalizér pouští
30 s po přihlášení, skrytě a s restartem při pádu. Založí se takto:

```powershell
$uvw = "$env:LOCALAPPDATA\Microsoft\WinGet\Packages\astral-sh.uv_Microsoft.Winget.Source_8wekyb3d8bbwe\uvw.exe"
$dir = "<cesta k této složce>"
$action = New-ScheduledTaskAction -Execute $uvw -Argument "run --quiet `"$dir\eq.py`" --log `"$dir\eq.log`"" -WorkingDirectory $dir
$trigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$trigger.Delay = "PT30S"
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
    -RestartCount 5 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit (New-TimeSpan -Seconds 0) -Hidden
Register-ScheduledTask -TaskName "Liduska ekvalizer" -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force
```

`uvw.exe` je `uv` bez konzolového okna. Zrušení:

```powershell
Unregister-ScheduledTask -TaskName "Liduska ekvalizer" -Confirm:$false
```

Loopback funguje na Windows; na macOS a Linuxu by `soundcard` potřeboval jiný
zdroj zvuku (BlackHole, PulseAudio monitor), zbytek skriptu je nezávislý.

## Když Application Control blokuje python.exe

Kvůli `winsdk` (čtení toho, co hraje) potřebuje skript Python **3.10–3.12**.
Na některých Windows navíc zásada Application Control zakáže spustit *kopii*
`python.exe`, kterou si `uv` vyrábí pro každé virtuální prostředí — `uv run eq.py`
pak skončí chybou `os error 4551`, i když se původní interpret spustit dá.

Obejde se to tím, že se knihovny nainstalují stranou a skript se pustí původní,
podepsanou binárkou:

```powershell
$py = "$env:APPDATA\uv\python\cpython-3.12-windows-x86_64-none\python.exe"
uv pip install --python $py --target libs soundcard numpy pillow winsdk
& $py eq.py
```

Složky `libs/` si skript všimne sám a přidá si ji do `sys.path`. V úloze Plánovače
pak jako program figuruje `pythonw.exe` ze stejné složky (běh bez okna).
