# Local data

Start with the synthetic contract examples. Keep any authorized local samples
in `data/diwan/` and `data/shared_folders/` (both ignored). Keep raw records,
OCR output, extracted text, vector indexes and secrets out of commits.

After review, place only approved, shareable synthetic fixtures in
`data/fixtures/` and document their provenance. Do not force-add ignored files.
Never use live institutional data. CI needs no access to DIWAN or an external model.

For the MVP, count at least 100 records across both sources before chunking.
Include Arabic, English, PDFs and poor Arabic scans. Track source reference, version,
authorization and OCR limitations. The initial environment contains no source corpus.
