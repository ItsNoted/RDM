# Contributing a source

Pull requests for new magazine sources are welcome. Start with the publisher’s archive, or an archive that documents the right to distribute the issues.

**Source submissions are optional only.** New magazine sources must set `starter: false`. Submit new comics to the optional comic catalog with `optional: true`, not the built-in list. Starter selections are maintained separately.

1. Try the source in a local RDM install. Start with an existing adapter.
2. Verify at least **three distinct, complete, downloadable issues**. Include the archive URL and the verified issue links in the pull request.
3. For a **public-domain** title, verify **at least five** complete issues and document why they qualify. Five is the minimum, not an import cap. List any additional verified issues the source can discover.
4. Include a short publication description, a category, and a small offline fixture if the parsing code changes.

Use an official publisher download or another authorized direct link. Samples, article-only PDFs, duplicates, file lockers, and links requiring access workarounds do not qualify. Free to read does not mean public domain. Do not submit adult content, uploaded PDFs, access tokens, or private instance data.

See [app/source_catalog.json](app/source_catalog.json) for the in-app Source Catalog. For each new source, set `added_on` to the catalog batch date (YYYY-MM-DD) and share one UTC ISO timestamp in `catalog_batch` across sources released together. Provide a concise title description, and record `issue_count` and `checked_on` from a verified scan. Use `titles` for known publications in a source and put their descriptions in `app/publication_descriptions.json`. Do not guess counts or dates. For an optional cover, use a publisher-approved HTTPS thumbnail on the archive host and provide its creator, license, and attribution page with `cover_url`, `cover_credit`, and `cover_link`. For a page-one preview, list up to two verified, publicly downloadable issue PDFs as `preview_pdfs` on the publisher or its declared PDF host. Only the generated thumbnail is cached. Do not add cover image files or PDFs to the repo. See the catalog examples and [app/publisher_profiles.json](app/publisher_profiles.json) for data-driven publisher profiles. Only add parsing code if a current adapter cannot handle the archive. Run the [offline tests](docs/configuration.md#run-the-tests) before opening the pull request.
