# Third-Party Licenses & Notices

TradeBot0 redistributes or links against the open-source libraries and fonts listed below. All icons, pictures, and visual effects in TradeBot0 are original project assets.

---

## 1. Bundled Fonts

### Instrument Sans (`instrument-sans.woff2` on Windows, `instrument_sans.ttf` on Android)
- Copyright 2022 The Instrument Sans Project Authors (`https://github.com/Instrument/instrument-sans`)
- License: **SIL Open Font License 1.1** (full text below)

#### SIL OPEN FONT LICENSE Version 1.1 - 26 February 2007

PREAMBLE
The goals of the Open Font License (OFL) are to stimulate worldwide development of collaborative font projects, to support the font creation efforts of academic and linguistic communities, and to provide a free and open framework in which fonts may be shared and improved in partnership with others.

The OFL allows the licensed fonts to be used, studied, modified and redistributed freely as long as they are not sold by themselves. The fonts, including any derivative works, can be bundled, embedded, redistributed and/or sold with any software provided that any reserved names are not used by derivative works. The fonts and derivatives, however, cannot be released under any other type of license. The requirement for fonts to remain under this license does not apply to any document created using the fonts or their derivatives.

DEFINITIONS
"Font Software" refers to the set of files released by the Copyright Holder(s) under this license and clearly marked as such. This may include source files, build scripts and documentation.

"Reserved Font Name" refers to any names specified as such after the copyright statement(s).

"Original Version" refers to the collection of Font Software components as distributed by the Copyright Holder(s).

"Modified Version" refers to any derivative made by adding to, deleting, or substituting -- in part or in whole -- any of the components of the Original Version, by changing formats or by porting the Font Software to a new environment.

"Author" refers to any designer, engineer, programmer, technical writer or other person who contributed to the Font Software.

PERMISSION & CONDITIONS
Permission is hereby granted, free of charge, to any person obtaining a copy of the Font Software, to use, study, copy, merge, embed, modify, redistribute, and sell modified and unmodified copies of the Font Software, subject to the following conditions:

1) Neither the Font Software nor any of its individual components, in Original or Modified Versions, may be sold by itself.

2) Original or Modified Versions of the Font Software may be bundled, redistributed and/or sold with any software, provided that each copy contains the above copyright notice and this license. These can be included either as stand-alone text files, human-readable headers or in the appropriate machine-readable metadata fields within text or binary files as long as those fields can be easily viewed by the user.

3) No Modified Version of the Font Software may use the Reserved Font Name(s) unless explicit written permission is granted by the corresponding Copyright Holder. This restriction only applies to the primary font name as presented to the users.

4) The name(s) of the Copyright Holder(s) or the Author(s) of the Font Software shall not be used to endorse or promote products using the Font Software, without prior written permission.

5) The Font Software, modified or unmodified, in part or in whole, must be distributed entirely under this license, and must not be distributed under any other license. The requirement for fonts to remain under this license does not apply to any document created using the fonts or their derivatives.

TERMINATION
This license becomes null and void if any of the above conditions are not met.

DISCLAIMER
THE FONT SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO ANY WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT OF COPYRIGHT, PATENT, TRADEMARK, OR OTHER RIGHT. IN NO EVENT SHALL THE COPYRIGHT HOLDER BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, INCLUDING ANY GENERAL, SPECIAL, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF THE USE OR PERFORMANCE OF THE FONT SOFTWARE.

---

## 2. Windows Python Runtime Libraries

| Package | Version | License | Purpose |
|---|---:|---|---|
| `clr_loader` | `0.3.1` | MIT | .NET CLR loader used by `pywebview` |
| `numpy` | `2.5.4` | BSD-3-Clause | Numerical array math for indicators and simulation |
| `pyinstaller` | `6.22.3` | GPL-2.0-or-later WITH Bootloader-exception | Windows executable packaging |
| `pythonnet` | `3.2.1` | MIT | Windows Edge WebView2 host interop |
| `pywebview` | `6.2.1` | BSD-3-Clause | Desktop native WebView2 window container |
| `requests` | `2.34.2` | Apache-2.0 | HTTPS requests for prices, news feeds and the Gemini API |
| `websockets` | `17.4` | BSD-3-Clause | WebSocket client for Binance market stream |

The Windows page also contains the coordinates of time zone cities (`daylight.js`) from the IANA Time Zone Database, version 2026f, which is in the public domain.

*Window control:* `Microsoft.Web.WebView2.Core.dll`, `Microsoft.Web.WebView2.WinForms.dll`, and `WebView2Loader.dll` from the Microsoft Edge WebView2 SDK (Copyright (C) Microsoft Corporation, BSD-3-Clause) are used by the app and its setup window.

*Windows OS Runtime:* Microsoft Edge WebView2 Runtime (proprietary Microsoft component on Windows; not bundled).

---

## 3. Android Libraries

| Library | License | Purpose |
|---|---|---|
| AndroidX (Activity, Compose, Core, Lifecycle), Copyright The Android Open Source Project | Apache-2.0 | The screen, the back button, and the life of the app |
| Kotlin and kotlinx.coroutines, Copyright JetBrains s.r.o. | Apache-2.0 | Language runtime and animation |
| OkHttp and Okio, Copyright Square, Inc. | Apache-2.0 | HTTPS and WebSocket requests for prices, news, and the Gemini API |

The coordinates of time zone cities come from the IANA Time Zone Database, which is in the public domain.

*Full license texts (Apache-2.0, MIT, BSD-3-Clause) are standard OSI-approved open-source licenses applicable to the respective packages listed above.*
