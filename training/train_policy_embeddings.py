"""Fine-tune the baseline sentence embedding model on policy query/chunk pairs.

Run from the project root:
    python -m training.train_policy_embeddings --validate-only
    python -m training.train_policy_embeddings

The holdout file is used only to verify that its labeled chunks do not occur in the
training targets. Its questions are never read by this training script.
"""
import argparse
import json
import math
import random
from pathlib import Path

import torch
from dotenv import load_dotenv
from langchain_text_splitters import RecursiveCharacterTextSplitter
from sentence_transformers import InputExample, SentenceTransformer
from sentence_transformers.sentence_transformer import losses
from torch.nn.utils import clip_grad_norm_
from torch.utils.data import DataLoader

from backend.rag.ingest import PDF_DIR, calculate_file_hash, load_policy

load_dotenv()

TRAIN_FILE = Path("training/policy_retrieval_pairs.json")
HOLDOUT_FILE = Path("evaluation/rag_retrieval_holdout.json")
BASELINE_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
DEFAULT_OUTPUT = Path("training/output/policy-embedding-v1")


def load_policy_chunks():
    splitter = RecursiveCharacterTextSplitter(chunk_size=800, chunk_overlap=80)
    chunks = []
    for pdf_path in sorted(PDF_DIR.glob("*.pdf"), key=lambda path: path.name.lower()):
        file_hash = calculate_file_hash(pdf_path)
        policy_chunks, _ = load_policy(pdf_path, file_hash, splitter)
        chunks.extend(policy_chunks)
    if not chunks:
        raise ValueError(f"No policy PDF chunks found in {PDF_DIR}.")
    return chunks


def validate_training_pairs(pairs, chunks, holdout_chunk_ids):
    chunk_text_by_id = {
        chunk.metadata["chunk_id"]: chunk.page_content for chunk in chunks
    }
    positive_ids = [pair["positive_chunk_id"] for pair in pairs]

    if not pairs:
        raise ValueError("The training dataset contains no query/chunk pairs.")
    if len(positive_ids) != len(set(positive_ids)):
        raise ValueError("Each training pair must target a distinct chunk.")

    missing = sorted(set(positive_ids) - set(chunk_text_by_id))
    if missing:
        raise ValueError(f"Training labels do not exist in policy PDFs: {missing}")

    overlap = sorted(set(positive_ids) & holdout_chunk_ids)
    if overlap:
        raise ValueError(f"Training targets overlap held-out chunks: {overlap}")

    return chunk_text_by_id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=BASELINE_MODEL, help="Base SentenceTransformer model")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Local model output directory")
    parser.add_argument("--epochs", type=int, default=5)
    parser.add_argument("--batch-size", type=int, default=3)
    parser.add_argument("--seed", type=int, default=17)
    parser.add_argument("--validate-only", action="store_true", help="Validate data without training")
    args = parser.parse_args()

    if args.epochs < 1:
        parser.error("--epochs must be at least 1")
    if args.batch_size < 2:
        parser.error("--batch-size must be at least 2 for in-batch negatives")

    dataset = json.loads(TRAIN_FILE.read_text(encoding="utf-8"))
    if len(dataset["pairs"]) % args.batch_size == 1:
        parser.error(
            "The batch size would leave one example without in-batch negatives; "
            "choose a batch size that avoids a final singleton batch."
        )

    holdout = json.loads(HOLDOUT_FILE.read_text(encoding="utf-8"))
    holdout_chunk_ids = {
        chunk_id
        for question in holdout["questions"]
        for chunk_id in question["relevant_chunk_ids"]
    }
    chunks = load_policy_chunks()
    chunk_text_by_id = validate_training_pairs(
        dataset["pairs"], chunks, holdout_chunk_ids
    )
    print(
        f"Validated {len(dataset['pairs'])} training pairs against "
        f"{len(holdout['questions'])} held-out questions and {len(chunks)} policy chunks."
    )

    if args.validate_only:
        return
    if args.output.exists():
        raise FileExistsError(
            f"Model output already exists: {args.output}. Choose a new --output path."
        )

    random.seed(args.seed)
    torch.manual_seed(args.seed)
    model = SentenceTransformer(args.model)
    examples = [
        InputExample(texts=[
            pair["query"],
            chunk_text_by_id[pair["positive_chunk_id"]],
        ])
        for pair in dataset["pairs"]
    ]
    train_loader = DataLoader(
        examples,
        shuffle=True,
        batch_size=args.batch_size,
        generator=torch.Generator().manual_seed(args.seed),
        collate_fn=model.smart_batching_collate,
    )
    train_loss = losses.MultipleNegativesRankingLoss(model)
    train_loss.to(model.device)
    train_loss.train()
    total_steps = len(train_loader) * args.epochs
    warmup_steps = max(1, math.ceil(total_steps * 0.1))
    optimizer = torch.optim.AdamW(train_loss.parameters(), lr=2e-5, weight_decay=0.01)

    def learning_rate_scale(step):
        if step < warmup_steps:
            return (step + 1) / warmup_steps
        decay_steps = max(1, total_steps - warmup_steps)
        return max(0.0, 1 - (step - warmup_steps) / decay_steps)

    scheduler = torch.optim.lr_scheduler.LambdaLR(optimizer, learning_rate_scale)
    epoch_losses = []
    for epoch in range(args.epochs):
        total_loss = 0.0
        for features, labels in train_loader:
            features = [
                {
                    name: value.to(model.device) if isinstance(value, torch.Tensor) else value
                    for name, value in feature.items()
                }
                for feature in features
            ]
            labels = labels.to(model.device)
            optimizer.zero_grad(set_to_none=True)
            loss_value = train_loss(features, labels)
            loss_value.backward()
            clip_grad_norm_(train_loss.parameters(), max_norm=1.0)
            optimizer.step()
            scheduler.step()
            total_loss += loss_value.detach().item()

        mean_loss = total_loss / len(train_loader)
        epoch_losses.append(mean_loss)
        print(f"Epoch {epoch + 1}/{args.epochs} - loss: {mean_loss:.4f}")

    args.output.mkdir(parents=True)
    model.save(str(args.output))

    config = {
        "base_model": args.model,
        "objective": "MultipleNegativesRankingLoss",
        "training_pairs": len(examples),
        "epochs": args.epochs,
        "batch_size": args.batch_size,
        "learning_rate": 2e-5,
        "warmup_steps": warmup_steps,
        "seed": args.seed,
        "epoch_losses": epoch_losses,
    }
    (args.output / "experiment.json").write_text(
        json.dumps(config, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Fine-tuned model saved to {args.output}")


if __name__ == "__main__":
    main()
