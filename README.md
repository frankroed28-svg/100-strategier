# 100 strategier — papir-bot

Kun **papirpenge**. Botten sender ingen ordrer, har ingen børsnøgler og rører ingen wallet.
Den er til en dansk privatperson, der senere vil kunne handle **crypto-spot** på en almindelig børs eller DEX.
Der er ingen V3-strategi, ingen likvidationsjagt, intet boligmarked og ingen ignition-strategi.

## Aktive strategier

Hver strategi har sin egen papirkonto, sit eget stop og sit eget mål.
Målet er mindst dobbelt så langt fra indgangen som stoppet, og det ligger over de simulerede gebyrer (0,5 % pr. side).
Memecoin-puljer skal have mindst ca. **40.000 $** i likviditet. DEX-shorts er kun en simulering og mærkes **PAPIR-SHORT (simuleret)**.

| Strategi | Rolle | Start | Stop | Mål |
| --- | --- | --- | --- | --- |
| Mellem-pool-trend | Hovedstrategi, største konto. Op- og nedtrend i mellemstore puljer. | 2.000 $ | 8 % | 18 % |
| Dyk i optrend | Køber et kort dyk mens 1-times- og 24-timers-trenden stadig peger op. Kun lang. | 700 $ | 6 % | 14 % |
| Trend-følger | Følger en etableret trend på ældre mønter, begge veje. | 700 $ | 8 % | 18 % |

LIVE er en fjerde papirkonto på 1.000 $. Den handler ikke, før den strategi den følger, har bestået skygge-evalueringen (mindst 8 lukkede skyggehandler og profitfaktor mindst 1,3). Indtil da følger den Mellem-pool-trend på papiret, men åbner ikke.

## Polymarket

Modulet ligger i `krypto/polymarket.py`, men det er **deaktiveret indtil Frank beslutter**.
`polymarket_enabled` er `false`, og allokeringen er **0**. Vagten blokerer signalet, hvis det alligevel dukker op.
Der hentes ikke Polymarket-data, mens flaget er slukket.

## Agenter

Hvert tick kører i denne rækkefølge. Alle skriver til `data/events.jsonl` (tidspunkt, agent, mønt, handling, resultat, live eller skygge).

1. **Skaner** finder puljer og priser (DexScreener, GeckoTerminal).
2. **Signal** vurderer hver aktiv strategi for sig.
3. **Vagten** (`krypto/guard.py`, VAGTEN) ser på hvert signal og hver åben position, sammen med regime og læring. Den blokerer det, der ikke kan blive rigtige penge på spot:
   - noget der ikke kan handles som spot på en almindelig børs eller DEX
   - markeder uden for opgaven (bolig, V3, likvidationsjagt og strategier der ikke står på listen)
   - slukkede strategier (Polymarket mens den er fra)
   - puljer under ca. 40.000 $
   - en kant der ikke slår gebyr plus slippage
   Tre forskellige blokeringer af den slags på 24 timer (samme mønt og samme grund tæller kun én gang) sætter **vagt-stop** på strategien. Nye handler er så standset, indtil du kører `bot.py vagt-nulstil`. Tynde mønter blokeres, men standser ikke en strategi, der selv kræver gulvet. Markeringer skrives med `strategy`, `symbol`, `reason` og `action` (`flag`, `block` eller `halt`).
4. **Rugtjek** ser på holdere, insidere, dev, mint/freeze, låst LP og drænet likviditet. Mangler data, afvises handlen.
5. **Regime** scorer SOL, ETH og bredden i de sete mønter. LIVE skalerer størrelsen. Skyggerne handler stadig, så læringen får data.
6. **Læring** bruger Thompson-sampling til at vælge hvilken aktiv strategi LIVE følger. En gruppe blokeres først efter mindst 8 handler med klart negativt snit, og kun for LIVE.
7. **Størrelse** sætter beløbet ud fra risikoen ved stoppet, med loft på kontanter, åbne handler, puljens likviditet og slippage.
8. **Udførelse** simulerer fill med gebyr og slippage, delvis gevinst, breakeven, trailing og likviditetsvagt.
9. **Risikovagt** gælder alle konti: dagligt tab på 3 % af dagens start, og stop for nye handler ved 10 % fald fra toppen. Efter en handel gemmes højeste og laveste pris (MFE/MAE), og stop og mål vurderes.
10. **Oprydning** foreslår at parkere en strategi, en parameter eller en kodevej, der ikke tjener sig hjem. Før forslaget kan bekræftes, kører en **uafhængig retest** på de seneste handler, som beslutningen ikke har set. Bekræftes det ikke, bliver den stående, og grunden skrives i loggen. Agenten sletter aldrig filer. Rapporten er `data/cleanup_report.md`.
11. **Kapital** skriver egenkapitalen.

