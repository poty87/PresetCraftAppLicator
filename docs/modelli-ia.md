# Modelli di IA della Suite Foto Craft

*[English](ai-models.md)* · aggiornato alla PresetCraftAppLicator 1.37.0

La suite usa sei modelli di IA, tutti **in locale**: nessuna foto lascia il PC o il telefono.

- **PC (PresetCraftAppLicator, Motore IA)**: MetaCLIP 2 per la ricerca per soggetto, Qwen3.5-9B per le descrizioni
  facoltative.
- **Telefono (ViewerCraftStar)**: la parte testo di MetaCLIP 2, preparata dal PC, per cercare scrivendo; MediaPipe
  MagicTouch per la maschera «Oggetto (IA)».
- **LightCraft**: YuNet e AuraFace per trovare e riconoscere i volti. PresetCraftAppLicator li usa tramite
  lightcraft-cli, non li installa.

## I modelli

| Modello | A cosa serve | Nome esatto | Dove | Note |
| --- | --- | --- | --- | --- |
| MetaCLIP 2 giant (predefinito) | Ricerca per soggetto: «cane sulla spiaggia» trova le foto senza parole chiave | [`facebook/metaclip-2-worldwide-giant-378`](https://huggingface.co/facebook/metaclip-2-worldwide-giant-378) | PC | 14,6 GB, 16 GB di GPU; circa 19 foto/s su una RTX 3090. Multilingue |
| MetaCLIP 2 huge (alternativa) | Come sopra, più leggero | [`facebook/metaclip-2-worldwide-huge-378`](https://huggingface.co/facebook/metaclip-2-worldwide-huge-378) | PC | 7,5 GB, 8 GB di GPU; circa 40 foto/s |
| MetaCLIP 2 b16 (alternativa) | Come sopra, per PC senza GPU | [`facebook/metaclip-2-worldwide-b16`](https://huggingface.co/facebook/metaclip-2-worldwide-b16) | PC | 2,4 GB; circa 150 foto/s con GPU, 6 senza |
| Parte testo di MetaCLIP 2 | Sul telefono trasforma la frase cercata in un'impronta da confrontare con quelle delle foto | `testo.onnx` + `tokenizer.json`, ricavati dal modello scelto | Telefono | Vocabolario italiano+inglese, pesi a 8 bit (o 4), conti int8 sulla CPU. Condivisa tra le librerie |
| Qwen3.5-9B | Descrizioni e parole chiave delle foto (facoltative) | [`Qwen/Qwen3.5-9B`](https://huggingface.co/Qwen/Qwen3.5-9B) | PC | 19,3 GB. Con il motore veloce 0,3 s a foto su una RTX 3090 (vedi sotto). Scelto su 30 foto di prova: descrizioni più ricche di Qwen3-VL-8B; un 27B a 4 bit era 4 volte più lento e non migliore |
| Qwen3-VL-8B (alternativa) | Come sopra, solo con Transformers | [`Qwen/Qwen3-VL-8B-Instruct`](https://huggingface.co/Qwen/Qwen3-VL-8B-Instruct) | PC | 17,5 GB, 20 GB di GPU |
| Qwen3-VL-4B (alternativa) | Come sopra, schede vecchie da 12 GB | [`Qwen/Qwen3-VL-4B-Instruct`](https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct) | PC | 8,9 GB, 12 GB di GPU |
| YuNet | Trovare i volti nelle foto | `yunet-2023mar` | LightCraft | MIT. Installato in LightCraft dall'utente; PresetCraftAppLicator lo usa a lotti di 100 foto |
| AuraFace v1 | Riconoscere chi è (suggerimenti «Forse è…?» sul telefono) | AuraFace v1 | LightCraft | Apache 2.0. Suggerisce solo persone già nominate su almeno 5 volti |
| MediaPipe MagicTouch | Maschera «Oggetto (IA)» nell'editor del telefono: tocchi un oggetto e lo scontorna | `magic_touch.tflite` | Telefono | Google, Apache 2.0; incluso nell'app |

PresetCraftAppLicator consiglia il primo modello di ogni gruppo adatto alla memoria della scheda.

## Motori di inferenza

| Dove | Motore | Modelli | Hardware e precisione |
| --- | --- | --- | --- |
| PC | [llama.cpp](https://github.com/ggml-org/llama.cpp) (release ufficiale b12931, `llama-server`) — **motore veloce** | Qwen3.5-9B | GPU NVIDIA RTX (serie 20 o più recenti) da 8 GB; pesi Q8_0 o Q4_K_M, parte visiva f16 |
| PC | PyTorch 2.14.1 (CUDA 12.6) + Transformers 5.23, in un ambiente Python 3.13 creato con uv | MetaCLIP 2; Qwen nella scelta «Compatibile» e come ripiego | MetaCLIP in float16 sulla GPU (float32 sulla CPU); Qwen in bfloat16, solo GPU |
| PC, preparazione | ONNX Runtime 1.32 (quantizzatore MatMulNBits) | Parte testo di MetaCLIP per il telefono | Converte e comprime a 8 o 4 bit |
| PC, preparazione | Script di conversione di llama.cpp b12931 (`assets/llama-convert`) + `llama-quantize` | Qwen3.5-9B → GGUF | Eseguiti con il Python del motore, nessun pacchetto in più |
| Telefono | ONNX Runtime per Android 1.32 | Parte testo di MetaCLIP | CPU, fino a 4 thread, conti int8 |
| Telefono | LiteRT 1.4.2 (ex TensorFlow Lite) | MagicTouch | GPU del telefono; se non va, CPU a 4 thread |
| LightCraft | Motore ONNX proprio, in Rust (ndarray + matrixmultiply) | YuNet, AuraFace | Solo CPU (AVX-512 se c'è) |

## Il motore veloce delle descrizioni (dalla 1.36.0)

Le descrizioni sono il lavoro più pesante della suite. Con Transformers, PyTorch lancia un calcolo separato sulla GPU
per ogni operazione: una foto sola richiedeva 6,7 s anche se la 3090 potrebbe generare il testo 3-4 volte più in
fretta. llama.cpp registra i calcoli una volta e li riesegue tutti insieme, e lavora con pesi compressi.

### Come funziona

- **Programmi ufficiali**: PresetCraftAppLicator scarica da GitHub la release b12931 di llama.cpp e ne controlla lo
  SHA-256 (fissato nel codice). Sceglie la versione CUDA 13.5 se il driver NVIDIA è 580 o più recente, altrimenti la
  CUDA 12.4 (driver dal 528).
- **Pesi ricavati sul PC** dal modello ufficiale `Qwen/Qwen3.5-9B` già scaricato, con gli script di conversione della
  stessa release (Q8_0 direttamente; Q4_K_M passando da un file a 16 bit poi tolto). L'originale resta sul disco: è il
  ripiego con Transformers.
- **Profilo per la memoria della scheda** (scelto da solo, verificato con una prova di avvio all'installazione):

  | Memoria della scheda | Pesi | Foto insieme (ripieghi) | Memoria usata (misurata) |
  | --- | --- | --- | --- |
  | 20 GB o più | Q8_0 | 64 (32, 16) | 14,9 GB |
  | 15–20 GB | Q8_0 | 32 (16, 4) | 12,3 GB |
  | 11–15 GB | Q4_K_M | 32 (16, 4) | 9,0 GB |
  | 9,5–11 GB | Q4_K_M | 16 (8, 2) | 7,7 GB |
  | 7,5–9,5 GB | Q4_K_M | 4 (2, 1) | circa 6,6 GB |

- **Opzioni di `llama-server`**: `-ngl 999 -fa on -np <foto insieme> -c <1024 × foto insieme> --cache-ram 0
  --no-cache-prompt -ctxcp 0 --threads-http <foto insieme + 8> --jinja`, ragionamento spento
  (`enable_thinking: false`), temperatura 0. La cache dei prompt di llama-server salvava circa 110 MB in RAM a ogni foto
  finita: spenta, il 13% in meno di tempo.
- **Il file della miniatura così com'è**: il motore manda a llama-server il JPEG della miniatura senza ricomprimerlo
  (ricompresso, le parole chiave in comune con il riferimento scendevano da 0,63 a 0,54).
- **Sempre funzionante**: se il server non parte, si riprova con meno foto insieme e poi con Transformers (dove la
  scheda lo regge, circa 22 GB). Se si ferma a metà lavoro il Motore IA riparte da dove era arrivato, come con
  Transformers. llama-server è legato al Motore IA con un Job di Windows: se il motore si chiude, il server si chiude
  con lui. Cambiare motore non fa riscrivere le descrizioni (il modello resta Qwen/Qwen3.5-9B).
- **Turno sulla scheda video** (dalla 1.37.0): il Motore IA e DocumentCraftRevolution usano la GPU a turno (gettone
  `CraftSuite-GPU`, un mutex di Windows). Chi la trova occupata la chiede e aspetta; chi la tiene la cede dopo
  10 minuti di lavoro, salvando, e riprende più tardi da dove era arrivato. Così i due modelli non riempiono insieme
  la memoria video.

### Misure (RTX 3090 24 GB, driver 621, limite di potenza 85%)

Stesso prompt di PresetCraftAppLicator, miniature da 448 px, circa 95 token generati a foto. «Una foto» = una foto da
sola (il caso di tutti i giorni); «a regime» = 200 foto a caso.

| Motore | Una foto | A regime | Memoria video | Parole chiave in comune* |
| --- | --- | --- | --- | --- |
| Transformers bf16 (fino alla 1.35) | 6,74 s | 0,63 s (16 insieme) | 21 GB | riferimento |
| Transformers + flash-linear-attention | 5,32 s | 0,52 s (16 insieme) | 20 GB | 0,78 |
| llama.cpp bf16 | 2,07 s | 0,42 s (32 insieme) | 19 GB | 0,63 |
| **llama.cpp Q8_0 (motore veloce)** | **1,2 s** | **0,28–0,31 s (64 insieme)** | **15 GB** | 0,63–0,70 |
| llama.cpp Q4_K_M | 0,92 s | 0,29 s (32 insieme) | 9 GB | riformula di più, resta corretto |
| vLLM 0.30 FP8 (WSL2, non usato) | 1,72 s | 0,145 s (64 insieme) | ~20 GB fissi | 0,53 |

\* Quota media di parole chiave uguali a quelle di riferimento su 30 foto di prova: misura quanto il testo resta vicino
all'originale, non la correttezza (tutte le versioni descrivono correttamente le foto e hanno la stessa lunghezza,
circa 40 parole e 11 parole chiave).

### Cosa abbiamo provato e scartato

- **flash-linear-attention** (con triton-windows) dentro Transformers: solo −17/21%. Il limite è il ciclo di
  generazione di Transformers, non l'attenzione lineare di Qwen3.5.
- **llama.cpp compilato solo per la 3090** (CUDA 13.0, sm_86): stessa velocità della release ufficiale CUDA 13.5.
- **128 foto insieme** (0,375 s) e **lotti fisici più grandi** (`-ub 2048 -b 4096`, 0,295 s): peggio di 64.
- **vLLM**: il più veloce a regime con i pesi FP8 (Marlin: pesi a 8 bit, conti a 16 bit, gli unici possibili sulle
  schede serie 30), ma gira solo in Linux (su Windows serve WSL2 con la virtualizzazione attiva nel BIOS e una distro
  da oltre 10 GB), si avvia in 4–6 minuti, tiene occupati circa 20 GB anche quando lavora poco, su una foto sola è più
  lento di llama.cpp e con FP8 per-tensore inventa qualche dettaglio in più. In bf16 non ci sta nella memoria di una
  scheda da 24 GB.
- **Limite teorico con llama.cpp**: circa 0,20 s a foto. Il server legge le immagini una alla volta (66 ms l'una) e
  intanto ferma la generazione; recuperare quel 30% richiederebbe un esecutore proprio «a ondate».

## Librerie di contorno

Sul PC PresetCraftAppLicator le installa da sé nella cartella del Motore IA, a versioni fisse; sul telefono sono
dentro l'app.

| Dove | Libreria | Versione | A cosa serve |
| --- | --- | --- | --- |
| PC | Python | 3.13 | Linguaggio del Motore IA |
| PC | uv | 0.13.9 | Scarica Python e installa le librerie |
| PC | torchvision | 0.29.1 | Compagna di PyTorch per le immagini |
| PC | tokenizers | 0.23.3 | Spezza le frasi in token per MetaCLIP e Qwen |
| PC | sentencepiece | ultima | Vocabolario di MetaCLIP 2 |
| PC | huggingface_hub | 2.4.0 | Scarica i modelli da Hugging Face |
| PC | safetensors | 0.8.0 | Legge i pesi dei modelli |
| PC | onnx / onnxscript | 1.23.2 / 0.7.2 | Scrivono il modello del telefono |
| PC | protobuf | ultima | Formato dei file ONNX |
| PC | numpy | 2.5.4 | Calcoli sulle impronte |
| PC | Pillow | 13.0.0 | Apre e ridimensiona le anteprime |
| PC | rawpy | 0.28.0 | Estrae l'anteprima JPEG dai RAW |
| PC | llama.cpp (gguf-py, convert_hf_to_gguf) | b12931 | Conversione di Qwen3.5-9B in GGUF, inclusa nell'app (`assets/llama-convert`) |
| Telefono | litert-gpu, litert-gpu-api | 1.4.2 | MagicTouch sulla GPU |
| Telefono | AiTokenizer (codice di ViewerCraftStar) | — | Token della frase cercata da `tokenizer.json` |
| LightCraft | ndarray, matrixmultiply | 0.17.2, 0.3.11 | Calcoli del motore ONNX dei volti |

## Licenze

MetaCLIP 2: CC-BY-NC 4.0 (uso non commerciale) · Qwen3.5 e Qwen3-VL: Apache 2.0 · llama.cpp: MIT · YuNet: MIT ·
AuraFace: Apache 2.0 · MediaPipe MagicTouch: Apache 2.0. Nessun modello è incluso nell'installazione: si scaricano dalle
fonti ufficiali alla prima attivazione (MagicTouch è nell'app del telefono).
