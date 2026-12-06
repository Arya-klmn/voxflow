"""Download / convert the AI models once, so the server starts fast and runs offline.

    python scripts/prepare_models.py --whisper base small
    python scripts/prepare_models.py --translation          # needs requirements-convert.txt (PyTorch)

Whisper: downloaded in CTranslate2 format into models/whisper-<name>.
Translation: facebook/nllb-200-distilled-600M is converted to CTranslate2 int8 (~600 MB) in
models/nllb-200-distilled-600M-ct2, together with its tokenizer.json.
"""
import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NLLB_REPO = "facebook/nllb-200-distilled-600M"


def prepare_whisper(names: list[str], models_dir: Path) -> None:
    from faster_whisper.utils import download_model

    for name in names:
        out = models_dir / f"whisper-{name}"
        if all((out / f).is_file() for f in ("model.bin", "config.json", "tokenizer.json")):
            print(f"[whisper] {name} already present")
            continue
        print(f"[whisper] downloading {name} -> {out}")
        download_model(name, output_dir=str(out))
    print("[whisper] done")


def prepare_translation(models_dir: Path, quantization: str) -> None:
    out = models_dir / "nllb-200-distilled-600M-ct2"
    required = ("model.bin", "config.json", "tokenizer.json")
    if all((out / f).is_file() for f in required):
        print("[translation] already present")
        return
    final_dir = out
    out = final_dir.with_name(final_dir.name + "-installing")
    if out.exists():
        shutil.rmtree(out)
    adjacent = Path(sys.executable).parent / ("ct2-transformers-converter.exe" if os.name == "nt" else "ct2-transformers-converter")
    converter = str(adjacent) if adjacent.is_file() else shutil.which("ct2-transformers-converter")
    if converter is None:
        sys.exit("ct2-transformers-converter not found. Run: pip install -r requirements-convert.txt")
    print(f"[translation] converting {NLLB_REPO} -> {out} ({quantization})")
    subprocess.run(
        [converter, "--model", NLLB_REPO, "--output_dir", str(out),
         "--quantization", quantization, "--force", "--copy_files", "tokenizer.json"],
        check=True,
    )
    if not (out / "tokenizer.json").exists():
        from transformers import AutoTokenizer

        AutoTokenizer.from_pretrained(NLLB_REPO, use_fast=True).save_pretrained(str(out))
    if not (out / "tokenizer.json").exists():
        sys.exit("tokenizer.json is missing after conversion")
    if not all((out / f).is_file() for f in required):
        sys.exit("Conversion incomplete: missing model files")
    if final_dir.exists():
        shutil.rmtree(final_dir)  # only the incomplete generated model directory
    out.rename(final_dir)
    print("[translation] done")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--models-dir", default=str(ROOT / "models"))
    parser.add_argument("--whisper", nargs="*", default=[], metavar="SIZE", help="tiny base small ...")
    parser.add_argument("--translation", action="store_true", help="convert NLLB-200 600M")
    parser.add_argument("--quantization", default="int8")
    args = parser.parse_args()
    models_dir = Path(args.models_dir)
    models_dir.mkdir(parents=True, exist_ok=True)
    if args.whisper:
        prepare_whisper(args.whisper, models_dir)
    if args.translation:
        prepare_translation(models_dir, args.quantization)
    if not args.whisper and not args.translation:
        parser.print_help()


if __name__ == "__main__":
    main()
