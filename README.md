# Yummi

Uma soundboard preta e branca que fala pelo seu microfone.

Escreva uma frase e ela sai como voz no Discord, no jogo ou na chamada. Toque
um MP3 que você já tem. Ou escolha uma janela aberta — o Brave, o Spotify — e
mande o áudio **daquele programa** junto, sem levar o resto do computador.

```
YUMMI                          TEXTO  >>  FALA  >>  MICROFONE
███ ██ ██  █   █    █      █
```

## As três abas

| Aba | O que faz |
| --- | --- |
| **FALA** | texto vira voz e vai para a saída; o que você repete fica salvo na biblioteca de clipes |
| **ARQUIVOS** | toca MP3, WAV, OGG, FLAC, OPUS e AIFF direto de uma pasta sua, sem importar nada |
| **PONTE** | captura o áudio de uma janela aberta (ou de uma entrada de áudio) e reaplica ao vivo |

As duas saídas escolhidas no topo — o cabo virtual que vira microfone e o
monitor onde você se ouve — valem para as três abas ao mesmo tempo.

## Requisitos

- Python 3.10 ou mais novo
- Windows, para a captura por janela (build 20348+, ou seja, qualquer
  Windows 11). O resto funciona em Linux e macOS.
- [VB-CABLE](https://vb-audio.com/Cable/) ou VoiceMeeter, para o áudio chegar
  no microfone dos outros programas

## Instalação

```bash
git clone https://github.com/ayunaangel/Yummi_text-to-speech.git
cd Yummi_text-to-speech
pip install -e .
yummi
```

No Windows, `yummi-gui` abre a janela sem o console preto atrás. `yummi`
mantém o console, útil quando algo dá errado.

## Fazendo o Yummi virar seu microfone

O Windows não deixa um programa escrever direto num microfone — é preciso um
cabo de áudio virtual no meio do caminho:

1. Instale o [VB-CABLE](https://vb-audio.com/Cable/) e reinicie.
2. No Yummi, em **SAÍDA (VIRA SEU MICROFONE)**, escolha `CABLE Input`. Ele já
   vem selecionado quando é detectado.
3. Em **MONITOR (VOCÊ OUVE)**, escolha seu fone.
4. No Discord (ou no jogo, ou no OBS), selecione `CABLE Output` como microfone.

Sem o cabo o programa funciona igual, só que o som fica entre você e o fone.

## Falando

Escreva na aba **FALA** e aperte `Ctrl` + `Enter`. A voz vem das vozes neurais
do `edge-tts`; se elas não responderem, o `gTTS` assume sem você perceber.
Cada frase é guardada em cache, então repetir é instantâneo — e funciona sem
internet a partir da segunda vez.

`SALVAR NA BIBLIOTECA` guarda a fala como clipe. Os clipes disparam por
clique, `Enter` ou pelas teclas `1`–`9`.

## Mandando o áudio de um programa

Na aba **PONTE**: escolha a janela na lista, confira a saída lá em cima e
aperte `LIGAR A PONTE`.

A captura é **por programa**, não pelo que sai na placa de som. O Yummi pega o
áudio daquele processo e da árvore de filhos dele — que é o que faz o Brave
funcionar, já que cada aba dele é um processo separado. O resto do computador
fica de fora: notificação do Discord, som de jogo, sua própria voz, nada disso
vai junto.

Abriu o programa depois de abrir o Yummi? `ATUALIZAR` recarrega a lista. A
escolha fica salva pelo nome do executável, então fechar e reabrir o Brave não
perde nada — o PID muda, o `brave.exe` não.

Dá para capturar uma **entrada de áudio** em vez de uma janela: a `Mixagem
estéreo` (tudo que você ouve) e o retorno de um cabo virtual aparecem na mesma
lista, abaixo das janelas. Nesse caso a ponte recusa destinos que criariam
laço — devolver o `CABLE Output` para o `CABLE Input`, ou a `Mixagem estéreo`
para o alto-falante que ela mesma captura, seria realimentação infinita — e
escreve na tela por que aquela saída ficou de fora. Com captura por janela
isso não acontece: não existe laço possível.

## Atalhos

| Tecla | O que faz |
| --- | --- |
| `Ctrl` + `Enter` | fala o texto |
| `Ctrl` + `S` | salva o texto como clipe |
| `Ctrl` + `O` | abre um arquivo de áudio e toca |
| `Esc` | para a reprodução |
| `F5` | procura dispositivos de áudio de novo |
| `1`–`9` | tocam os primeiros itens da lista em foco |
| `Delete` | remove o clipe selecionado |

Atalhos **globais**, com a janela minimizada, ainda não vêm ligados. A camada
está pronta em `yummi/hotkeys.py`: instale o `pynput` e marque
`"atalhos_globais": true` no `config.json`.

## Onde ficam os arquivos

Nada fica no repositório. Tudo vai para `%APPDATA%\Yummi` (no Linux,
`~/.local/share/Yummi`):

```
Yummi/
├── config.json      saídas, voz, pasta de áudios, origem da ponte
├── clipes/          a biblioteca + biblioteca.json
└── cache/           as falas já sintetizadas
```

Para trocar de voz, `python -m edge_tts --list-voices` lista todas; o nome vai
em `voz_edge` no `config.json`. O padrão é `pt-BR-FranciscaNeural`.

## Por dentro

```
yummi/
├── audio/
│   ├── devices.py   descoberta e escolha de dispositivos
│   ├── loader.py    decodificação, reamostragem, normalização
│   ├── player.py    reprodução em várias saídas e a ponte ao vivo
│   └── loopback.py  captura por processo (WASAPI process loopback)
├── tts/             motores de síntese, fallback e cache
├── ui/              a janela Tkinter e o tema preto e branco
├── library.py       a biblioteca de clipes
├── files.py         a varredura da pasta de áudios
├── config.py        preferências em JSON
└── hotkeys.py       atalhos globais (preparados, desligados)
```

Cinco dependências, nenhuma pesada: `numpy`, `sounddevice`, `soundfile`,
`edge-tts` e `gTTS`. O MP3 é decodificado direto da memória pela libsndfile —
sem ffmpeg e sem arquivo temporário.

A captura por janela usa `ActivateAudioInterfaceAsync` com parâmetros de
process loopback. Como essa API é só de C/COM e não tem binding em Python, as
interfaces são chamadas em `ctypes` puro, pela posição de cada método na
vtable. Fora do Windows o módulo importa normalmente e só a captura recusa,
com recado.

Só a pasta `ui/` conhece o Tkinter e só a `audio/` conhece o PortAudio — por
isso o resto roda nos testes sem placa de som e sem tela.

```bash
pip install -e ".[dev]"
pytest
ruff check .
```

## English

A black-and-white soundboard that speaks through your microphone. Type a line
and it comes out as speech in Discord, a game or a call; play an MP3 you
already have; or pick an open window — Brave, Spotify — and bridge **that
program's** audio, without dragging the rest of the machine along.

Speech comes from Microsoft's `edge-tts` neural voices, with `gTTS` as a
fallback, and every phrase is cached after the first time. The per-window
capture uses WASAPI process loopback (Windows build 20348+), reaching the COM
API through plain `ctypes`.

```bash
pip install -e .
yummi
```

To route it into your mic, install [VB-CABLE](https://vb-audio.com/Cable/),
pick `CABLE Input` as the output in Yummi, and select `CABLE Output` as your
microphone in the other app. The interface is in Brazilian Portuguese.

## Licença

MIT — veja [LICENSE](LICENSE).
