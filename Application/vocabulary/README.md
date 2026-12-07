# SIGNA Vocabulary Management

This module manages vocabulary metadata and audits dataset coverage. It does not train, load, or alter any recognition model.

Run from the `Application` directory with the configured Python interpreter:

```powershell
& $python -m vocabulary.vocabulary_manager import
& $python -m vocabulary.vocabulary_manager list
& $python -m vocabulary.vocabulary_manager add NEW_WORD --category "Daily Needs"
& $python -m vocabulary.vocabulary_manager search MEDICINE
& $python -m vocabulary.coverage_report
```

The first import source is `manifests/target_words.csv`, generated from the project’s verified 100-label coverage report. Replace `NEW_WORD` in the example with a word not already registered. A word registered with `add` receives a new permanent ID; existing IDs and model output indices are retained. Use `deactivate WORD` to preserve historical metadata while removing a word from active use.

`manifests/samples.csv` contains source-backed records only. Records from datasets whose source identifiers are not in the approved source enum are retained using their real source names and reported as unsupported. They are not reclassified as INCLUDE, FDMSE_ISL, ISL_CSLTR, or SIGNA_RECORDING. Images and sentence videos do not count as sequence training samples.

`python -m unittest discover -s vocabulary/tests -v` runs the vocabulary tests. `python -m vocabulary.coverage_report` regenerates coverage, audit, and dataset inventory reports.
