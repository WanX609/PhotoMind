"""Shared flat underpainting for the two Windward portrait trials."""

import argparse
from pathlib import Path

from impasto import geometry
from long_seed import seed

SIZE = (640, 800)
LAYERS = [
    ("sky", "#a8b9bd", "M0 0 L640 0 L640 800 L0 800 Z"),
    (
        "hair_back",
        "#313044",
        "M162 288 C100 111 266 38 380 64 C524 87 489 228 549 322 Q577 368 638 371 Q579 404 527 376 Q578 444 643 435 L643 514 Q468 575 313 534 Q99 529 124 410 Q150 358 162 288 Z",
    ),
    ("neck", "#b9776c", "M272 396 L407 319 Q386 481 470 523 L268 665 L211 548 Q293 521 272 396 Z"),
    (
        "coat",
        "#265369",
        "M-4 805 L27 683 Q46 623 163 574 L225 512 L355 562 L445 491 Q584 545 613 635 L659 801 Z",
    ),
    (
        "face",
        "#efb89b",
        "M166 250 C175 136 341 99 416 217 Q439 269 394 362 C374 414 285 479 247 475 Q216 472 186 412 Q156 374 164 333 Q174 309 166 250 Z",
    ),
    ("ear", "#d89279", "M376 300 C426 255 438 315 407 359 Q391 383 366 374 Z"),
    (
        "fringe",
        "#393247",
        "M154 306 C114 176 179 67 303 65 C467 44 508 174 490 262 Q483 332 560 369 Q459 350 426 274 Q460 388 386 476 Q415 369 376 301 Q334 272 291 166 Q286 241 226 270 Q253 223 248 195 Q215 245 173 264 Q145 420 207 463 Q124 429 154 306 Z",
    ),
    (
        "scarf",
        "#bb4142",
        "M155 473 Q200 495 287 499 Q365 496 444 438 Q500 443 514 490 Q538 540 482 582 Q434 628 246 643 Q153 632 142 569 Q109 509 155 473 Z",
    ),
    (
        "tail",
        "#923445",
        "M292 582 Q375 543 458 562 Q536 578 652 507 L660 623 Q560 688 439 650 L507 809 L336 809 Q337 674 292 582 Z",
    ),
]


def layers():
    for name, color, path in LAYERS:
        yield name, [(color, geometry.path(path, steps=12))]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--klad", default="klad")
    args = parser.parse_args()
    seed(args.root, args.klad, layers=layers, size=SIZE, title="Windward")
