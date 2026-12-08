# Vendored front-end files

Third-party files served as they are, pinned by version in the file
name. Update one by downloading the new version, checking its hash,
and changing the `{% static %}` path in the templates.

| File | Version | Source | Licence | SHA-256 (base64) |
|---|---|---|---|---|
| `htmx-2.0.11.min.js` | 2.0.11 | `htmx.org` npm package, `dist/htmx.min.js`, via <https://unpkg.com/htmx.org@2.0.11/dist/htmx.min.js> | 0BSD | `1v3HXyBOa976mbab8ebUrGm4o2T3eSn0XBNHa0AA9xc=` |

Check a file against the table:

```bash
openssl dgst -sha256 -binary htmx-2.0.11.min.js | openssl base64 -A
```
