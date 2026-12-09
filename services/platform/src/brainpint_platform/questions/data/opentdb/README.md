# Open Trivia Database snapshot

The JSON files in this folder are questions from the
[Open Trivia Database](https://opentdb.com/), written by its
contributors, and are licensed under the
[Creative Commons Attribution-ShareAlike 4.0 International Licence](https://creativecommons.org/licenses/by-sa/4.0/)
(CC BY-SA 4.0). This licence covers these files only, not the rest of
the repository.

Changes from the original: downloaded through the API in base64,
decoded to plain text, and saved as one JSON file per category, sorted
by question. Each file records the day it was downloaded
(`fetched_on`). Questions imported into brainpint and then edited stay
under CC BY-SA 4.0.

| File | OpenTDB category |
|---|---|
| `sports.json` | Sports |
| `music.json` | Entertainment: Music |
| `film.json` | Entertainment: Film |
| `art.json` | Art |
| `books.json` | Entertainment: Books |
| `musicals-and-theatres.json` | Entertainment: Musicals & Theatres |

To refresh the snapshot (it takes a few minutes, at one API call every
5 seconds), run from `services/platform`:

```bash
uv run python manage.py fetch_opentdb
```

Then review the diff before committing it.
