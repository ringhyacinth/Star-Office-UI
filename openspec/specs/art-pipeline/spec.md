# art-pipeline Specification

## Purpose

How Lodge art is made so it ships cleanly and looks like one set. Code: `scripts/art/generate.py`,
`scripts/art/prompts.json`, `scripts/art/postprocess.py`. Art lives under `assets/generated/`.
Serves lodge-vision "Coherent pixel art". Paid runs go to Andrzej.

## Requirements

### Requirement: One generator for all art
New art SHALL be generated through `scripts/art/generate.py` with `--backend gemini` (the main
engine, the official Gemini API) or `--backend flux` (FLUX.2-klein-4B, the local fallback), so
prompts, palette, size checks and manifests stay in one place. `--dry-run` MUST print the prompts
and the cost and call nothing.

#### Scenario: Pricing a batch
- **WHEN** someone runs `uv run python scripts/art/generate.py --backend gemini --kinds cottage --batch b0 --dry-run`
- **THEN** it prints the prompts and the cost, writes no file and makes no network call

### Requirement: Keys only from the environment
The Gemini key SHALL be read only from the `GEMINI_API_KEY` environment variable: never a flag, a
file in the repo, a manifest or a log.

#### Scenario: Running without a key
- **WHEN** a real Gemini run starts without `GEMINI_API_KEY`
- **THEN** it stops before any call and says the variable is missing

### Requirement: Provenance next to every file
Every generated file SHALL have a manifest next to it with the model, prompt, seed and
post-processing. A batch directory MUST be write-once: a second run into it refuses before calling
a backend, and shipped files MUST stay; new art goes into new files.

#### Scenario: Re-running a batch
- **WHEN** a run targets a batch directory that already exists
- **THEN** it exits 1 before calling the backend

### Requirement: Clean provenance
Prompts SHALL describe objects in our own words, with no game, anime or vehicle names, no brand
marks and no readable text; reference images MUST come only from our own generated art. Qwen-Image-2.1,
non-commercial weights, Star-Office or LimeZu art and the unofficial Gemini web bridge MUST never be used.

#### Scenario: Writing a prompt
- **WHEN** someone adds a subject line to `scripts/art/prompts.json`
- **THEN** it names no game, franchise, brand or vehicle model

### Requirement: Set coherence
Generated sprites SHALL be keyed, fitted to their set size (houses 320x256 px, 10x8 tiles) and
mapped to the set palette (`assets/generated/town/set1/palette.json`), and size and camera faults
MUST be recorded in the manifest. The owner's eye on the images is the verdict, not the fault list.

#### Scenario: A house sprite
- **WHEN** a house is generated
- **THEN** the shipped PNG is 320x256 px in the set palette, next to its raw image and manifest
