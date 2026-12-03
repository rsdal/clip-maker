import argparse
from pathlib import Path

from .pipeline import open_batch, plan_batch, render_batch, start_picking
from .profile import load_profile
from .review_server import serve_review

DEFAULT_CLIP_COUNT = 5


def main() -> None:
    parser = _build_parser()
    args = parser.parse_args()
    args.run(args)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="clipmaker")
    commands = parser.add_subparsers(required=True)

    make = commands.add_parser("make", help="plan, render and open the review page")
    make.add_argument("source", type=Path)
    make.add_argument("--game", type=Path, required=True, help="path to game.json")
    make.add_argument("--bookmarks", type=Path)
    make.add_argument("--count", type=int, default=DEFAULT_CLIP_COUNT)
    make.add_argument("--plan-only", action="store_true", help="plan only; render later")
    make.add_argument("--no-review", action="store_true")
    make.add_argument("--no-open", action="store_true", help="do not open a browser tab")
    make.set_defaults(run=_make)

    pick = commands.add_parser("pick", help="mark moments and tune shots in the browser")
    pick.add_argument("source", type=Path)
    pick.add_argument("--game", type=Path, required=True)
    pick.add_argument("--bookmarks", type=Path)
    pick.add_argument("--no-open", action="store_true", help="do not open a browser tab")
    pick.set_defaults(run=_pick)

    render = commands.add_parser("render", help="render the clips of a batch that need it")
    render.add_argument("batch", type=Path)
    render.add_argument("--game", type=Path, required=True)
    render.set_defaults(run=_render)

    review = commands.add_parser("review", help="open the review page for a batch folder")
    review.add_argument("batch", type=Path)
    review.add_argument("--game", type=Path, required=True)
    review.add_argument("--no-open", action="store_true", help="do not open a browser tab")
    review.set_defaults(run=_review)
    return parser


def _make(args) -> None:
    profile = load_profile(args.game)
    batch = plan_batch(args.source, profile, args.bookmarks, args.count, None)
    if not batch.clips:
        return
    print(f"planned {len(batch.clips)} clips in {batch.folder}", flush=True)
    if args.plan_only:
        return
    render_batch(batch, profile)
    if not args.no_review:
        serve_review(batch, profile, not args.no_open)


def _pick(args) -> None:
    profile = load_profile(args.game)
    batch, picker = start_picking(args.source, profile, args.bookmarks)
    serve_review(batch, profile, not args.no_open, start_page="pick", picker=picker)


def _render(args) -> None:
    profile = load_profile(args.game)
    render_batch(open_batch(args.batch), profile)


def _review(args) -> None:
    profile = load_profile(args.game)
    serve_review(open_batch(args.batch), profile, not args.no_open)
