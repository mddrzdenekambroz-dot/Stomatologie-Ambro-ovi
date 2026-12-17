# Čtení EAN bez BarcodeDetector

Kód zpracovává obraz pouze v prohlížeči. Výstup `../ean-reader.js` se vkládá přímo do stránek portálu. Obsahuje pouze potřebné části knihovny ZXing a jejich licence. Sestavení vyžaduje Node.js 24 a npm, nasazení vystačí s hotovým souborem.

Spusťte z této složky v čisté pracovní kopii. Nástroje pro sestavení zůstanou v dočasné složce mimo portál.

```sh
build_dir="$(mktemp -d)"
mkdir "$build_dir/src"
cp reader.mjs build.mjs "$build_dir/src/"
(
  cd "$build_dir/src" &&
  npm install --prefix . --ignore-scripts --no-audit --no-fund --save-exact @zxing/library@0.23.0 ts-custom-error@3.3.1 esbuild@0.28.2 &&
  node build.mjs
) && cp "$build_dir/ean-reader.js" ../ean-reader.js
```

Při změně závislostí zkontrolujte licence i seznam verzí v `build.mjs`.
