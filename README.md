# Hasse Porting

Brings the 3D models of the games **you have installed** to your 3D scene, as files with textures (`.glb`, or `.uemodel` for characters with bones).
Use it in its own window, from the command line, or from any program that speaks [MCP](https://modelcontextprotocol.io) (Hasse Studio, Claude, Cursor…).

[Português](#português)

- **No game files here.** This repository and its downloads contain no model, texture or key from any game. Everything is read from the copy on your computer and stays on it.
- **Valorant and Fortnite are locked by their owners.** To open them, the program asks [UEDB](https://uedb.dev), a public service of the modding community, for the data of the current version. It is used in memory and never saved. Riot and Epic do not authorize third-party programs on their files: **using it may put your account at risk**, and that decision is yours.
- **It only reads.** The game's files are never changed, and nothing touches the running game.
- **Free and open** (MIT). No account, no telemetry.

## Games

| Game | How |
| --- | --- |
| Counter-Strike 2, Dota 2, Deadlock, Half-Life: Alyx | Directly from the copy installed by Steam |
| Valorant (Windows) | Directly from the installed copy: agents with their movements and entrance, weapon skins with every variant grouped in one item, knives, charms, totems |
| Fortnite (Windows) | Characters with their movements and emotes, back blings, pickaxes, gliders and weapons. The installed copy has only part of them: the others come one by one from the public address the game itself uses, without any account. The first time it downloads the lists (about 400 MB). `HASSE_PORTING_ONLINE=0` turns this off |

The game is found by itself; if it is not, choose its folder. Version 0.2 was tested with full installs of Counter-Strike 2, Valorant and Fortnite. If a model comes out wrong, please [open an issue](https://github.com/HasseEditor/hasse-porting/issues) with its id.
The maps of Counter-Strike 2 come one area at a time (Bombsite A, Middle, Palace Interior…), with the names the game itself uses. The maps of Valorant come the same way (A Site, Mid, Attack Spawn…). The weapon skins of Counter-Strike 2 are painted by the game while it runs. The export of a skin brings the weapon in its base look, plus a `paint` folder with the colors, the pattern and the masks of that skin; Hasse Studio puts them together.

## Install

**Windows:** download `hasse-porting.exe` from [Releases](https://github.com/HasseEditor/hasse-porting/releases/latest) and open it. It is not signed, so Windows may ask for confirmation; the `.sha256` file next to it lets you check the download.

**Any system, with Python 3.10+:**

```sh
git clone https://github.com/HasseEditor/hasse-porting
cd hasse-porting
python -m hasse_porting
```

The first time, it downloads the extractor, [Source 2 Viewer](https://github.com/ValveResourceFormat/ValveResourceFormat) (MIT, about 65 MB), from its official release and checks it before use. For Valorant and Fortnite it downloads `hp-unreal` (46 MB), from the folder `unreal` of this project, built on [CUE4Parse](https://github.com/FabianFG/CUE4Parse) (Apache 2.0).

## MCP

```json
{ "mcpServers": { "hasse-porting": { "command": "C:\\path\\to\\hasse-porting.exe", "args": ["--mcp"] } } }
```

| Tool | What it does |
| --- | --- |
| `status` | Which games were found, and whether the extractor is ready |
| `install_engine` | Downloads and checks the extractor of a kind of game |
| `link_folder` | Uses the folder where you installed the game |
| `list_shelves` | Groups of models: agents, weapons, knives… |
| `search_models` | Searches by name, one page at a time |
| `save_icon` | Saves the picture the game itself shows for an item |
| `export_model` | Exports a model to a folder |
| `export_motions` | Exports the movements of a Valorant agent |

Set `HASSE_PORTING_HOME` to choose where it keeps its files.

## Command line

```sh
hasse-porting status
hasse-porting install
hasse-porting search cs2 ak47
hasse-porting export cs2 weapons/models/ak47/weapon_rif_ak47.vmdl_c D:\Models
```

## Rules

The models belong to the owners of the games. This program gives you no right over them.

- Use them only in **fan work, without commercial purpose**. Client videos, ads and products need permission from the owner.
- Do not share or sell the exported files.
- Read the game's own terms, such as the [Steam Subscriber Agreement](https://store.steampowered.com/subscriber_agreement/) and the [Riot terms](https://www.riotgames.com/en/terms-of-service). They may restrict extracting files, and following them is up to you.

Hasse Porting is an independent project. It is not affiliated with, endorsed by or sponsored by Valve, Riot, Epic or any game company. All names and trademarks belong to their owners.

---

## Português

Traz os modelos 3D dos jogos **que você tem instalados** para a sua cena 3D, em `.glb` e com textura.
Funciona na janela dele, por comando ou dentro de qualquer programa que fale MCP, como o Hasse Studio.

- **Não tem arquivo de jogo aqui.** Tudo é lido da cópia que está no seu computador e fica nele.
- **Ele só lê.** Não muda os arquivos do jogo nem mexe com o jogo aberto.
- **Jogos:** Counter-Strike 2, Dota 2, Deadlock e Half-Life: Alyx, pela Steam; Valorant e Fortnite, no Windows. Do Fortnite vêm personagens com os movimentos e os gestos, mochilas, picaretas, asas-delta e armas. O que não está no computador vem um por um do endereço público que o próprio jogo usa, sem conta nenhuma. Na primeira vez baixa as listas (uns 400 MB).
- **Valorant e Fortnite são trancados pelos donos.** Para abrir, o programa pergunta ao [UEDB](https://uedb.dev), um serviço público da comunidade, os dados da versão atual, e não guarda isso. A Riot e a Epic não autorizam programas de terceiros nos arquivos delas: **há risco para a sua conta**, e a decisão é sua.
- **Para instalar:** baixe o `hasse-porting.exe` em [Releases](https://github.com/HasseEditor/hasse-porting/releases/latest) e abra. Como ele não é assinado, o Windows pode pedir confirmação.
- **Skins de arma do CS** são pintadas pelo jogo na hora, então a arma vem com o visual de fábrica. As do Valorant vêm completas.
- **Mapas do Counter-Strike 2 e do Valorant:** vêm uma área por vez (Topo do meio, Ponto A, Base do ataque…).
- **Counter-Strike 2:** os agentes trazem a lista de movimentos do jogo (cada um vem quando é pedido, em .glb) e as caixas vêm com a animação de abrir e as imagens dos símbolos.
- **Testado** com o Counter-Strike 2, o Valorant e o Fortnite inteiros.

**Regras:** os modelos são dos donos dos jogos. Use só em trabalho de fã, sem fim comercial, e não repasse os arquivos. Vídeo de cliente, anúncio e produto precisam de permissão do dono. Leia também os termos do jogo, que podem limitar a extração.

## License

[MIT](LICENSE), for the code in this repository. Source 2 Viewer is a separate program with its own license. `hp-unreal` includes CUE4Parse, under the Apache License 2.0.
