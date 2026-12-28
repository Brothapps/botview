<p align="center"><img src="assets/icon.png" width="160" alt="Botview"></p>
<h1 align="center">Botview</h1>
<p align="center">Mira què fan ara mateix els teus agents de programació<br>i salta al que t'espera.</p>
<p align="center"><a href="README.md">English</a></p>

<p align="center"><a href="https://buy.stripe.com/eVq28qdPi7Mh9o56DX24000"><img src="assets/coffee.ca.svg" width="278" alt="Convida'ns a un cafè"></a></p>

<p align="center"><img src="assets/ca/map.png" width="900" alt="Mapa de projectes, agents, passos, builds i telèfons de prova"></p>

App nativa per a Mac, amb finestra i icona a la barra de menús. Segueix l'idioma del Mac: català, castellà, anglès, francès, alemany o japonès, i anglès per a la resta. Al menú Idioma de l'app en pots triar un altre. Les imatges són amb dades inventades.

## Què fa

- **Un mapa en viu.** De cada projecte surten els seus agents, què fa cadascun, i les builds, OTA i enviaments a les botigues que en surten. Cada projecte porta la seva icona, que Botview troba als seus fitxers.
- **Clica per entrar-hi.** Obre un agent per veure'n l'historial, cada pas d'una tasca, les ordres en marxa i la cua.
- **T'espera o ha acabat.** En groc només hi surt qui necessita alguna cosa teva: una pregunta o un permís. Qui simplement ha acabat surt com a «Acabat» i no compta a la barra de menús.
- **Salta al terminal.** Clica un agent que t'espera, al mapa o a la barra de menús, i la seva pestanya passa al davant.
- **Un comptador a la barra de menús** amb quants agents t'esperen.

<p align="center"><img src="assets/ca/agent.png" width="900" alt="Un agent obert: historial, passos de la tasca actual, què corre en paral·lel i peticions a la cua"></p>

## Quins agents llegeix

| Eina | Què es veu |
|---|---|
| Claude Code | Tot, inclosa la cua |
| Codex, Gemini, opencode | Tasques, passos, historial i publicacions |
| Cursor, Copilot, Aider, Amp, Droid, Goose, Qwen, Kimi | Només si són oberts |

Gemini i opencode només s'han provat amb fitxers d'exemple.

## Quins terminals coneix

| Terminal | Què passa quan cliques |
|---|---|
| Terminal | Va a la pestanya exacta |
| iTerm2 | Va a la pestanya exacta (encara sense provar) |
| Altres | Porta l'app al davant, sense triar la pestanya |

El primer cop, macOS et demanarà si Botview pot controlar el terminal. Només ho fa servir per canviar de pestanya.

## Privacitat

No surt res teu del Mac. L'única connexió: un cop al dia pregunta a GitHub si hi ha una versió nova, sense enviar res sobre tu, i ho pots desactivar al menú de l'app. Llegeix els historials que les eines ja desen al disc i la llista de processos, i no atura mai res.

Les contrasenyes i claus que reconeix es tapen, però el mapa mostra text de les teves converses. Vigila amb les captures.

Desa la llista de publicacions i un registre curt d'errors a `~/Library/Application Support/Botview`.

## Instal·lar

**[Descarrega Botview](https://github.com/Brothapps/botview/releases/latest/download/Botview.dmg)**, obre el fitxer i arrossega Botview a Aplicacions. Cal un Mac amb Apple Silicon i macOS 15 o posterior. Està signada i revisada per Apple.

### Compila-la tu

Es fa amb una sola ordre. Cal un Mac amb Apple Silicon i macOS 15 o posterior, les eines de Swift (`xcode-select --install`) i Python 3. El primer cop també cal internet, per a PyInstaller i la lletra Outfit.

```bash
git clone https://github.com/Brothapps/botview.git
cd botview
./build.sh          # crea dist/Botview.app
```

Després, arrossega `dist/Botview.app` a Aplicacions.

L'app se signa al teu Mac, i per això macOS pot tornar a demanar el permís del terminal després de cada compilació.

## Telèfons i simuladors de prova (opcional)

<p align="center"><img src="assets/ca/phone.png" width="800" alt="Torn, cua i gràfics de rendiment d'un telèfon de prova compartit"></p>

Si uns quants agents comparteixen telèfons de debò, Botview pot mostrar qui té cadascun, la cua, la temperatura, els FPS, la CPU i la RAM. Els simuladors d'iPhone i els emuladors d'Android compartits surten al costat, amb el torn i la cua. Ho llegeix de `~/apps/.device-broker/state.json`, que escriu un servei a part, encara no publicat. Sense aquest fitxer no es mostra res.

## Torns per compilar

Si uns quants agents compilen alhora, el Mac s'ofega. `turns.py` els fa fer cua: una compilació sempre tira endavant, i una segona s'hi afegeix només si el Mac té marge. Les OTA i les publicacions a GitHub (`gh release create` o `upload`) tenen cadascuna una cua a part, amb la mateixa regla, i així no s'esperen mai darrere d'una compilació llarga. Una ordre que també compila s'espera amb les compilacions. Botview mostra qui compila, qui s'espera i per a quina plataforma, amb una barra de progrés. Arrossega les que s'esperen per canviar-ne l'ordre. Clica'n una per aturar-la, tant si s'espera com si està en marxa, amb tot el que hagi obert. Amb els processos oberts es fa igual. El progrés és aproximat: surt del que van trigar les compilacions d'abans.

- A mà: `python3 turns.py run -- ./gradlew assembleRelease`. El torn s'acaba sol, encara que la compilació peti.
- Tot sol: activa **Compila per torns** a la icona de la barra de menús, o fes `python3 turns.py on`. Afegeix un hook a Claude Code, Codex, Gemini, Copilot i opencode, els que tinguis, i `off` el treu. A Codex l'acceptes un cop amb `/hooks`. Cursor, Aider i la resta necessiten l'ordre de dalt.
- Per deixar-ne fer més alhora: `BOTVIEW_BUILDS=3`.

## Límits

- Els projectes es reconeixen a `~/apps/<nom>`. Fora d'aquí, fa servir el nom de la carpeta de la sessió.
- Que una sessió de Codex, Gemini o opencode sigui activa es dedueix del procés obert i l'activitat recent.
- «Sense confirmar» vol dir que l'ordre ha acabat sense dir clarament si ha anat bé.

## Desenvolupament

```bash
python3 Tests/test_collector.py && python3 Tests/test_agents.py
python3 collector.py --serve      # el mapa al navegador, a http://127.0.0.1:4777
```

- `collector.py`: llegeix els agents i escriu JSON. Només amb la biblioteca estàndard.
- `index.html`: tot el mapa, en un sol fitxer.
- `Sources/main.swift`: finestra, barra de menús i canvi de pestanya.
- `python3 tools/strings.py`: comprova que cada text és en els sis idiomes.

## Altres apps de la família

- [Panorama](https://github.com/Brothapps/panorama): el teu disc com un món que pots sobrevolar
- [Cosmorama](https://github.com/Brothapps/cosmorama): allibera el que deixen les eines de desenvolupament
- [Diorama](https://github.com/Brothapps/diorama): l'Escriptori net amb un clic
- [Sonorama](https://github.com/Brothapps/sonorama): el volum de cada app per separat

## Col·laborar

S'accepten incidències i pull requests.

## Llicència

[MIT](LICENSE)
