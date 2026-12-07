# Model card

## Intended use

SIGNA is a research/prototype sign-language-to-speech system for a small reviewed vocabulary. It is not a general-purpose ISL translator or a clinical communication device.

## Active artifact

The active artifact is the 19-label model listed in [MODELS.md](../MODELS.md). The model file and all runtime weights are hash-checked before and after relocation.

## Evaluation

The documented held-out isolated-clip evaluation is 47/57 (82.5%, macro F1 0.822) across three unseen signers. Live-camera accuracy is not measured. The score margin shown by the application is not a calibrated probability.

## Limitations

The vocabulary is small, signer and environment coverage is limited, and sentence output is produced by explicit reviewed rules. Hardware, lighting, camera placement, and optional speech dependencies can affect live behavior.
