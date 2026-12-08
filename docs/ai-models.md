# AI models of the Foto Craft suite

*[Italiano](modelli-ia.md)* · up to date with PresetCraftAppLicator 1.37.0

The suite uses six AI models, all **local**: no photo leaves the PC or the phone.

- **PC (PresetCraftAppLicator, AI engine)**: MetaCLIP 2 for search by subject, Qwen3.5-9B for the optional
  descriptions.
- **Phone (ViewerCraftStar)**: the text part of MetaCLIP 2, prepared by the PC, to search by typing; MediaPipe
  MagicTouch for the «Object (AI)» mask.
- **LightCraft**: YuNet and AuraFace to find and recognise faces. PresetCraftAppLicator uses them through
  lightcraft-cli, it doesn't install them.

## The models

| Model | What it's for | Exact name | Where | Notes |
| --- | --- | --- | --- | --- |
| MetaCLIP 2 giant (default) | Search by subject: «dog on the beach» finds photos without keywords | [`facebook/metaclip-2-worldwide-giant-378`](https://huggingface.co/facebook/metaclip-2-worldwide-giant-378) | PC | 14.6 GB, 16 GB GPU; about 19 photos/s on an RTX 3090. Multilingual |
| MetaCLIP 2 huge (alternative) | As above, lighter | [`facebook/metaclip-2-worldwide-huge-378`](https://huggingface.co/facebook/metaclip-2-worldwide-huge-378) | PC | 7.5 GB, 8 GB GPU; about 40 photos/s |
| MetaCLIP 2 b16 (alternative) | As above, for PCs without a GPU | [`facebook/metaclip-2-worldwide-b16`](https://huggingface.co/facebook/metaclip-2-worldwide-b16) | PC | 2.4 GB; about 150 photos/s with a GPU, 6 without |
| Text part of MetaCLIP 2 | On the phone turns the searched phrase into a fingerprint to compare with the photos' | `testo.onnx` + `tokenizer.json`, made from the chosen model | Phone | Italian+English vocabulary, 8-bit weights (or 4), int8 maths on the CPU. Shared by all libraries |
| Qwen3.5-9B | Photo descriptions and keywords (optional) | [`Qwen/Qwen3.5-9B`](https://huggingface.co/Qwen/Qwen3.5-9B) | PC | 19.3 GB. With the fast engine 0.3 s per photo on an RTX 3090 (see below). Chosen on 30 test photos: richer descriptions than Qwen3-VL-8B; a 27B at 4 bits was 4 times slower and no better |
| Qwen3-VL-8B (alternative) | As above, Transformers only | [`Qwen/Qwen3-VL-8B-Instruct`](https://huggingface.co/Qwen/Qwen3-VL-8B-Instruct) | PC | 17.5 GB, 20 GB GPU |
| Qwen3-VL-4B (alternative) | As above, older 12 GB cards | [`Qwen/Qwen3-VL-4B-Instruct`](https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct) | PC | 8.9 GB, 12 GB GPU |
| YuNet | Finding faces in photos | `yunet-2023mar` | LightCraft | MIT. Installed in LightCraft by the user; PresetCraftAppLicator uses it in batches of 100 photos |
| AuraFace v1 | Recognising who it is («Maybe it's…?» suggestions on the phone) | AuraFace v1 | LightCraft | Apache 2.0. Only suggests people already named on at least 5 faces |
| MediaPipe MagicTouch | «Object (AI)» mask in the phone editor: tap an object and it is cut out | `magic_touch.tflite` | Phone | Google, Apache 2.0; included in the app |

PresetCraftAppLicator recommends the first model of each group that fits the card's memory.

## Inference engines

| Where | Engine | Models | Hardware and precision |
| --- | --- | --- | --- |
| PC | [llama.cpp](https://github.com/ggml-org/llama.cpp) (official release b12931, `llama-server`) — **fast engine** | Qwen3.5-9B | NVIDIA RTX GPU (20 series or newer) from 8 GB; Q8_0 or Q4_K_M weights, f16 vision part |
| PC | PyTorch 2.14.1 (CUDA 12.6) + Transformers 5.23, in a Python 3.13 environment made with uv | MetaCLIP 2; Qwen in the «Compatible» choice and as the fallback | MetaCLIP in float16 on the GPU (float32 on the CPU); Qwen in bfloat16, GPU only |
| PC, preparation | ONNX Runtime 1.32 (MatMulNBits quantizer) | Text part of MetaCLIP for the phone | Converts and compresses to 8 or 4 bits |
| PC, preparation | llama.cpp b12931 conversion scripts (`assets/llama-convert`) + `llama-quantize` | Qwen3.5-9B → GGUF | Run with the engine's Python, no extra packages |
| Phone | ONNX Runtime for Android 1.32 | Text part of MetaCLIP | CPU, up to 4 threads, int8 maths |
| Phone | LiteRT 1.4.2 (formerly TensorFlow Lite) | MagicTouch | Phone GPU; if it fails, CPU with 4 threads |
| LightCraft | Its own ONNX engine, in Rust (ndarray + matrixmultiply) | YuNet, AuraFace | CPU only (AVX-512 when available) |

## The fast description engine (since 1.36.0)

Descriptions are the heaviest job in the suite. With Transformers, PyTorch launches a separate GPU computation for
every operation: a single photo took 6.7 s although the 3090 could generate the text 3-4 times faster. llama.cpp
records the computations once and replays them together, and works with compressed weights.

### How it works

- **Official programs**: PresetCraftAppLicator downloads llama.cpp release b12931 from GitHub and checks its SHA-256
  (pinned in the code). It picks the CUDA 13.5 build if the NVIDIA driver is 580 or newer, otherwise CUDA 12.4
  (driver 528 and newer).
- **Weights made on the PC** from the official `Qwen/Qwen3.5-9B` model already downloaded, with the conversion scripts
  of the same release (Q8_0 directly; Q4_K_M through a 16-bit file removed afterwards). The original stays on disk: it
  is the Transformers fallback.
- **Profile by card memory** (chosen automatically, checked with a start-up test when installing):

  | Card memory | Weights | Photos at a time (fallbacks) | Memory used (measured) |
  | --- | --- | --- | --- |
  | 20 GB or more | Q8_0 | 64 (32, 16) | 14.9 GB |
  | 15–20 GB | Q8_0 | 32 (16, 4) | 12.3 GB |
  | 11–15 GB | Q4_K_M | 32 (16, 4) | 9.0 GB |
  | 9.5–11 GB | Q4_K_M | 16 (8, 2) | 7.7 GB |
  | 7.5–9.5 GB | Q4_K_M | 4 (2, 1) | about 6.6 GB |

- **`llama-server` options**: `-ngl 999 -fa on -np <photos at a time> -c <1024 × photos at a time> --cache-ram 0
  --no-cache-prompt -ctxcp 0 --threads-http <photos at a time + 8> --jinja`, thinking off (`enable_thinking: false`),
  temperature 0. llama-server's prompt cache saved about 110 MB to RAM for every finished photo: turned off, 13% less
  time.
- **The thumbnail file as it is**: the engine sends llama-server the thumbnail JPEG without re-encoding it
  (re-encoded, the keywords shared with the reference dropped from 0.63 to 0.54).
- **Always works**: if the server doesn't start, it retries with fewer photos at a time and then with Transformers
  (where the card can hold it, about 22 GB). If it stops mid-job the AI engine resumes where it was, as with
  Transformers. llama-server is tied to the AI engine with a Windows Job: if the engine closes, the server closes too.
  Changing engine doesn't rewrite the descriptions (the model stays Qwen/Qwen3.5-9B).
- **Graphics card turn** (since 1.37.0): the AI engine and DocumentCraftRevolution take turns on the GPU (token
  `CraftSuite-GPU`, a Windows mutex). Whoever finds it busy asks for it and waits; whoever holds it gives it up
  after 10 minutes of work, saving, and later resumes where it was. So the two models never fill the video memory
  together.

### Measurements (RTX 3090 24 GB, driver 621, 85% power limit)

Same prompt as PresetCraftAppLicator, 448 px thumbnails, about 95 tokens generated per photo. «One photo» = a photo on
its own (the everyday case); «steady» = 200 random photos.

| Engine | One photo | Steady | Graphics memory | Shared keywords* |
| --- | --- | --- | --- | --- |
| Transformers bf16 (up to 1.35) | 6.74 s | 0.63 s (16 at a time) | 21 GB | reference |
| Transformers + flash-linear-attention | 5.32 s | 0.52 s (16 at a time) | 20 GB | 0.78 |
| llama.cpp bf16 | 2.07 s | 0.42 s (32 at a time) | 19 GB | 0.63 |
| **llama.cpp Q8_0 (fast engine)** | **1.2 s** | **0.28–0.31 s (64 at a time)** | **15 GB** | 0.63–0.70 |
| llama.cpp Q4_K_M | 0.92 s | 0.29 s (32 at a time) | 9 GB | rewords more, still correct |
| vLLM 0.30 FP8 (WSL2, not used) | 1.72 s | 0.145 s (64 at a time) | ~20 GB fixed | 0.53 |

\* Average share of keywords equal to the reference on 30 test photos: it measures how close the text stays to the
original, not correctness (every version describes the photos correctly, with the same length, about 40 words and
11 keywords).

### What we tried and dropped

- **flash-linear-attention** (with triton-windows) inside Transformers: only −17/21%. The limit is Transformers'
  generation loop, not Qwen3.5's linear attention.
- **llama.cpp built only for the 3090** (CUDA 13.0, sm_86): same speed as the official CUDA 13.5 release.
- **128 photos at a time** (0.375 s) and **bigger physical batches** (`-ub 2048 -b 4096`, 0.295 s): worse than 64.
- **vLLM**: the fastest at steady state with FP8 weights (Marlin: 8-bit weights, 16-bit maths, the only option on
  30-series cards), but it only runs on Linux (on Windows it needs WSL2 with virtualization on in the BIOS and a
  distro of over 10 GB), starts in 4–6 minutes, keeps about 20 GB busy even when idle, is slower than llama.cpp on a
  single photo, and per-tensor FP8 invents a few more details. In bf16 it doesn't fit a 24 GB card.
- **Theoretical limit with llama.cpp**: about 0.20 s per photo. The server reads images one at a time (66 ms each)
  and pauses generation meanwhile; getting that 30% back would need a dedicated «wave» executor.

## Supporting libraries

On the PC PresetCraftAppLicator installs them itself in the AI engine folder, at fixed versions; on the phone they are
inside the app.

| Where | Library | Version | What it's for |
| --- | --- | --- | --- |
| PC | Python | 3.13 | Language of the AI engine |
| PC | uv | 0.13.9 | Downloads Python and installs the libraries |
| PC | torchvision | 0.29.1 | PyTorch's companion for images |
| PC | tokenizers | 0.23.3 | Splits phrases into tokens for MetaCLIP and Qwen |
| PC | sentencepiece | latest | MetaCLIP 2 vocabulary |
| PC | huggingface_hub | 2.4.0 | Downloads the models from Hugging Face |
| PC | safetensors | 0.8.0 | Reads the model weights |
| PC | onnx / onnxscript | 1.23.2 / 0.7.2 | Write the phone model |
| PC | protobuf | latest | ONNX file format |
| PC | numpy | 2.5.4 | Fingerprint maths |
| PC | Pillow | 13.0.0 | Opens and resizes previews |
| PC | rawpy | 0.28.0 | Extracts the JPEG preview from RAW files |
| PC | llama.cpp (gguf-py, convert_hf_to_gguf) | b12931 | Converts Qwen3.5-9B to GGUF, shipped with the app (`assets/llama-convert`) |
| Phone | litert-gpu, litert-gpu-api | 1.4.2 | MagicTouch on the GPU |
| Phone | AiTokenizer (ViewerCraftStar code) | — | Tokens of the searched phrase from `tokenizer.json` |
| LightCraft | ndarray, matrixmultiply | 0.17.2, 0.3.11 | Maths of the faces ONNX engine |

## Licences

MetaCLIP 2: CC-BY-NC 4.0 (non-commercial use) · Qwen3.5 and Qwen3-VL: Apache 2.0 · llama.cpp: MIT · YuNet: MIT ·
AuraFace: Apache 2.0 · MediaPipe MagicTouch: Apache 2.0. No model ships with the installer: they are downloaded from
their official sources when first turned on (MagicTouch is inside the phone app).
