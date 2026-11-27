# Configuration

`settings.toml` is the application configuration. Paths are relative to its directory.
The versioned Excel contract is bundled in `src/cargo_seal/resources/forms.toml` so an installed wheel can validate the same forms as a checkout. To customize it, copy that file here and set `[ingestion].forms_file = "forms.toml"`. Do not edit multiple parallel YAML/TOML maps.

The only environment variable is `CARGO_SEAL_CONFIG`, an optional path override. `--config` on the CLI takes precedence. Do not commit production configuration containing credentials.
