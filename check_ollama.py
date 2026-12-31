"""Checks that Ollama and the chosen model read well on this computer. Uses made-up text and stores nothing."""
import sys
import time

import config
import extractor
import llm
import resume_parser
from skills import canonical

RESUME = """Dana Example. Backend developer with four years of experience. Built billing services in Python and Flask on
PostgreSQL, deployed with Docker to Amazon Web Services. Wrote internal tools in React.js. Known for clear communication."""
POSTING = """Senior Platform Engineer at Example Harbour. We are a small team in Lisbon and this is a full-time role.
You will run our Kubernetes clusters, describe infrastructure in Terraform, and write services in Go. Experience with
Kafka is required. We offer lunch, a bike scheme and good coffee."""
# (name, reader, text, skills that must be found, words that must not be)
CHECKS = [
    ("Resume", resume_parser.read_resume_with_ollama, RESUME, "skills", {"Python", "Flask", "PostgreSQL", "Docker", "AWS", "React"}, {"communication"}),
    ("Posting", extractor.read_with_ollama, POSTING, "required_skills", {"Kubernetes", "Terraform", "Go", "Kafka"}, {"coffee", "lunch"}),
]


def main():
    running, installed = llm.status()
    if not running:
        sys.exit("Ollama isn't running. Start it with: ollama serve")
    if not installed:
        sys.exit(f"{config.OLLAMA_MODEL} isn't installed. Get it with: ollama pull {config.OLLAMA_MODEL}\nOr set OLLAMA_MODEL in .env to a model that `ollama list` shows.")
    print(f"Testing {config.OLLAMA_MODEL}. The first answer includes loading the model.")
    passed = True
    for name, read, text, key, wanted, unwanted in CHECKS:
        start = time.monotonic()
        answer = read(text)
        took = time.monotonic() - start
        if not answer:
            print(f"\n{name}: FAILED, no usable answer ({took:.0f}s)")
            passed = False
            continue
        found = {canonical(s) for s in answer[key]}
        missed = sorted(s for s in wanted if canonical(s) not in found)
        wrong = sorted(s for s in unwanted if s in found)
        good = not missed and not wrong
        passed &= good
        print(f"\n{name}: {'OK' if good else 'NOT IDEAL'} ({took:.0f}s)\n  {answer}")
        if missed:
            print(f"  Missed: {', '.join(missed)}")
        if wrong:
            print(f"  Shouldn't be there: {', '.join(wrong)}")
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
