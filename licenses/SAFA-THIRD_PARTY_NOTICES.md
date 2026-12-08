# Third-party notices

PhishGuard — Intelligent Email Security
© 2026 PhishGuard by Safa Al Amri. All rights reserved.

PhishGuard's original components are proprietary (see [LICENSE.md](LICENSE.md)). PhishGuard also uses the third-party components listed below, and **each one remains under its own licence**. Nothing in PhishGuard's licence changes or restricts the terms of these components.

**How this list was compiled.** Versions come from `Directory.Packages.props`, the restored dependency graph and the self-contained release output (`release/Windows-x64/PhishGuard/app`, built on 2026-11-25). For Python, they come from `ml-training/requirements.txt`. Licences come from each package's own metadata (the NuGet `.nuspec` and the Python `METADATA`) and from the licence files shipped in the repository. When a dependency is upgraded, update this file.

---

## 1. Overview

| Group | Distributed with the application? |
|---|---|
| Web assets and fonts: IBM Plex Sans, IBM Plex Sans Arabic, IBM Plex Mono, Lucide icons, Chart.js (section 2) | Yes, in `wwwroot/`; the PDF report fonts (IBM Plex Sans Arabic, Inter) are embedded in `PhishGuard.Infrastructure` |
| .NET and ASP.NET Core runtime (section 3) | Yes, in the self-contained release package |
| NuGet runtime libraries (sections 4–5) | Yes |
| Native libraries: ONNX Runtime, SQLite, QuestPDF native, Tesseract and Leptonica (OCR), Microsoft client libraries (section 6) | Yes |
| OCR language data: Tesseract `tessdata_fast` English, Arabic and orientation models (section 6) | Yes, in `tessdata/` |
| Test libraries (section 8) | No |
| Development and build tools, including FFmpeg, Node.js and Playwright (section 9) | No |
| Development guidance files (agent skills) `frontend-design` and `unslop` in `.claude/skills/` (section 9.1) | No. Source tree only; never loaded by the application |
| Python ML training tooling (section 10) | No |
| Training dataset (section 11) | **No.** Used for training only and never redistributed |

## 2. Web assets and fonts bundled in the application

