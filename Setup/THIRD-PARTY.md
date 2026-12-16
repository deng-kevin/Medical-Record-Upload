# Third-party installers in Setup/

The release zip includes these installers so a new computer needs nothing else from the internet.
They are other projects' work, shared unchanged under their own licences.

| File | What it is | Licence | Source and downloads |
|---|---|---|---|
| `python-manager-26.2.msix` | Python Install Manager, from the Python Software Foundation | PSF License | https://www.python.org/downloads/windows/ |
| `tesseract-ocr-w64-setup-5.5.3.20260724.exe` | Tesseract OCR 5.5.3, Windows build by UB Mannheim | Apache 2.0 | https://github.com/UB-Mannheim/tesseract (Tesseract itself: https://github.com/tesseract-ocr/tesseract) |
| `Release-26.09.0-0.zip` | Poppler 26.09.0 for Windows (provides `pdftoppm`); the program unpacks it into `app/poppler/` | Poppler: GPL-2.0-or-later; Windows packaging: MIT | Windows build: https://github.com/oschwartz10612/poppler-windows/releases/tag/v26.09.0-0 · Poppler source code: https://poppler.freedesktop.org/poppler-26.09.0.tar.xz |

**Poppler is GPL-licensed.** Its complete source code for the version included here is at the
link above (poppler.freedesktop.org). The Windows build's own scripts are at the
poppler-windows link.
