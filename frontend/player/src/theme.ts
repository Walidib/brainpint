/** Follows the phone's light or dark setting, now and if it changes. */

const dark = matchMedia("(prefers-color-scheme: dark)");

function follow(): void {
  document.documentElement.dataset["theme"] = dark.matches ? "dark" : "light";
}

dark.addEventListener("change", follow);
follow();
