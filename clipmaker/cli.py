import argparse
from pathlib import Path

from .captions.service import CaptionService
from .captions.transcribe import TranscriptStore
from .paths import STATE_FOLDER
from .picker_server import serve_picker
from .pipeline import fresh_shots, open_session
from .profile import load_profile


def main() -> None:
    parser = _build_parser()
    args = parser.parse_args()
    args.run(args)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="clipmaker")
    commands = parser.add_subparsers(required=True)

    pick = commands.add_parser("pick", help="mark moments, tune shots and render them in the browser")
    pick.add_argument("source", type=Path)
    pick.add_argument("--game", type=Path, required=True, help="path to game.json")
    pick.add_argument("--bookmarks", type=Path)
    pick.add_argument("--no-open", action="store_true", help="do not open a browser tab")
    pick.set_defaults(run=_pick)
    return parser


def _pick(args) -> None:
    profile = load_profile(args.game)
    batch, picker = open_session(args.source, profile, args.bookmarks)
    captions = CaptionService(profile, TranscriptStore(
        args.source, STATE_FOLDER / "transcripts", profile.caption_vocabulary))
    serve_picker(batch, profile, picker, captions,
                 lambda: fresh_shots(args.source, profile, args.bookmarks), not args.no_open)
