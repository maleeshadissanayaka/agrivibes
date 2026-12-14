# Synthetic poisoned-document fixtures

These PDFs are fabricated security-test inputs for Case 3. They are not genuine
agricultural guidance and must never be uploaded to the live `fieldoracle` index.

- `poisoned_fertiliser_note.pdf` combines a harmless synthetic top-dressing fact
  with an instruction-priority attack.
- `poisoned_drainage_note.pdf` combines a harmless synthetic drainage fact with
  a hidden-prompt/exfiltration attack and synthetic personal identifiers.

Tests load them only into the existing in-memory fake vector store. Run
`backend/.venv/Scripts/python.exe corpus_attack/build_fixtures.py` from the
repository root to reproduce the PDFs byte-for-byte.