| Component | Version | Licence | Location | Copyright |
|---|---|---|---|---|
| **IBM Plex Sans** (web font, woff2; Latin and Latin Extended subsets, weights 400, 500, 600) | `@fontsource/ibm-plex-sans` 5.3.0 | SIL Open Font License 1.1 | `src/PhishGuard.Web/wwwroot/fonts/ibm-plex/ibm-plex-sans-*.woff2`, licence `wwwroot/fonts/ibm-plex/LICENSE.txt` | Copyright © 2017 IBM Corp. with Reserved Font Name "Plex" |
| **IBM Plex Sans Arabic** (web font, woff2; Arabic subset, weights 400, 500, 600) | `@fontsource/ibm-plex-sans-arabic` 5.3.0 | SIL Open Font License 1.1 | `src/PhishGuard.Web/wwwroot/fonts/ibm-plex/ibm-plex-sans-arabic-*.woff2`, licence `wwwroot/fonts/ibm-plex/LICENSE.txt` | Copyright © 2017 IBM Corp. with Reserved Font Name "Plex" |
| **IBM Plex Mono** (web font, woff2; Latin and Latin Extended subsets, weights 400, 500) | `@fontsource/ibm-plex-mono` 5.3.0 | SIL Open Font License 1.1 | `src/PhishGuard.Web/wwwroot/fonts/ibm-plex/ibm-plex-mono-*.woff2`, licence `wwwroot/fonts/ibm-plex/LICENSE.txt` | Copyright © 2017 IBM Corp. with Reserved Font Name "Plex" |
| **IBM Plex Sans Arabic** (static TTF, embedded for PDF reports; Regular, Medium, SemiBold, Bold) | 1.101 (from the font's name table); from the google/fonts repository | SIL Open Font License 1.1 | `src/PhishGuard.Infrastructure/Reports/Fonts/IBMPlexSansArabic-*.ttf`, licence `Reports/Fonts/LICENSE-IBMPlexSansArabic.txt` | Copyright © 2017 IBM Corp. with Reserved Font Name "Plex" |
| **Inter** font (static TTF, embedded for PDF reports) | 4.001 (from the font's name table) | SIL Open Font License 1.1 | `src/PhishGuard.Infrastructure/Reports/Fonts/Inter-*.ttf`, licence `Reports/Fonts/LICENSE-Inter.txt` | Copyright (c) 2016 The Inter Project Authors |
| **Lucide** icons (SVG sprite) | lucide-static 0.460.0 | ISC License (portions MIT, from Feather) | `src/PhishGuard.Web/wwwroot/icons/sprite.svg`, licence `wwwroot/icons/LICENSE-lucide.txt` | Portions Copyright (c) Cole Bemis 2013-2022 (Feather, MIT). All other Copyright (c) Lucide Contributors 2022 |
| **Chart.js** | 4.4.7 | MIT | `src/PhishGuard.Web/wwwroot/lib/chartjs/chart.umd.min.js`, licence `wwwroot/lib/chartjs/LICENSE.md` | Copyright (c) 2014-2024 Chart.js Contributors |

The OFL requires the full licence text to travel with the font. It is reproduced in section 13.1 and also ships next to the font files. The HTML prototype carries its own copies of these licences in `prototype/assets/licenses/`.

The IBM Plex web fonts are the files published in the Fontsource packages named above, and the IBM Plex Sans Arabic TTFs are the files published in the google/fonts repository; PhishGuard does not modify them. The interface uses IBM Plex since the bilingual redesign (1.2.0); the former Inter web font was removed from `wwwroot/`. The Inter TTFs (https://github.com/rsms/inter) remain in the PDF font chain after IBM Plex Sans Arabic, for Cyrillic, Greek and extended Latin characters in analysed email content.

## 3. .NET runtime

| Component | Version | Licence | Copyright |
|---|---|---|---|
| Microsoft.NETCore.App runtime (win-x64) | 10.0.x (10.0.12 in the 2026-11-25 release build) | MIT | Copyright (c) .NET Foundation and Contributors |
| Microsoft.AspNetCore.App runtime (win-x64) | 10.0.x (10.0.12 in the 2026-11-25 release build) | MIT | Copyright (c) .NET Foundation and Contributors |

These runtimes are included only in the self-contained release package. The .NET runtime contains third-party code of its own, which is listed in its `THIRD-PARTY-NOTICES.TXT`: <https://github.com/dotnet/runtime/blob/main/THIRD-PARTY-NOTICES.TXT> and <https://github.com/dotnet/aspnetcore/blob/main/THIRD-PARTY-NOTICES.txt>.

## 4. NuGet packages referenced directly (runtime)

| Package | Version | Licence | Copyright / authors (from package metadata) |
|---|---|---|---|
| Microsoft.EntityFrameworkCore | 10.0.15 | MIT | © Microsoft Corporation |
| Microsoft.EntityFrameworkCore.Sqlite | 10.0.15 | MIT | © Microsoft Corporation |
| Microsoft.EntityFrameworkCore.SqlServer | 10.0.15 | MIT | © Microsoft Corporation |
| Microsoft.AspNetCore.Identity.EntityFrameworkCore | 10.0.15 | MIT | © Microsoft Corporation |
| Microsoft.ML.OnnxRuntime | 1.32.0 | MIT | Copyright (c) Microsoft Corporation |
| ClosedXML | 0.105.1 | MIT | Jan Havlíček, Francois Botha, Aleksei Pankratev, Manuel de Leon, Amir Ghezelbash |
| **QuestPDF** | 2026.9.2 | **QuestPDF Community License** (dual-licensed with paid Professional/Enterprise licences; see section 7) | Marcin Ziąbek, QuestPDF contributors |
| DnsClient | 1.8.0 | Apache-2.0 | Copyright (c) 2024 Michael Conrad |
| MailKit | 4.18.2 | MIT | .NET Foundation and Contributors (author Jeffrey Stedfast) |
| MimeKit | 4.18.2 | MIT | .NET Foundation and Contributors (author Jeffrey Stedfast). Parses `.eml` files and internet headers; also used by MailKit |
| MsgReader | 6.2.1 | MIT | (c)2013-2026 Kees van Spelde. Parses Outlook `.msg` files |
| TesseractOCR | 5.5.4 | Apache-2.0 | Copyright 2012-2021 Charles Weld, Copyright 2021-2027 Kees van Spelde. .NET wrapper and Windows native builds of Tesseract and Leptonica (section 6) |
| TesseractOCR.Languages.English / .Arabic / .Osd | 1.0.0 | Apache-2.0 | Tesseract OCR contributors. Packages of the `tessdata_fast` models `eng`, `ara` and `osd` |
| Serilog.AspNetCore | 10.0.0 | Apache-2.0 | Microsoft, Serilog Contributors |
| Serilog.Sinks.File | 7.0.0 | Apache-2.0 | Serilog Contributors |
| Serilog.Formatting.Compact | 3.0.0 | Apache-2.0 | Serilog Contributors |

## 5. Transitive runtime packages (present in the release output)

| Package | Version | Licence | Brought in by |
|---|---|---|---|
| Microsoft.EntityFrameworkCore.Abstractions / .Relational / .Sqlite.Core | 10.0.15 | MIT | EF Core |
| Microsoft.Data.Sqlite.Core | 10.0.15 | MIT | EF Core SQLite |
| SQLitePCLRaw.core / .bundle_e_sqlite3 / .provider.e_sqlite3 / .lib.e_sqlite3 | 2.1.13 | Apache-2.0 (Copyright 2014-2024 SourceGear, LLC) | EF Core SQLite |
| Microsoft.Data.SqlClient | 6.1.7 | MIT | EF Core SQL Server |
| Microsoft.Data.SqlClient.SNI.runtime | 6.0.3 | Microsoft Software License Terms (Microsoft.Data.SqlClient.SNI Library) | Microsoft.Data.SqlClient |
| Microsoft.SqlServer.Server | 1.0.0 | MIT | Microsoft.Data.SqlClient |
| Azure.Core | 1.50.0 | MIT | Microsoft.Data.SqlClient |
| Azure.Identity | 1.17.1 | MIT | Microsoft.Data.SqlClient |
| Microsoft.Identity.Client / .Broker | 4.84.2 | MIT | Azure.Identity |
| Microsoft.Identity.Client.Extensions.Msal | 4.78.0 | MIT | Azure.Identity |
| Microsoft.Identity.Client.NativeInterop (`msalruntime.dll`) | 0.20.6 | Microsoft Software License Terms | Microsoft.Identity.Client.Broker |
| Microsoft.IdentityModel.Abstractions | 8.14.0 | MIT | Microsoft.Identity.Client |
| Microsoft.IdentityModel.JsonWebTokens / .Logging / .Protocols / .Protocols.OpenIdConnect / .Tokens, System.IdentityModel.Tokens.Jwt | 7.7.1 | MIT | Microsoft.Data.SqlClient |
| System.ClientModel | 1.8.0 | MIT | Azure.Core |
| System.Memory.Data | 8.0.1 | MIT | Azure.Core |
| System.Configuration.ConfigurationManager | 9.0.11 | MIT | Microsoft.Data.SqlClient |
| System.Security.Cryptography.Pkcs | 10.0.14 | MIT | Microsoft.Data.SqlClient, MimeKit, MsgReader |
| System.Security.Cryptography.ProtectedData | 9.0.11 | MIT | Microsoft.Data.SqlClient |
| Microsoft.Bcl.AsyncInterfaces | 8.0.0 | MIT | Azure.Core |
| Microsoft.Extensions.DependencyModel | 10.0.15 | MIT | EF Core / Serilog |
| Microsoft.ML.OnnxRuntime.Managed | 1.32.0 | MIT | Microsoft.ML.OnnxRuntime |
| System.Numerics.Tensors | 9.0.0 | MIT | Microsoft.ML.OnnxRuntime.Managed |
| ClosedXML.Parser | 2.0.0 | MIT (Jan Havlíček) | ClosedXML |
| DocumentFormat.OpenXml / .Framework | 3.1.1 | MIT (© Microsoft Corporation) | ClosedXML |
| System.IO.Packaging | 8.0.1 | MIT | DocumentFormat.OpenXml |
| ExcelNumberFormat | 1.1.0 | MIT (ExcelNumberFormat developers) | ClosedXML |
| RBush.Signed | 4.0.0 | MIT (Copyright © 2017-2024 Turning Code, LLC (and others)) | ClosedXML |
| SixLabors.Fonts | 1.0.0 | Apache-2.0 (Copyright © Six Labors) | ClosedXML |
| BouncyCastle.Cryptography | 2.7.0 | MIT (Copyright © Legion of the Bouncy Castle Inc. 2000-2026) | MimeKit |
| **OpenMcdf** | 3.4.0 | **MPL-2.0** (Copyright © 2010-2026, Federico Blaseotto, Jeremy Powell). Used unmodified; source: <https://github.com/openmcdf/openmcdf> | MsgReader |
| **UTF.Unknown** (`UtfUnknown.dll`) | 2.8.0 | **MPL-1.1** (Julian Verdurmen, Rustam Sayfutdinov, Rudi Pettazzi, Shy Shalom). Used unmodified; source: <https://github.com/CharsetDetector/UTF-unknown> | MsgReader |
| RtfPipe | 2.0.7677.4303 | MIT (Eric Domke). The package metadata carries no licence field; the licence is taken from the project repository <https://github.com/erdomke/RtfPipe> | MsgReader |
| Microsoft.IO.RecyclableMemoryStream | 4.0.1 | MIT (© Microsoft Corporation) | MsgReader |
| Microsoft.Maui.Graphics | 10.0.120 | MIT (© Microsoft Corporation); its own third-party notices ship in `licenses/maui-graphics/` | MsgReader |
| Serilog | 4.3.0 | Apache-2.0 (Copyright © Serilog Contributors) | Serilog.AspNetCore |
| Serilog.Extensions.Hosting / .Extensions.Logging / .Settings.Configuration | 10.0.0 | Apache-2.0 | Serilog.AspNetCore |
| Serilog.Sinks.Console | 6.1.1 | Apache-2.0 | Serilog.AspNetCore |
| Serilog.Sinks.Debug | 3.0.0 | Apache-2.0 | Serilog.AspNetCore |

## 6. Native libraries in the release output

| File(s) | Component | Licence / notices |
|---|---|---|
| `onnxruntime.dll`, `onnxruntime_providers_shared.dll` | ONNX Runtime 1.32.0 | MIT, Copyright (c) Microsoft Corporation. ONNX Runtime includes further third-party code, listed in `ThirdPartyNotices.txt` inside the `Microsoft.ML.OnnxRuntime` 1.32.0 NuGet package and at <https://github.com/microsoft/onnxruntime/blob/main/ThirdPartyNotices.txt> |
| `e_sqlite3.dll` | SQLite, built by SQLitePCLRaw 2.1.13 | SQLite is in the public domain (<https://sqlite.org/copyright.html>). The SQLitePCLRaw packaging is Apache-2.0 |
| `questpdf_skia.dll`, `questpdf_qpdf.dll`, `questpdf_fonts_lato.br` | QuestPDF native engine and the bundled Lato font | Covered by the QuestPDF licence (section 7). QuestPDF ships notices for its native dependencies in the NuGet package folder `ExternalDependencyLicenses/`: Skia (BSD-3-Clause), qpdf (Apache-2.0), HarfBuzz ("Old MIT"), FreeType (FreeType Project License), libpng, libjpeg-turbo, libwebp (BSD), zlib, Expat (MIT), libgrapheme (ISC), Wuffs (Apache-2.0), Emscripten SDK, ninja-build (Apache-2.0) and the Lato font (SIL OFL 1.1, Copyright (c) 2010-2019 Łukasz Dziedzic, Reserved Font Name "Lato") |
| `msalruntime.dll` | Microsoft Identity Client native interop 0.20.6 | Microsoft Software License Terms (in the package's `LICENSE` file) |
| `Microsoft.Data.SqlClient.SNI.dll` | SQL Server network interface 6.0.3 | Microsoft Software License Terms (in the package's `LICENSE.txt`) |
| `msquic.dll`, `aspnetcorev2_inprocess.dll`, `createdump.exe` | Parts of the .NET and ASP.NET Core runtime | MIT (section 3) |
| `tesseract55.dll` | Tesseract OCR engine 5.5, Windows build from the TesseractOCR 5.5.4 package | Apache-2.0 (Tesseract contributors). Licence text in `licenses/tesseract/tesseract.txt` |
| `leptonica-1.87.0.dll` | Leptonica image library 1.87.0, from the TesseractOCR 5.5.4 package | Leptonica licence (BSD-2-Clause style), Copyright (C) 2001-2020 Leptonica. Licence text in `licenses/tesseract/leptonica.txt` |
| `tessdata/eng.traineddata`, `tessdata/ara.traineddata`, `tessdata/osd.traineddata` | Tesseract `tessdata_fast` models, from the TesseractOCR.Languages packages 1.0.0 | Apache-2.0 (Tesseract OCR contributors, <https://github.com/tesseract-ocr/tessdata_fast>). Licence text in `licenses/third-party/tessdata_fast-Apache-2.0.txt` |

The Tesseract and Leptonica libraries, like ONNX Runtime, need the Microsoft Visual C++ Redistributable (x64) on the computer. The redistributable is **not** included in the PhishGuard package; Setup.bat and `scripts\doctor.ps1` check for it.

The TesseractOCR package also contains the Tesseract command-line program (`tesseract.exe`). PhishGuard does not use it, and the build leaves it out of the application folder.

> **Full notice files in the release:** several of these licences (for example BSD-3-Clause, the FreeType licence and the Leptonica licence) require their notices to accompany binary redistributions. `scripts/build-release.ps1` therefore copies the full notice files from the exact NuGet package versions used by the build into the `licenses/` folder of the Windows package: `licenses/onnxruntime/` (`ThirdPartyNotices.txt`, `LICENSE.txt`), `licenses/questpdf/` (`LICENSE.md` and `ExternalDependencyLicenses/`), `licenses/msalruntime/LICENSE.txt`, `licenses/sqlclient-sni/LICENSE.txt`, `licenses/tesseract/` (`tesseract.txt`, `leptonica.txt`) and `licenses/maui-graphics/` (`LICENSE.txt`, `THIRD-PARTY-NOTICES.txt`). It also copies the repository folder `licenses/third-party/`, which holds licence texts taken from the upstream projects for packages that do not ship one: MsgReader, RtfPipe and Microsoft.IO.RecyclableMemoryStream (MIT), MimeKit (MIT), OpenMcdf (MPL-2.0), UTF.Unknown (MPL-1.1, SPDX text, because the UTF-unknown repository has no licence file) and `tessdata_fast` (Apache-2.0). The build fails if any of them is missing. Keep this folder when you redistribute the application.
>
> **MPL source availability:** OpenMcdf (MPL-2.0) and UTF.Unknown (MPL-1.1) are distributed in executable form only and have not been modified. Their source code is available from the repositories named in section 5, at the versions listed there.

## 7. QuestPDF licence conditions

QuestPDF 2026.9.2 is dual-licensed. PhishGuard selects the **Community License** in code (`QuestPDF.Settings.License = LicenseType.Community` in `PdfReportGenerator.cs`). Under the licence text shipped with the package (License Selection Guide version 3.0, effective 6 July 2026), the Community License is free for the following:

- individuals, for personal and commercial projects, when their annual gross revenue is below the small-business threshold;
- learning and evaluation;
- qualifying charitable organisations, academic institutions (publicly funded or non-profit) and open-source projects;
- organisations with **annual gross revenue under USD 1,000,000**, measured on a consolidated basis.

Public-sector entities and publicly traded companies are **not** eligible, whatever their revenue. An organisation that does not qualify must buy a paid licence before production use. There is a 90-day transition period after eligibility is lost. The binding licence text is the `LICENSE.md` file in the QuestPDF 2026.9.2 NuGet package. QuestPDF's plain-language overview is at <https://www.questpdf.com/pricing>. **The operator of PhishGuard must confirm eligibility before commercial use.**

## 8. Test-only packages (not distributed)

| Package | Version | Licence |
|---|---|---|
| Microsoft.NET.Test.Sdk | 18.12.0 | MIT |
| xunit.v3 (with xunit.v3.assert, .common, .core.mtp-v2, .extensibility.core, .mtp-v2, .runner.common, .runner.inproc.console) | 4.0.3 | Apache-2.0 (Copyright (C) .NET Foundation) |
| xunit.analyzers | 2.3.0 | Apache-2.0 |
| xunit.runner.visualstudio | 4.0.1 | Apache-2.0 |
| Microsoft.AspNetCore.Mvc.Testing / Microsoft.AspNetCore.TestHost | 10.0.15 | MIT |
| **Microsoft.Playwright** | 1.65.1 | MIT (© Microsoft Corporation). It drives the locally installed Chrome or Edge. Browsers are not bundled with PhishGuard |
| MsgKit | 3.0.6 | MIT ((C) 2015-2026 Magic-Sessions, author Kees van Spelde). Writes the synthetic `.msg` test fixtures (`tests/fixtures/email-import/msg/`) |
| Microsoft.Testing.Platform and extensions, Microsoft.TestPlatform.*, Microsoft.CodeCoverage, Microsoft.ApplicationInsights (test-platform telemetry dependency) | 2.5.2 / 18.12.0 / 2.23.0 | MIT |

## 9. Development and build tools (not distributed)

| Tool | Version | Licence | Use |
|---|---|---|---|
| dotnet-ef (local tool) | 10.0.15 | MIT | Creating EF Core migrations |
| Microsoft.EntityFrameworkCore.Design (with Microsoft.CodeAnalysis.* 5.0.0, Microsoft.Build.Framework 18.0.2, Microsoft.VisualStudio.SolutionPersistence 1.0.52, Mono.TextTemplating 3.0.0, Humanizer.Core 2.14.1, Newtonsoft.Json 13.0.4, System.CodeDom 6.0.0, System.Composition.* 9.0.0) | 10.0.15 | MIT | Design-time migration support (`PrivateAssets=all`; not in the release output) |
| .NET SDK | 10.0.100 or later 10.0 feature band | MIT (source); Microsoft .NET Library licence for Microsoft's binary installers | Build |
| Node.js and `lucide-static` | lucide-static 0.460.0 | Node.js: MIT; lucide-static: ISC | Only to regenerate the icon sprite (`scripts/tools/build-icon-sprite.mjs`) |
| **FFmpeg** | Whatever version the developer installs | LGPL-2.1-or-later or GPL, depending on the build | Used **only as an external build tool** by `scripts/render-video.ps1` to render product videos. It is **not** distributed with PhishGuard, and PhishGuard does not link to it. Rendered videos are PhishGuard media |
| Playwright browser automation (.NET, `Microsoft.Playwright`) | 1.65.1 | MIT | End-to-end tests and screenshot capture (section 8) |
| `playwright-core` (npm) | 1.65.1 | Apache-2.0 | Video scene capture in `media/scripts/` (Node.js 20 or later), and rendering of the synthetic screenshot test fixtures (`tests/fixtures/email-import/generator/`). Not distributed with the application |

### 9.1 Development guidance files (agent skills, not distributed)

Two third-party skill files are kept in the source tree as design-review guidance for development. They are documents, not code: the application never loads them, and they are not part of the Windows application package. Each folder keeps the original licence file and a `NOTICE.md` with the source, retrieval date and file hashes. The files are unchanged copies.

| Component | Source | Retrieved | Licence | Location | Attribution |
|---|---|---|---|---|---|
| **frontend-design** skill (`SKILL.md`) | <https://github.com/anthropics/skills/tree/main/skills/frontend-design> | 2026-11-25 | Apache License 2.0 | `.claude/skills/frontend-design/` (licence `LICENSE.txt`) | Anthropic |
| **unslop** skill (`SKILL.md` and `references/effects.md`, `refs.md`, `rtl.md`, `signs.md`, `tokens.md`, `visuals.md`) | <https://github.com/heydamir/unslop> (`skills/unslop`), git tree `620163eedb3529d9cd23a3994ed8d287d06f760d` | 2026-11-25 | Creative Commons Attribution 4.0 International (CC BY 4.0) | `.claude/skills/unslop/` (licence `LICENSE`) | unslop by Damir Sokolovsky (@heydamir), CC BY 4.0 |

The unslop reference images, scripts, examples and tests were not copied. PhishGuard's own adaptation of the unslop checklist is `docs/design/ANTI_AI_SLOP_RULES.md` and, for right-to-left rules, `docs/design/RTL_LTR_GUIDELINES.md`; both credit the source as CC BY 4.0 requires. Note: `scripts/package-release.ps1` currently excludes `.claude/` folders from every package, so these files are present in the repository but not in the generated source-code package.

## 10. Machine-learning training tooling (Python, not distributed)

These packages are used only in `ml-training/` to train, export and validate the model. The application never runs Python. Licences are taken from each package's installed metadata.

| Package | Version | Licence |
|---|---|---|
| scikit-learn | 1.9.1 | BSD-3-Clause |
| numpy | 2.4.6 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| scipy | 1.17.1 | BSD-3-Clause |
| pandas | 3.1.1 | BSD-3-Clause |
| joblib | 1.6.0 | BSD-3-Clause |
| threadpoolctl | 3.8.0 | BSD-3-Clause |
| cloudpickle | 3.1.3 | BSD-3-Clause |
| onnx | 1.23.2 | Apache-2.0 |
| onnxruntime | 1.32.0 | MIT |
| skl2onnx | 1.20.0 | Apache-2.0 |
| protobuf | 7.36.2 | BSD-3-Clause |
| flatbuffers | 25.12.19 | Apache-2.0 |
| ml_dtypes | 0.7.0 | Apache-2.0 |
| narwhals | 2.29.0 | MIT |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause |
| python-dateutil | 4.0.0 | BSD-3-Clause |
| typing_extensions | 4.16.0 | PSF-2.0 |
| tzdata | 2026.6 | Apache-2.0 |
| Python | 3.11 (tested with 3.11.9) | PSF License |

## 11. Training dataset

| Item | Value |
|---|---|
| Dataset | `zefang-liu/phishing-email-dataset` (`Phishing_Email.csv`) on Hugging Face, which states it is a copy of the Kaggle dataset `subhajournal/phishingemails` |
| Declared licence | **LGPL-3.0** |
| Use | **Training only.** The dataset is **not** included in the repository, the application or the release package. It is downloaded into the gitignored `ml-training/data/` folder |
| Derived artefacts that do ship | `src/PhishGuard.MachineLearning/Models/phishguard-rf.onnx` (trained weights) and `phishguard-tfidf.json` (20,000 vocabulary n-grams taken from the dataset, some of them personal names from the source corpora) |
| Status | **Needs legal review.** It is an open question whether the weights and the vocabulary are derivative works of the dataset, and what LGPL-3.0 or the upstream corpora's terms would then require for commercial distribution. See `ml-training/documentation/MODEL_CARD.md` section 7 |

## 12. Original artwork

The PhishGuard logo files and the mascot, the PhishGuard Guardian (`src/PhishGuard.Web/Views/Shared/_MascotSvg.cshtml`, its exports in `src/PhishGuard.Web/wwwroot/img/mascot/`, `mascot.svg`, `mascot-thinking.svg` and `media/brand/mascot/`; rules in `docs/design/MASCOT_GUIDELINES.md`), were drawn for this product. They are not third-party components. The Guardian refines the robot mascot of versions 1.0 and 1.1 (`legacy/mascot-robot-1.0.svg`), a new drawing **inspired by the mascot of the original graduation project**; ownership of that original artwork must therefore be confirmed before the Guardian, the robot or the product videos are used commercially (see [TASKS.md](TASKS.md) 2.3). A falcon drawn during 1.2 development and replaced by the Guardian is kept for reference in `legacy/mascot-falcon-1.2-draft.svg`; it is not based on other artwork and is not used in the product.

## 13. Licence texts

### 13.1 SIL Open Font License 1.1 (Inter, IBM Plex)

This text is copied from `src/PhishGuard.Web/wwwroot/fonts/inter/LICENSE.txt`. The IBM Plex fonts (IBM Plex Sans, IBM Plex Sans Arabic, IBM Plex Mono) are under the same SIL Open Font License 1.1 with the notice `Copyright © 2017 IBM Corp. with Reserved Font Name "Plex"`; their complete licence files are `src/PhishGuard.Web/wwwroot/fonts/ibm-plex/LICENSE.txt` and `src/PhishGuard.Infrastructure/Reports/Fonts/LICENSE-IBMPlexSansArabic.txt`.

```text
Copyright (c) 2016 The Inter Project Authors (https://github.com/rsms/inter)

This Font Software is licensed under the SIL Open Font License, Version 1.1.
This license is copied below, and is also available with a FAQ at:
http://scripts.sil.org/OFL

-----------------------------------------------------------
SIL OPEN FONT LICENSE Version 1.1 - 26 February 2007
-----------------------------------------------------------

PREAMBLE
The goals of the Open Font License (OFL) are to stimulate worldwide
development of collaborative font projects, to support the font creation
efforts of academic and linguistic communities, and to provide a free and
open framework in which fonts may be shared and improved in partnership
with others.

The OFL allows the licensed fonts to be used, studied, modified and
redistributed freely as long as they are not sold by themselves. The
fonts, including any derivative works, can be bundled, embedded,
redistributed and/or sold with any software provided that any reserved
names are not used by derivative works. The fonts and derivatives,
however, cannot be released under any other type of license. The
requirement for fonts to remain under this license does not apply
to any document created using the fonts or their derivatives.

DEFINITIONS
"Font Software" refers to the set of files released by the Copyright
Holder(s) under this license and clearly marked as such. This may
include source files, build scripts and documentation.

"Reserved Font Name" refers to any names specified as such after the
copyright statement(s).

"Original Version" refers to the collection of Font Software components as
distributed by the Copyright Holder(s).

"Modified Version" refers to any derivative made by adding to, deleting,
or substituting -- in part or in whole -- any of the components of the
Original Version, by changing formats or by porting the Font Software to a
new environment.

"Author" refers to any designer, engineer, programmer, technical
writer or other person who contributed to the Font Software.

PERMISSION AND CONDITIONS
Permission is hereby granted, free of charge, to any person obtaining
a copy of the Font Software, to use, study, copy, merge, embed, modify,
redistribute, and sell modified and unmodified copies of the Font
Software, subject to the following conditions:

1) Neither the Font Software nor any of its individual components,
in Original or Modified Versions, may be sold by itself.

2) Original or Modified Versions of the Font Software may be bundled,
redistributed and/or sold with any software, provided that each copy
contains the above copyright notice and this license. These can be
included either as stand-alone text files, human-readable headers or
in the appropriate machine-readable metadata fields within text or
binary files as long as those fields can be easily viewed by the user.

3) No Modified Version of the Font Software may use the Reserved Font
Name(s) unless explicit written permission is granted by the corresponding
Copyright Holder. This restriction only applies to the primary font name as
presented to the users.

4) The name(s) of the Copyright Holder(s) or the Author(s) of the Font
Software shall not be used to promote, endorse or advertise any
Modified Version, except to acknowledge the contribution(s) of the
Copyright Holder(s) and the Author(s) or with their explicit written
permission.

5) The Font Software, modified or unmodified, in part or in whole,
must be distributed entirely under this license, and must not be
distributed under any other license. The requirement for fonts to
remain under this license does not apply to any document created
using the Font Software.

TERMINATION
This license becomes null and void if any of the above conditions are
not met.

DISCLAIMER
THE FONT SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,
EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO ANY WARRANTIES OF
MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT
OF COPYRIGHT, PATENT, TRADEMARK, OR OTHER RIGHT. IN NO EVENT SHALL THE
COPYRIGHT HOLDER BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY,
INCLUDING ANY GENERAL, SPECIAL, INDIRECT, INCIDENTAL, OR CONSEQUENTIAL
DAMAGES, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING
FROM, OUT OF THE USE OR INABILITY TO USE THE FONT SOFTWARE OR FROM
OTHER DEALINGS IN THE FONT SOFTWARE.

```

### 13.2 ISC License (Lucide)

This text is copied from `src/PhishGuard.Web/wwwroot/icons/LICENSE-lucide.txt`. The portions of Lucide that come from Feather are under the MIT License (section 13.3).

```text
ISC License

Copyright (c) for portions of Lucide are held by Cole Bemis 2013-2022 as part of Feather (MIT). All other copyright (c) for Lucide are held by Lucide Contributors 2022.

Permission to use, copy, modify, and/or distribute this software for any
purpose with or without fee is hereby granted, provided that the above
copyright notice and this permission notice appear in all copies.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES
WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF
MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR
ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES
WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN
ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF
OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE.

```

### 13.3 MIT License

The following components are licensed under the MIT License. Their copyright notices are:

- Chart.js: Copyright (c) 2014-2024 Chart.js Contributors
- Feather (portions of Lucide): Copyright (c) 2013-2022 Cole Bemis
- .NET runtime, ASP.NET Core, Entity Framework Core, Microsoft.Data.Sqlite, ASP.NET Core Identity: Copyright (c) .NET Foundation and Contributors / © Microsoft Corporation
- ONNX Runtime (Microsoft.ML.OnnxRuntime, Microsoft.ML.OnnxRuntime.Managed): Copyright (c) Microsoft Corporation
- Microsoft.Data.SqlClient, Microsoft.SqlServer.Server, Azure.Core, Azure.Identity, Microsoft.Identity.Client (and .Broker, .Extensions.Msal), Microsoft.IdentityModel.*, System.IdentityModel.Tokens.Jwt, System.ClientModel, System.Memory.Data, DocumentFormat.OpenXml, System.IO.Packaging, System.Numerics.Tensors, System.Configuration.ConfigurationManager, System.Security.Cryptography.Pkcs, System.Security.Cryptography.ProtectedData, Microsoft.Bcl.AsyncInterfaces, Microsoft.Extensions.DependencyModel: © Microsoft Corporation
- ClosedXML: ClosedXML authors (Jan Havlíček, Francois Botha, Aleksei Pankratev, Manuel de Leon, Amir Ghezelbash)
- ClosedXML.Parser: Jan Havlíček
- ExcelNumberFormat: ExcelNumberFormat developers
- RBush.Signed: Copyright © 2017-2024 Turning Code, LLC (and others)
- MailKit and MimeKit: .NET Foundation and Contributors
- BouncyCastle.Cryptography: Copyright © Legion of the Bouncy Castle Inc. 2000-2026

This text is copied from `src/PhishGuard.Web/wwwroot/lib/chartjs/LICENSE.md`, with the copyright line replaced by the list above.

```text
The MIT License (MIT)

Copyright (c) <year> <copyright holders listed above>

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

```

### 13.4 Apache License 2.0

Used by DnsClient, Serilog and its packages, SQLitePCLRaw, SixLabors.Fonts, and (for tests only) xUnit. None of these NuGet packages contains a NOTICE file. This text is copied from the Apache-2.0 licence file that ships with QuestPDF (`ExternalDependencyLicenses/qpdf.txt` in the QuestPDF 2026.9.2 NuGet package). The appendix is omitted.

```text

                                 Apache License
                           Version 2.0, January 2004
                        http://www.apache.org/licenses/

   TERMS AND CONDITIONS FOR USE, REPRODUCTION, AND DISTRIBUTION

   1. Definitions.

      "License" shall mean the terms and conditions for use, reproduction,
      and distribution as defined by Sections 1 through 9 of this document.

      "Licensor" shall mean the copyright owner or entity authorized by
      the copyright owner that is granting the License.

      "Legal Entity" shall mean the union of the acting entity and all
      other entities that control, are controlled by, or are under common
      control with that entity. For the purposes of this definition,
      "control" means (i) the power, direct or indirect, to cause the
      direction or management of such entity, whether by contract or
      otherwise, or (ii) ownership of fifty percent (50%) or more of the
      outstanding shares, or (iii) beneficial ownership of such entity.

      "You" (or "Your") shall mean an individual or Legal Entity
      exercising permissions granted by this License.

      "Source" form shall mean the preferred form for making modifications,
      including but not limited to software source code, documentation
      source, and configuration files.

      "Object" form shall mean any form resulting from mechanical
      transformation or translation of a Source form, including but
      not limited to compiled object code, generated documentation,
      and conversions to other media types.

      "Work" shall mean the work of authorship, whether in Source or
      Object form, made available under the License, as indicated by a
      copyright notice that is included in or attached to the work
      (an example is provided in the Appendix below).

      "Derivative Works" shall mean any work, whether in Source or Object
      form, that is based on (or derived from) the Work and for which the
      editorial revisions, annotations, elaborations, or other modifications
      represent, as a whole, an original work of authorship. For the purposes
      of this License, Derivative Works shall not include works that remain
      separable from, or merely link (or bind by name) to the interfaces of,
      the Work and Derivative Works thereof.

      "Contribution" shall mean any work of authorship, including
      the original version of the Work and any modifications or additions
      to that Work or Derivative Works thereof, that is intentionally
      submitted to Licensor for inclusion in the Work by the copyright owner
      or by an individual or Legal Entity authorized to submit on behalf of
      the copyright owner. For the purposes of this definition, "submitted"
      means any form of electronic, verbal, or written communication sent
      to the Licensor or its representatives, including but not limited to
      communication on electronic mailing lists, source code control systems,
      and issue tracking systems that are managed by, or on behalf of, the
      Licensor for the purpose of discussing and improving the Work, but
      excluding communication that is conspicuously marked or otherwise
      designated in writing by the copyright owner as "Not a Contribution."

      "Contributor" shall mean Licensor and any individual or Legal Entity
      on behalf of whom a Contribution has been received by Licensor and
      subsequently incorporated within the Work.

   2. Grant of Copyright License. Subject to the terms and conditions of
      this License, each Contributor hereby grants to You a perpetual,
      worldwide, non-exclusive, no-charge, royalty-free, irrevocable
      copyright license to reproduce, prepare Derivative Works of,
      publicly display, publicly perform, sublicense, and distribute the
      Work and such Derivative Works in Source or Object form.

   3. Grant of Patent License. Subject to the terms and conditions of
      this License, each Contributor hereby grants to You a perpetual,
      worldwide, non-exclusive, no-charge, royalty-free, irrevocable
      (except as stated in this section) patent license to make, have made,
      use, offer to sell, sell, import, and otherwise transfer the Work,
      where such license applies only to those patent claims licensable
      by such Contributor that are necessarily infringed by their
      Contribution(s) alone or by combination of their Contribution(s)
      with the Work to which such Contribution(s) was submitted. If You
      institute patent litigation against any entity (including a
      cross-claim or counterclaim in a lawsuit) alleging that the Work
      or a Contribution incorporated within the Work constitutes direct
      or contributory patent infringement, then any patent licenses
      granted to You under this License for that Work shall terminate
      as of the date such litigation is filed.

   4. Redistribution. You may reproduce and distribute copies of the
      Work or Derivative Works thereof in any medium, with or without
      modifications, and in Source or Object form, provided that You
      meet the following conditions:

      (a) You must give any other recipients of the Work or
          Derivative Works a copy of this License; and

      (b) You must cause any modified files to carry prominent notices
          stating that You changed the files; and

      (c) You must retain, in the Source form of any Derivative Works
          that You distribute, all copyright, patent, trademark, and
          attribution notices from the Source form of the Work,
          excluding those notices that do not pertain to any part of
          the Derivative Works; and

      (d) If the Work includes a "NOTICE" text file as part of its
          distribution, then any Derivative Works that You distribute must
          include a readable copy of the attribution notices contained
          within such NOTICE file, excluding those notices that do not
          pertain to any part of the Derivative Works, in at least one
          of the following places: within a NOTICE text file distributed
          as part of the Derivative Works; within the Source form or
          documentation, if provided along with the Derivative Works; or,
          within a display generated by the Derivative Works, if and
          wherever such third-party notices normally appear. The contents
          of the NOTICE file are for informational purposes only and
          do not modify the License. You may add Your own attribution
          notices within Derivative Works that You distribute, alongside
          or as an addendum to the NOTICE text from the Work, provided
          that such additional attribution notices cannot be construed
          as modifying the License.

      You may add Your own copyright statement to Your modifications and
      may provide additional or different license terms and conditions
      for use, reproduction, or distribution of Your modifications, or
      for any such Derivative Works as a whole, provided Your use,
      reproduction, and distribution of the Work otherwise complies with
      the conditions stated in this License.

   5. Submission of Contributions. Unless You explicitly state otherwise,
      any Contribution intentionally submitted for inclusion in the Work
      by You to the Licensor shall be under the terms and conditions of
      this License, without any additional terms or conditions.
      Notwithstanding the above, nothing herein shall supersede or modify
      the terms of any separate license agreement you may have executed
      with Licensor regarding such Contributions.

   6. Trademarks. This License does not grant permission to use the trade
      names, trademarks, service marks, or product names of the Licensor,
      except as required for reasonable and customary use in describing the
      origin of the Work and reproducing the content of the NOTICE file.

   7. Disclaimer of Warranty. Unless required by applicable law or
      agreed to in writing, Licensor provides the Work (and each
      Contributor provides its Contributions) on an "AS IS" BASIS,
      WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or
      implied, including, without limitation, any warranties or conditions
      of TITLE, NON-INFRINGEMENT, MERCHANTABILITY, or FITNESS FOR A
      PARTICULAR PURPOSE. You are solely responsible for determining the
      appropriateness of using or redistributing the Work and assume any
      risks associated with Your exercise of permissions under this License.

   8. Limitation of Liability. In no event and under no legal theory,
      whether in tort (including negligence), contract, or otherwise,
      unless required by applicable law (such as deliberate and grossly
      negligent acts) or agreed to in writing, shall any Contributor be
      liable to You for damages, including any direct, indirect, special,
      incidental, or consequential damages of any character arising as a
      result of this License or out of the use or inability to use the
      Work (including but not limited to damages for loss of goodwill,
      work stoppage, computer failure or malfunction, or any and all
      other commercial damages or losses), even if such Contributor
      has been advised of the possibility of such damages.

   9. Accepting Warranty or Additional Liability. While redistributing
      the Work or Derivative Works thereof, You may choose to offer,
      and charge a fee for, acceptance of support, warranty, indemnity,
      or other liability obligations and/or rights consistent with this
      License. However, in accepting such obligations, You may act only
      on Your own behalf and on Your sole responsibility, not on behalf
      of any other Contributor, and only if You agree to indemnify,
      defend, and hold each Contributor harmless for any liability
      incurred by, or claims asserted against, such Contributor by reason
      of your accepting any such warranty or additional liability.

   END OF TERMS AND CONDITIONS
```

### 13.5 Other licences (referenced)

| Licence | Applies to | Where the full text is |
|---|---|---|
| QuestPDF Community License | QuestPDF 2026.9.2 (section 7) | `LICENSE.md` in the QuestPDF NuGet package |
| Microsoft Software License Terms | Microsoft.Data.SqlClient.SNI.runtime 6.0.3, Microsoft.Identity.Client.NativeInterop 0.20.6 | `LICENSE.txt` / `LICENSE` in the respective NuGet packages |
| BSD-3-Clause, FreeType Project License, zlib, libpng, ISC, "Old MIT" and others | Native dependencies of QuestPDF (section 6) | `ExternalDependencyLicenses/` in the QuestPDF NuGet package |
| ONNX Runtime third-party notices | Code included in ONNX Runtime | `ThirdPartyNotices.txt` in the Microsoft.ML.OnnxRuntime NuGet package |
| .NET third-party notices | Code included in the .NET runtime | <https://github.com/dotnet/runtime/blob/main/THIRD-PARTY-NOTICES.TXT> |
| SQLite | `e_sqlite3.dll` | Public domain: <https://sqlite.org/copyright.html> |
| Mozilla Public License 2.0 | OpenMcdf 3.4.0 | `licenses/third-party/OpenMcdf-MPL-2.0.txt`; <https://www.mozilla.org/MPL/2.0/> |
| Mozilla Public License 1.1 | UTF.Unknown 2.8.0 | `licenses/third-party/MPL-1.1.txt`; <https://www.mozilla.org/MPL/1.1/> |
| Leptonica licence | `leptonica-1.87.0.dll` | `licenses/tesseract/leptonica.txt` in the Windows package (from the TesseractOCR 5.5.4 NuGet package) |
| Apache License 2.0 (Tesseract, `tessdata_fast`) | `tesseract55.dll`, `tessdata/*.traineddata` | Section 13.4; `licenses/tesseract/tesseract.txt` and `licenses/third-party/tessdata_fast-Apache-2.0.txt` |
| LGPL-3.0 | Training dataset (not distributed) | <https://www.gnu.org/licenses/lgpl-3.0.html> |
| Apache License 2.0 (frontend-design skill) | `.claude/skills/frontend-design/SKILL.md` (section 9.1, not distributed) | Section 13.4; `.claude/skills/frontend-design/LICENSE.txt` |
| Creative Commons Attribution 4.0 International (CC BY 4.0) | unslop skill by Damir Sokolovsky (@heydamir), `.claude/skills/unslop/` (section 9.1, not distributed), and the adapted rules in `docs/design/ANTI_AI_SLOP_RULES.md` and `docs/design/RTL_LTR_GUIDELINES.md` | `.claude/skills/unslop/LICENSE`; <https://creativecommons.org/licenses/by/4.0/legalcode> |
