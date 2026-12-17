/**
 * Builds the player page into `dist`.
 *
 * esbuild joins the TypeScript into one small file and the styles into
 * another, and gives every file a name that changes with its contents.
 * Phones can then keep each one for ever. It doesn't check the types:
 * `npm run check` does.
 */

import { copyFile, readFile, rm, writeFile } from "node:fs/promises";
import { basename, join } from "node:path";
import { build } from "esbuild";

const HERE = import.meta.dirname;
const DIST = join(HERE, "dist");
const STATIC = join(HERE, "../../services/platform/src/brainpint_platform/static");

await rm(DIST, { recursive: true, force: true });
const { metafile } = await build({
  absWorkingDir: HERE,
  entryPoints: ["src/main.ts", "src/theme.ts", "src/player.css"],
  outdir: "dist/assets",
  entryNames: "[name]-[hash]",
  assetNames: "[name]-[hash]",
  bundle: true,
  minify: true,
  target: ["es2022", "safari16"],
  loader: { ".woff2": "file" },
  metafile: true,
});

// The page names its files as they are in `src`. Swap in the new names.
let page = await readFile(join(HERE, "src/index.html"), "utf8");
for (const [path, output] of Object.entries(metafile.outputs)) {
  if (!output.entryPoint) continue;
  const name = `"${basename(output.entryPoint)}"`;
  if (!page.includes(name)) throw new Error(`index.html doesn't use ${name}`);
  page = page.replace(name, `"/assets/${basename(path)}"`);
  console.log(`${basename(path)}: ${(output.bytes / 1024).toFixed(1)} KB`);
}
await writeFile(join(DIST, "index.html"), page);

// The fonts' licences ask to be kept with them.
for (const font of ["fredoka", "atkinson-hyperlegible-next"]) {
  const name = `${font}-LICENSE.txt`;
  await copyFile(join(STATIC, "fonts", name), join(DIST, "assets", name));
}
