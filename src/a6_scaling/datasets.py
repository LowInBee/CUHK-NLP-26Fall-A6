from __future__ import annotations

import csv
import hashlib
import json
import shutil
from pathlib import Path
from typing import Iterable

from .config import Config
from .schemas import Question


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _rows(path: Path) -> Iterable[dict]:
    if path.suffix.lower() in {".csv", ".tsv"}:
        with path.open(newline="", encoding="utf-8") as handle:
            yield from csv.DictReader(handle, delimiter="\t" if path.suffix.lower() == ".tsv" else ",")
        return
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSON at {path}:{line_number}") from exc


def load_questions(config: Config) -> list[Question]:
    answer_map = {str(row["question_id"]): str(row.get("answer", row.get("gold_answer", ""))) for row in _rows(config.answer_file)}
    questions: list[Question] = []
    source_hash = sha256_file(config.question_file)
    for row in _rows(config.question_file):
        question_id = str(row["question_id"])
        answer = str(row.get("gold_answer", answer_map.get(question_id, "")))
        if not answer:
            raise ValueError(f"Missing answer for {question_id}")
        questions.append(
            Question(
                dataset=str(row.get("dataset", config.dataset["source"])),
                question_id=question_id,
                statement=str(row["statement"]),
                gold_answer=answer,
                answer_type=str(row.get("answer_type", config.scoring["answer_format"])),
                source_file_sha256=source_hash,
            )
        )
    seen = set()
    for question in questions:
        if question.question_id in seen:
            raise ValueError(f"Duplicate question ID: {question.question_id}")
        seen.add(question.question_id)
    requested = config.dataset.get("question_ids", [])
    if requested:
        missing = set(requested) - seen
        if missing:
            raise ValueError(f"Unknown question IDs: {sorted(missing)}")
        questions = [question for question in questions if question.question_id in requested]
    if not questions:
        raise ValueError("No questions selected")
    return questions


def freeze_data(config: Config, input_questions: str | Path, input_answers: str | Path, force: bool = False) -> Path:
    manifest_path = config.root / config.dataset["manifest_file"] if config.dataset.get("manifest_file") else config.question_file.with_name(config.question_file.stem + "_manifest.json")
    destinations = [config.question_file, config.answer_file, manifest_path]
    sources = [Path(input_questions).resolve(), Path(input_answers).resolve()]
    for source in sources:
        if not source.exists():
            raise FileNotFoundError(source)
    source_hashes = [sha256_file(source) for source in sources]
    manifest = {
        "question_file": str(config.question_file.relative_to(config.root)),
        "answer_file": str(config.answer_file.relative_to(config.root)),
        "question_sha256": source_hashes[0],
        "answer_sha256": source_hashes[1],
    }
    manifest_path = destinations[2]
    for destination, source in zip(destinations[:2], sources):
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists() and destination.read_bytes() != source.read_bytes() and not force:
            raise FileExistsError(f"Refusing to overwrite changed file: {destination}")
    if manifest_path.exists() and json.loads(manifest_path.read_text(encoding="utf-8")) != manifest and not force:
        raise FileExistsError(f"Refusing to overwrite changed file: {manifest_path}")
    for destination, source in zip(destinations[:2], sources):
        if not destination.exists() or force:
            shutil.copyfile(source, destination)
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest_path
