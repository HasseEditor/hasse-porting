# Hasse Porting

Brings the 3D models of the games **you have installed** to your 3D scene, as `.glb` files with textures.
Use it in its own window, from the command line, or from any program that speaks [MCP](https://modelcontextprotocol.io) (Hasse Studio, Claude, Cursor…).

[Português](#português)

- **No game files here.** This repository and its downloads contain no model, texture or key from any game. Everything is read from the copy on your computer and stays on it.
- **It only reads.** The game's files are never changed, and nothing touches the running game.
- **Free and open** (MIT). No account, no telemetry.

## Games

| Game | How |
| --- | --- |
| Counter-Strike 2, Dota 2, Deadlock, Half-Life: Alyx | Directly from the copy installed by Steam |
| Fortnite | Not here. Use [Fortnite Porting](https://github.com/h4lfheart/FortnitePorting), a separate project |
| Valorant and other games with encrypted files | Not supported |

Version 0.1 was tested with sample Source 2 models, not yet with a full install of each game. If a model comes out wrong, please [open an issue](https://github.com/HasseEditor/hasse-porting/issues) with its id.
Weapon skins are painted by the game while it runs, so weapons come with their base look.

## Install

**Windows:** download `hasse-porting.exe` from [Releases](https://github.com/HasseEditor/hasse-porting/releases/latest) and open it. It is not signed, so Windows may ask for confirmation; the `.sha256` file next to it lets you check the download.

**Any system, with Python 3.10+:**

```sh
git clone https://github.com/HasseEditor/hasse-porting
cd hasse-porting
python -m hasse_porting
```

The first time, it downloads the extractor, [Source 2 Viewer](https://github.com/ValveResourceFormat/ValveResourceFormat) (MIT, about 65 MB), from its official release and checks it before use.

## MCP

```json
{ "mcpServers": { "hasse-porting": { "command": "C:\\path\\to\\hasse-porting.exe", "args": ["--mcp"] } } }
```

| Tool | What it does |
| --- | --- |
| `status` | Which games were found, and whether the extractor is ready |
| `install_engine` | Downloads and checks the extractor |
| `list_shelves` | Groups of models: agents, weapons, knives… |
| `search_models` | Searches by name, one page at a time |
| `export_model` | Exports a model as `.glb` to a folder |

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
- Read the game's own terms, such as the [Steam Subscriber Agreement](https://store.steampowered.com/subscriber_agreement/). They may restrict extracting files, and following them is up to you.

Hasse Porting is an independent project. It is not affiliated with, endorsed by or sponsored by Valve or any game company. All names and trademarks belong to their owners.

---

## Português

Traz os modelos 3D dos jogos **que você tem instalados** para a sua cena 3D, em `.glb` e com textura.
Funciona na janela dele, por comando ou dentro de qualquer programa que fale MCP, como o Hasse Studio.

- **Não tem arquivo de jogo aqui.** Tudo é lido da cópia que está no seu computador e fica nele.
- **Ele só lê.** Não muda os arquivos do jogo nem mexe com o jogo aberto.
- **Jogos:** Counter-Strike 2, Dota 2, Deadlock e Half-Life: Alyx, pela Steam. Para Fortnite, use o [Fortnite Porting](https://github.com/h4lfheart/FortnitePorting), que é outro projeto. Valorant não funciona.
- **Para instalar:** baixe o `hasse-porting.exe` em [Releases](https://github.com/HasseEditor/hasse-porting/releases/latest) e abra. Como ele não é assinado, o Windows pode pedir confirmação.
- **Skins de arma** são pintadas pelo jogo na hora, então a arma vem com o visual de fábrica.
- **Ainda em teste:** a versão 0.1 foi testada com modelos de amostra, não com cada jogo completo.

**Regras:** os modelos são dos donos dos jogos. Use só em trabalho de fã, sem fim comercial, e não repasse os arquivos. Vídeo de cliente, anúncio e produto precisam de permissão do dono. Leia também os termos do jogo, que podem limitar a extração.

## License

[MIT](LICENSE), for the code in this repository. Source 2 Viewer is a separate program with its own license.
