# Third-party software, models and licensing

**Not legal advice; no lawyer has reviewed this.** Re-checked on 2 December 2026 on the development computer
(Windows 11, Python 3.12.10, Ollama 0.40.14).

Every statement below is tagged:
- **Confirmed**: read from a licence file, package metadata or binary on this computer, or from an official page read
  on 2 December 2026.
- **Likely**: an inference that a person with the right expertise must verify.
- **Unresolved**: a question nobody has answered.

## 1. This project's own licence and ownership

**Confirmed**
- There is no `LICENSE` file. The README says the *intended* licence is GPL-3.0-or-later; it has not been applied.
- The Git history is one commit by one identity (the owner's GitHub account). The README states that the code was
  written with Claude Code. Nothing in the repository states that a university, employer, course or collaborator was involved.
- GitHub's documentation says: "without a license, the default copyright laws apply" and "you retain all rights to
  your source code and no one may reproduce, distribute, or create derivative works from your work." For a public
  repository it adds: "other users of GitHub.com have the right to view and fork your repository."
- GitHub's Terms of Service (section D.5) say that by making a repository public you "grant other Users a
  nonexclusive, worldwide license to use, display, perform and reproduce (by forking) Your Content".
- Anthropic's Consumer Terms (effective 8 October 2025) say: "Subject to your compliance with our Terms, we assign to
  you all of our right, title, and interest—if any—in Outputs." Its Commercial Terms (effective 17 June 2025) say the
  customer "owns its Outputs". Which of the two applies depends on the account that was used.

**Unresolved**
- Whether anyone other than the owner has rights in the project: a university, an employer, an internship or course
  agreement with an intellectual-property clause, or a collaborator. Only the owner can answer this.
- Copyright status of code written by an AI assistant. The U.S. Copyright Office page says its report on
  copyrightability of AI outputs was published on 29 January 2025; its conclusions could not be read in this check.
- Which Anthropic terms govern the account that produced the code.

**What leaving the repository without a licence means (from the GitHub text above):** people can read the code and
fork it on GitHub, but have no permission to reuse, copy or build on it elsewhere, and contributions cannot sensibly
be accepted. That is a common state for a portfolio project.

## 2. Publishing the source is not distributing a program
| | Publishing this repository | Distributing an installer or bundle (**not cleared**) |
|---|---|---|
| What is handed over | IGRUS's code, documents, four screenshots, a list of checksums | The above plus Python packages, native libraries and perhaps models |
| Third-party code or models included | None found: no packages, fonts, sounds, icons, models or weights are committed | All of them |
| Who fetches the dependencies | Each user, from the original publishers | You |
| Duties | Whatever licence you choose, and credit | Every component's terms, notices and source offers |

**Confirmed:** the repository contains exactly four images (screenshots of IGRUS's own interface with made-up data);
the application icon is drawn in code; no fonts or sounds are bundled. The interface uses Windows' own fonts by name
(Segoe UI, Bahnschrift), and the screenshots contain text rendered in them. **Likely** fine; Microsoft's terms for
screenshots were not checked.

## 3. Components, by what was confirmed

### Python packages (installed by `pip`): 10 direct, 42 in total
Versions are in `requirements.lock`. Licences below are what each installed package states about itself.

| Licence | Packages |
|---|---|
| MIT / MIT-0 | faster-whisper 1.2.1, ctranslate2 4.9.1, onnxruntime 1.32.0, kokoro-onnx 0.6.1 (its `LICENSE` file), sounddevice 0.5.6, openpyxl, python-docx, anyio, attrs, cffi, dlinfo, et-xmlfile, filelock, h11, pyyaml, truststore |
| BSD | numpy, psutil, pypdf, av 19.0.2 (the Python wrapper only), click, cloudpickle, colorama, fsspec, httpcore2, httpx2, idna, joblib, lxml, protobuf, pycparser |
| Apache-2.0 (or dual) | huggingface-hub, hf-xet, flatbuffers, packaging, tokenizers (classifier only) |
| LGPL-3.0, GPL-2.0 or GPL-3.0 (choice) | PySide6-Essentials 6.12.0, shiboken6 6.12.0 |
| GPL-3.0-or-later | **phonemizer 3.6.0** |
| MPL-2.0 and MIT | tqdm |
| PSF | typing-extensions |
| Package ships no licence file or licence field | espeakng-loader 0.2.4 (its repository page says MIT) |

Test-only tools (pytest, pluggy, iniconfig, Pygments, coverage 7.17.5 under Apache-2.0, pyflakes) are not needed to run IGRUS.
**Likely:** the permissive licences require copies to keep their notice. Most packages ship their licence file; four do not (ctranslate2, espeakng-loader, flatbuffers, tokenizers).

### Native code inside those packages (**Confirmed** by file listings)
| Inside | What | Terms |
|---|---|---|
| `ctranslate2` | `ctranslate2.dll`, **`cudnn64_9.dll` (NVIDIA)**, `libiomp5md.dll` (Intel OpenMP) | NVIDIA's: see below. Intel's: **not reviewed** |
| `sounddevice` | PortAudio, including ASIO builds | ASIO terms **not checked** |
| `espeakng-loader` | `espeak-ng.dll` | eSpeak NG is GPL-3.0-or-later (below); the loader's own label is MIT |
| `av` | FFmpeg libraries plus libx264, libx265, libvpx, libopus, libdav1d, libSvtAv1Enc, libvmaf, libvpl, libwebp | See next section |
| `numpy`, `onnxruntime`, PySide6 | OpenBLAS, Qt libraries and others | `onnxruntime` ships `ThirdPartyNotices.txt`; the others **not checked one by one** |

### FFmpeg, x264 and x265 (through `faster-whisper` → PyAV)
`faster-whisper` requires PyAV, and importing it loads the bundled FFmpeg. IGRUS gives faster-whisper audio already in
memory and does not decode media files, but the libraries are still loaded.

**Confirmed**
- The shipped `avcodec` library's own build string contains `--enable-version3`, `--enable-libx264`,
  `--enable-libx265` and other codecs, **no `--enable-gpl` flag**, and the text "LGPL version 3 or later".
- PyAV declares BSD-3-Clause for itself. Its README says: "Binary wheels are provided on PyPI for Linux, macOS, and
  Windows with FFmpeg bundled." It says nothing about the licence of the bundled FFmpeg.
- FFmpeg's legal page says: "FFmpeg is licensed under the GNU Lesser General Public License (LGPL) version 2.1 or
  later", "If those parts get used the GPL applies to all of FFmpeg", and its checklist says to compile "without
  "--enable-gpl"" and to "Make sure your program is not using any GPL libraries (notably libx264)."

**Unresolved:** how a build that includes libx264 and libx265 describes itself as LGPL; whether that is accurate for
this wheel. **Likely:** the PyAV wheel is **not cleared for redistribution** until that is answered. Publishing IGRUS's
source does not redistribute it.

### NVIDIA libraries
**Confirmed:** installed by `igrus.voice.download --best` from the Python package index: cuBLAS 12.9.2.10, cuDNN
9.28.1.4, NVRTC 12.9.86, each declared `LicenseRef-NVIDIA-Proprietary`. The licence files shipped with them say NVIDIA
grants "a non-exclusive, non-transferable license, without the right to sublicense", allows you to "Distribute those
portions of the SDK that are identified in this Agreement as distributable, as incorporated in object code format
into a software application that meets the distribution requirements", and requires that "the terms under which you
distribute your application must be consistent with the terms of this Agreement". `cudnn64_9.dll` also arrives
inside the `ctranslate2` package for every user.

**Likely:** users installing these on their own computer is different from IGRUS's author distributing them.
**Unresolved:** which parts count as "distributable", and whether combining them with GPL code in one process
(the listening process loads them next to PyAV's codecs) is acceptable if a bundle were ever distributed.

### eSpeak NG and phonemizer (Kokoro's pronunciation step)
**Confirmed:** eSpeak NG's README says "eSpeak NG Text-to-Speech is released under the GPL version 3 or later
license"; some Windows compatibility code is BSD-2-Clause, and the repository also carries Apache and Unicode-data
licence files. phonemizer's repository and package metadata say GPL-3.0 (or later). Both are loaded in the Kokoro
voice process.
**Unresolved:** how `espeakng-loader` (labelled MIT) ships the GPL `espeak-ng.dll`.

### Qt for Python (PySide6)
**Confirmed:** the installed wheels state `LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only`.
**Unresolved:** the obligations that apply if a bundle is distributed; the official page could not be read in full
in this check.

## 4. Models and voices (downloaded, never in the repository)
| Item | Confirmed terms | Open points |
|---|---|---|
| **Llama 3.1 8B** (Ollama model `llama3.1:8b`) | The Llama 3.1 Community License shipped with the installed model. If you "distribute or make available the Llama Materials (or any derivative works thereof), or a product or service ... that contains any of them" you must provide a copy of the agreement, "prominently display "Built with Llama"", and keep the notice "Llama 3.1 is licensed under the Llama 3.1 Community License, Copyright © Meta Platforms, Inc. All Rights Reserved." More than 700 million monthly active users requires a licence from Meta. Use must follow the Acceptable Use Policy. | IGRUS ships no Llama files. Whether pointing users to download it makes IGRUS a product that "contains" it is **unresolved**; the README carries the credit as a precaution |
| **Kokoro-82M** model and voices | Model card: "apache-2.0"; "Kokoro was trained exclusively on permissive/non-copyrighted audio data"; two CC BY sets were part of v1.0's training data (Koniwa `tnc`, CC BY 3.0; SIWIS, CC BY 4.0). `kokoro-onnx` README: "kokoro-onnx: MIT", "kokoro model: Apache 2.0". | The release page hosting `kokoro-v1.0.onnx` and `voices-v1.0.bin` declares **no licence** and says the ONNX file is converted from another repository. Credit the CC BY sets if the model is ever redistributed |
| Whisper `small.en` conversion (`Systran`) | Hub licence tag: MIT | The upstream OpenAI model card was not re-read |
| Whisper `large-v3-turbo` conversion | Hub licence tag: MIT. The repository IGRUS downloads (`mobiuslabsgmbh/faster-whisper-large-v3-turbo`) now resolves to **`dropbox-dash/faster-whisper-large-v3-turbo`**; IGRUS's pinned revision still exists and its `model.bin` SHA-256 matches `igrus/voice/checksums.json` | If the old name stops redirecting, `igrus.voice.download` would need the new name |
| Silero VAD (inside faster-whisper) | The `LICENSE` file in its repository: "MIT License, Copyright (c) 2020-present Silero Team". faster-whisper's own licence is MIT (file read) | The repository page also shows a badge whose alt text says CC BY-NC 4.0; the `LICENSE` file and the page text say MIT. The exact version bundled was not matched to a tag. **Likely** MIT |
| Ollama (the program) | MIT, "Copyright (c) Ollama" | |

The Piper voice and `piper-tts` were **removed** on 1 December 2026 over the voice's data licence. The local model card
only says "License: See URL", so the reasons were not re-verified here. Those old files may still sit on a developer's
disk; none is distributed.

## 5. Other programs and online services
Git, GitHub CLI and Python were not checked here. Windows speech and text recognition are part of Windows. Online
services used: Yahoo Finance (unofficial endpoint), Google News and Google results pages, YouTube pages, Wikipedia,
Open-Meteo and publishers' feeds. Their terms were **not reviewed**, and some restrict automated access.

## 6. Compatibility with the intended GPL-3.0-or-later (source publication only)
**Likely:** MIT, BSD, PSF, Apache-2.0 (with GPL-3.0, not 2.0), MPL-2.0, LGPL-3.0 and GPL-3.0-or-later components
are generally considered compatible with GPL-3.0; the Free Software Foundation's view is that code loading GPL
libraries in one process forms one work, which IGRUS does in the Kokoro process (phonemizer, eSpeak NG) and the
listening process (FFmpeg and its codecs). NVIDIA's proprietary libraries are **not** GPL-compatible.
**Unresolved:** all of this needs review by someone qualified, and none of it matters for source-only publication
unless you choose a licence that conflicts with how the project loads these libraries.

## 7. Decisions only the owner can make
1. **Licence.** For the initial public release the owner chose to publish without a licence (section 1 explains what
   that means). A licence can be added later; GPL-3.0-or-later is the stated intention, and a permissive licence is an
   alternative for the source alone. Neither has been reviewed.
2. **Ownership.** Confirm that no university, employer, course, internship or collaborator has rights in the project
   and that no code or text was copied from elsewhere.
3. **Anthropic terms.** Confirm which terms govern the account used to write the code.
4. **FFmpeg in PyAV and NVIDIA's libraries.** Only matter if you ever distribute an installer or bundle; until then,
   do not.
5. **Whether to keep the "Built with Llama" credit** and the Llama paragraph in the README.