Skyggehandler er mærket `mode: shadow` og vises som **SKYGGE** i feedet.

## Opsætning

`run-loop.sh` kalder `.venv/bin/python`. Uden virtuel miljø fejler løkken. Opret det først:

```bash
chmod +x setup.sh run-loop.sh
./setup.sh
```

`setup.sh` laver `.venv` og installerer `requirements.txt`.

## Start

Én tør tick uden net, så du kan se at den starter:

```bash
.venv/bin/python bot.py tick --dry
```

Rigtige offentlige data, stadig kun papir, ét tick:

```bash
.venv/bin/python bot.py tick
```

Løkke hvert 60. sekund (den bliver ved, indtil du stopper den med Ctrl+C):

```bash
./run-loop.sh
```

Andre kommandoer:

```bash
.venv/bin/python bot.py status
.venv/bin/python bot.py feed 30
.venv/bin/python bot.py trades 20
.venv/bin/python bot.py stop          # lukker åbne papirpositioner og pauser nye køb
.venv/bin/python bot.py start         # nye køb igen. Vagt-stop røres ikke.
.venv/bin/python bot.py vagt-nulstil  # ophæver vagt-stop
.venv/bin/python bot.py check         # ping til de offentlige kilder
.venv/bin/python bot.py reset         # arkiverer data/ og starter forfra
.venv/bin/python bot.py cleanup
```

## GitHub Actions

Botten kører på GitHub Actions, uden en lokal maskine. `.github/workflows/bot.yml` starter hvert 5. minut og kan også startes med workflow_dispatch. Hvert job tager fire papir-ticks med 60 sekunder imellem og committer status til `main`, hvis noget er ændret.

Alle 49 strategier starter på samme TEST_START. Det tidspunkt sættes af det første Actions-tick og gemmes i `data/test_window.json`. Samtidig nulstilles alle papirkonti til deres startsaldo. Testen slutter TEST_END 2026-12-21 kl. 21:45 dansk tid. Derefter stopper jobbet uden at handle.

Stop den ved at slå workflowet fra: GitHub → Actions → papir-bot → Disable workflow.

Dashboardet læser `docs/snapshot.json`. GitHub Pages skal pege på branch `main` og mappen `/docs`.

## Dashboard

`docs/index.html` er et roligt overblik på dansk: nøgletal, søjler pr. strategi og familietabeller. Siden læser `snapshot.json`. Uden den fil vises eksempeldata, mærket Eksempeldata. Skyggehandler er mærket SKYGGE.

Når botten kører, skriver den `data/snapshot.json` (og `docs/snapshot.json`, hvis data-mappen er den almindelige). Åbn siden via en lokal server, så feedet kan hente snapshot:

```bash
.venv/bin/python -m http.server 8765 --directory docs
```

Filen `docs/eksempel-snapshot.js` er en gemt tørkørsel, så siden ikke er tom, hvis du åbner den som fil.

## Test

```bash
.venv/bin/python -m pytest
```

Testene dækker risikovagten, størrelsen, oprydningens retest-port, feedet og vagten (blokering, log og vagt-stop).

## Datakilder

Kun gratis kald uden nøgle, og kun læsning: DexScreener, GeckoTerminal, RugCheck.xyz, GoPlus og CoinGecko.
Polymarket's offentlige API bruges ikke, mens modulet er slukket.

## Tilpasning

Globale tal kan lægges i `data/config.json`. Strategital i `data/arms.json`, for eksempel `{"dyk": {"risk_pct": 1.5}}`.
Et mål under 2× stoppet, eller under gebyret, afvises ved opstart.

## Begrænsninger

Papirfills er en model, ikke en orderbog. Et short på en DEX findes ikke som rigtig short her; det er et simuleret modsat papirafkast og er mærket som sådan. Oprydning skriver kun forslag. Vagt-stop standser nye handler, indtil det nulstilles. Ingenting her flytter rigtige penge.
