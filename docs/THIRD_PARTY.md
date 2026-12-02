# Third-party software, models and licensing

**Not legal advice; no lawyer has reviewed this.** Checked 1 December 2026 on the development computer.

## Status of this project's own licence
The intended licence for IGRUS's own source code is **GPL-3.0-or-later**. It has **not been applied**: there is
no `LICENSE` file yet, so nobody currently has permission to reuse the code.

## Publishing the source is not the same as distributing a program
| | Publishing this repository (the plan) | Distributing an installer or bundle (**not cleared**) |
|---|---|---|
| What is handed over | IGRUS's code, documents, three screenshots, a list of checksums | The above plus Python packages, native libraries and perhaps models |
| Third-party code or models included | None found | All of them |
| Who fetches the dependencies | Each user, from the original publishers | You |
| Duties | Your own licence; credits as a courtesy | GPL source for the combined work, LGPL duties for Qt, Llama and NVIDIA terms, notices for every component |
| Verdict | No conflict found with GPL-3.0-or-later | **Do not distribute one without legal advice** |

## Compatibility with GPL-3.0-or-later (source publication)
| Dependency licences present | Compatible with GPL-3.0 |
|---|---|
| MIT, MIT-0, BSD, PSF | Yes |
| Apache-2.0 | Yes (with version 3, not version 2) |
| MPL-2.0 (`tqdm`, with MIT) | Yes |
| LGPL-3.0 (Qt) | Yes |
| GPL-3.0-or-later (`phonemizer`, espeak-ng) | Yes |
| GPL-2.0-or-later (x264, x265) | Yes, under the "or later" option |
| Proprietary (NVIDIA libraries) | **No**: see below |

The Free Software Foundation's view is that code loading GPL libraries in the same process forms one work.
IGRUS does so in two places: the Kokoro voice process (`phonemizer`, espeak-ng) and the listening process
(FFmpeg with x264 and x265). Licensing IGRUS as GPL-3.0-or-later is consistent with that view.

## FFmpeg, x264 and x265
`faster-whisper` requires **PyAV** (`av` 19.0.2), and importing it loads PyAV. IGRUS gives faster-whisper
audio already in memory and does not decode media files, but the libraries are still loaded.

| Fact | Source |
|---|---|
| The PyAV wheel ships FFmpeg libraries together with `libx264` and `libx265` | Files in `av.libs` |
| That FFmpeg reports its licence as **"LGPL version 3 or later"** | `avutil_license()`, `avcodec_license()` |
| It was built with `--enable-version3 --enable-libx264 --enable-libx265` | `avcodec_configuration()` |
| x264 and x265 are **GPL-2.0-or-later** (commercial licences are sold separately) | Their source headers |
| FFmpeg's own documentation says GPL parts need `--enable-gpl` and make the build GPL | FFmpeg `LICENSE.md` |
| PyAV's wheel metadata gives BSD-3-Clause for PyAV and includes no licence text for the bundled libraries | Installed package |

**Conclusion: this PyAV build is NOT cleared for redistribution.** Its self-description (LGPL) does not match
the GPL codecs it ships with. Anyone redistributing it would need to establish the correct terms, provide source
and notices, and consider codec patents (H.264, HEVC), or replace it with a build without x264 and x265.
Publishing IGRUS's source does not redistribute it.

## NVIDIA libraries
| Component | Where it comes from | Terms |
|---|---|---|
| cuBLAS 12.9.2.10, cuDNN 9.28.1.4, NVRTC 12.9.86 | `igrus.voice.download --best`, from the Python package index | Declared `NVIDIA-Proprietary`; **terms not reviewed** |
| `cudnn64_9.dll` | **Inside the `ctranslate2` package**, installed for every user | NVIDIA's; **not reviewed** |

- Proprietary libraries cannot be part of a GPL-licensed bundle, and the listening process loads them together
  with GPL code. Users combining them on their own computer is different from you distributing the combination.
- As the author you could add a GPL "additional permission" to link with them. It would cover only IGRUS's own
  code, not x264, x265 or phonemizer. **Unresolved; ask before relying on it.**

## Python packages (installed by `pip`): 10 direct, 42 in total
| Licence | Packages |
|---|---|
| MIT / MIT-0 | faster-whisper, ctranslate2, onnxruntime, kokoro-onnx, sounddevice, openpyxl, python-docx, anyio, attrs, cffi, dlinfo, et-xmlfile, filelock, h11, pyyaml, truststore |
| BSD | numpy, psutil, pypdf, av (the Python wrapper only), click, cloudpickle, colorama, fsspec, httpcore2, httpx2, idna, joblib, lxml, protobuf, pycparser |
| Apache-2.0 (or dual) | huggingface-hub, hf-xet, tokenizers, flatbuffers, packaging |
| LGPL-3.0 or GPL | PySide6-Essentials, shiboken6 |
| GPL-3.0-or-later | **phonemizer** |
| MPL-2.0 and MIT | tqdm |
| PSF | typing-extensions |
| Not stated in the package | espeakng-loader (its repository says MIT; it ships **espeak-ng, GPL-3.0**) |

Versions are in `requirements.lock`. Test-only tools are not listed.

### Other native code inside those packages
| Inside | What | Status |
|---|---|---|
| `ctranslate2` | Intel OpenMP (`libiomp5md.dll`) | Vendor terms, **not reviewed** |
| `sounddevice` | PortAudio, including ASIO builds | PortAudio is MIT-style; ASIO terms **not checked** |
| `av.libs` | Other codecs and runtime libraries | **Not checked one by one** |
| `numpy`, `onnxruntime`, Qt | OpenBLAS and others | Notices **not checked one by one** |
| `faster-whisper` | Silero voice detector model | MIT |

## Models and voices (downloaded, never in the repository)
| Item | Licence or terms | Notes |
|---|---|---|
| **Llama 3.1 8B** (downloaded by Ollama) | **Llama 3.1 Community License** and Acceptable Use Policy, read from the installed copy | Separate from IGRUS's licence. Distributing it, or a product containing it, requires including the licence, showing "Built with Llama" and keeping its notice; over 700 million monthly users needs another licence. IGRUS ships no Llama files; the README credit is a precaution |
| Kokoro-82M model and voices | Apache-2.0 (model card and download source) | Some training audio is CC BY; credit it if you ever ship the model. The voices file has no separate licence; no publisher checksum |
| Whisper `small.en` conversion (`Systran`) | MIT as listed; OpenAI's original lists Apache-2.0 | |
| Whisper `large-v3-turbo` conversion (`mobiuslabsgmbh`) | MIT as listed | Third-party conversion |

The Piper voice and `piper-tts` were **removed** (1 December 2026): the voice's data folder said "All Rights
Reserved" and it was fine-tuned from data licensed for research only.

## Programs the user installs
Ollama (MIT, GitHub), GitHub CLI (MIT, GitHub), Git and Python (not checked here), Windows speech and text
recognition (part of Windows).

## Online services
Yahoo Finance (unofficial endpoint), Google News and Google results pages, YouTube pages, Wikipedia,
Open-Meteo and publishers' feeds. Their terms were **not reviewed**, and some restrict automated access.

## Still uncertain
1. The correct terms of the PyAV wheel's FFmpeg build.
2. NVIDIA's terms, and whether to add a linking permission.
3. Whether telling users to download Llama makes this a product "built on" it.
4. Intel OpenMP, ASIO and the remaining bundled native libraries.
5. Terms of the online services.
6. Copyright status of AI-generated code, and any college or employer claim on the project.
