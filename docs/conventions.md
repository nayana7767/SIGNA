# Repository conventions

- Python modules and scripts use `snake_case`.
- Documentation and launcher filenames use lowercase `kebab-case` where a rename is safe; existing Windows launcher names are retained as compatibility wrappers.
- React components use PascalCase; hooks and utility modules retain the existing project convention.
- One source of truth is kept for active runtime code and production assets. Backups and superseded experiments are preserved under `archive/`.
- Models and large runtime weights are managed with Git LFS or a release artifact when repository hosting limits require it. Their SHA-256 values remain in `MODELS.md`.
