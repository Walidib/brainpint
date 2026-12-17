# Vendored front-end files

Third-party files served as they are, pinned by version in the file
name. Update one by downloading the new version, checking its hash,
and changing the `{% static %}` path in the templates.

| File | Version | Source | Licence | SHA-256 (base64) |
|---|---|---|---|---|
| `htmx-2.0.11.min.js` | 2.0.11 | `htmx.org` npm package, `dist/htmx.min.js`, via <https://unpkg.com/htmx.org@2.0.11/dist/htmx.min.js> | 0BSD | `1v3HXyBOa976mbab8ebUrGm4o2T3eSn0XBNHa0AA9xc=` |

The fonts are in [`../fonts`](../fonts), each with its licence. They are
variable fonts: one file holds every weight. `latin-ext` is only
downloaded by browsers showing a letter that needs it, such as "ł".

| File | Version | Source | Licence | SHA-256 (base64) |
|---|---|---|---|---|
| `fredoka-latin.woff2` | 5.3.1 | `@fontsource-variable/fredoka` npm package, via <https://unpkg.com/@fontsource-variable/fredoka@5.3.1/> | OFL 1.1 | `mdbHjgQ3ENT4PtkHFneXmLewTraQ9z4K0OjzLR8OmMI=` |
| `fredoka-latin-ext.woff2` | 5.3.1 | as above | OFL 1.1 | `GKFyPIeMDYrMLkWhCP1i+7l25AgzeASvopCJgvrBPio=` |
| `atkinson-hyperlegible-next-latin.woff2` | 5.3.1 | `@fontsource-variable/atkinson-hyperlegible-next` npm package, via <https://unpkg.com/@fontsource-variable/atkinson-hyperlegible-next@5.3.1/> | OFL 1.1 | `GLKho5ovopiwulOQrKaEYmaYJskJJWVvHB9nluDhu68=` |
| `atkinson-hyperlegible-next-latin-ext.woff2` | 5.3.1 | as above | OFL 1.1 | `fa4MbGavGuyC4JYYausfDm+jargGHtZUIvK32vTdk/M=` |

Check a file against the table:

```bash
openssl dgst -sha256 -binary htmx-2.0.11.min.js | openssl base64 -A
```
