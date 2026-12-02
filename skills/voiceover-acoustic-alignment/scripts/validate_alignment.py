#!/usr/bin/env python3
"""Validate a phrase-level voiceover timeline against its WAV and source text."""

from __future__ import annotations

import argparse
import re
import sys
import unicodedata
import wave
from pathlib import Path


LINE_RE = re.compile(r"^\[(\d+)ms-(\d+)ms\] (.+)$")
MIN_CHARS = 5
MAX_CHARS = 15
TARGET_SAMPLE_RATE = 44_100


def spoken_char_count(text: str) -> int:
    """Count non-whitespace, non-punctuation, non-symbol characters."""
    count = 0
    for char in text:
        category = unicodedata.category(char)
        if category[0] not in {"P", "Z", "S"}:
            count += 1
    return count


def compact(text: str) -> str:
    """Remove whitespace while preserving every visible source character."""
    return re.sub(r"\s+", "", text)


def read_source(args: argparse.Namespace) -> str:
    if args.source_file:
        return Path(args.source_file).read_text(encoding="utf-8")
    return args.source_text


def read_audio(audio_path: Path) -> tuple[int, int, int]:
    try:
        with wave.open(str(audio_path), "rb") as audio:
            channels = audio.getnchannels()
            sample_rate = audio.getframerate()
            frame_count = audio.getnframes()
    except (wave.Error, OSError) as exc:
        raise ValueError(f"cannot read PCM WAV {audio_path}: {exc}") from exc

    if channels != 1:
        raise ValueError(f"expected mono WAV, got {channels} channels")
    if sample_rate != TARGET_SAMPLE_RATE:
        raise ValueError(
            f"expected {TARGET_SAMPLE_RATE} Hz WAV, got {sample_rate} Hz"
        )
    if frame_count <= 0:
        raise ValueError("audio contains no frames")

    # WAV duration is non-negative; use half-up rounding so millisecond output
    # matches the usual Chinese "四舍五入" convention at exact .5 boundaries.
    duration_ms = (frame_count * 2000 + sample_rate) // (sample_rate * 2)
    return channels, sample_rate, duration_ms


def read_timeline(timeline_path: Path) -> list[tuple[int, int, str, int]]:
    segments: list[tuple[int, int, str, int]] = []
    content = timeline_path.read_text(encoding="utf-8")

    for line_number, raw_line in enumerate(content.splitlines(), start=1):
        if not raw_line:
            continue
        match = LINE_RE.fullmatch(raw_line)
        if not match:
            raise ValueError(
                f"line {line_number} does not match '[<start>ms-<end>ms] text'"
            )

        start_ms = int(match.group(1))
        end_ms = int(match.group(2))
        text = match.group(3)

        if end_ms <= start_ms:
            raise ValueError(
                f"line {line_number} has non-increasing bounds: {start_ms}ms-{end_ms}ms"
            )

        chars = spoken_char_count(text)
        if not MIN_CHARS <= chars <= MAX_CHARS:
            raise ValueError(
                f"line {line_number} has {chars} spoken characters; "
                f"expected {MIN_CHARS}-{MAX_CHARS}"
            )

        segments.append((start_ms, end_ms, text, line_number))

    if not segments:
        raise ValueError("timeline is empty")

    return segments


def validate(
    audio_path: Path,
    timeline_path: Path,
    source_text: str,
) -> tuple[int, int, int]:
    _, _, duration_ms = read_audio(audio_path)
    segments = read_timeline(timeline_path)

    previous_end = None
    for start_ms, end_ms, _, line_number in segments:
        if previous_end is not None and start_ms != previous_end:
            relation = "overlaps" if start_ms < previous_end else "leaves a gap after"
            raise ValueError(
                f"line {line_number} {relation} previous end: "
                f"expected {previous_end}ms, got {start_ms}ms"
            )
        if end_ms > duration_ms:
            raise ValueError(
                f"line {line_number} ends after audio duration: "
                f"{end_ms}ms > {duration_ms}ms"
            )
        previous_end = end_ms

    last_end_ms = segments[-1][1]
    if last_end_ms != duration_ms:
        raise ValueError(
            f"last segment ends at {last_end_ms}ms, "
            f"but audio duration is {duration_ms}ms"
        )

    timeline_text = "".join(segment[2] for segment in segments)
    expected_text = compact(source_text)
    actual_text = compact(timeline_text)
    if actual_text != expected_text:
        mismatch = next(
            (
                index
                for index, (actual, expected) in enumerate(
                    zip(actual_text, expected_text)
                )
                if actual != expected
            ),
            min(len(actual_text), len(expected_text)),
        )
        raise ValueError(
            "timeline text does not exactly match source after whitespace "
            f"normalization (first mismatch index {mismatch})"
        )

    return duration_ms, len(segments), last_end_ms


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate a voiceover WAV and phrase-level alignment timeline."
    )
    parser.add_argument("--audio", required=True, help="Path to vo-full.wav")
    parser.add_argument("--timeline", required=True, help="Path to vo-align.txt")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--source-file", help="UTF-8 file containing original text")
    source.add_argument("--source-text", help="Original text passed directly")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        duration_ms, segment_count, last_end_ms = validate(
            Path(args.audio),
            Path(args.timeline),
            read_source(args),
        )
    except (OSError, UnicodeError, ValueError) as exc:
        print(f"VALIDATION FAILED: {exc}", file=sys.stderr)
        return 1

    print("VALIDATION PASSED")
    print(f"audio_duration_ms={duration_ms}")
    print(f"timeline_segments={segment_count}")
    print(f"last_segment_end_ms={last_end_ms}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
