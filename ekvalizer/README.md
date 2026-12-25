# Ekvalizér

Sloupce poskakující do rytmu toho, co zrovna hraje v počítači — Spotify, YouTube, cokoli.

Skript odposlechne zvuk mířící do reproduktorů (WASAPI loopback na Windows),
spočítá spektrum a posílá na displej 128×64 jednobitové snímky. Běží na **30 fps**,
tedy na stropu panelu.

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
