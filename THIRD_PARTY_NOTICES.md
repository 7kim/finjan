# Third-party notices

Finjan contains code copied from these projects. Each copied block has a one-line note above it saying where it came from ([decision 0005](docs/decisions/0005-reused-code-notes.md)).

## Fonts

Jost and Noto Naskh Arabic, in `src/finjan/api/pi_screen/splash/`, are under the SIL Open Font License 1.1. Its text is beside them in `OFL.txt`.

The new phone app has Jost, Cormorant Garamond, Noto Sans Arabic and Noto Naskh Arabic, under the same license, in `src/finjan/api/phone_app/assets/`. Its text is in `OFL.txt` in the folder above.

## Built into the new phone app

`src/finjan/api/phone_app/assets/app.js` contains React, Base UI and a few small libraries. Each one's license is in [licenses.md](src/finjan/api/phone_app/licenses.md), which the build writes. `index.css` is made with Tailwind CSS, MIT License, Copyright (c) Tailwind Labs, Inc.

## shadcn/ui

<https://github.com/shadcn-ui/ui>. Parts of it, changed, are in `web/src/components/ui/`.

```text
MIT License

Copyright (c) 2023 shadcn

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## xbloom-py

<https://github.com/Alshekhi/xbloom-py>, release 0.8.0. Parts of it, changed, are in `src/finjan/driver/brew_events.py`, `src/finjan/driver/recipe.py` and `src/finjan/driver/refusals.py`.

```text
MIT License

Copyright (c) 2026 Mansour Alshekhi

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
