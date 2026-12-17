# Player page

The page players open on their phones: join with a code, count down, answer, and see how they did. It is plain TypeScript with no framework, joined into one small file by esbuild. The game API serves it at `/join`.

| File | What it does |
|---|---|
| `src/main.ts` | Starts the page: carry on with a game, or ask to join one |
| `src/game.ts` | Keeps a player in a game: polling, answers, the countdown |
| `src/clock.ts` | Works out the server's time, as a phone's own may be wrong |
| `src/api.ts` | Calls the game API |
| `src/session.ts` | What the phone remembers through a lock or a refresh |
| `src/words.ts` | Puts the game into words, for the page and for screen readers |
| `src/page.ts` | The only file that touches the page |
| `src/types.ts` | What the game API sends. A Python test keeps it in step |
| `build.ts` | Builds everything into `dist/` |

```bash
npm ci --ignore-scripts   # install TypeScript and esbuild
npm run check             # check the types
npm test                  # run the tests, which need no browser
npm run build             # build into dist/
npm run watch             # build again after each change
```

The colours, sizes and fonts come from the platform's `tokens.css`, shared with the big screen.
