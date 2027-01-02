"""Skill names: which ones are the same, how jobs are scored, and how to find them without a model."""
import json
import re

import config

# Shared with the web app (web/src/shared/score.ts), so both score the same way.
ALIASES = json.loads((config.ROOT / "skill_aliases.json").read_text(encoding="utf-8"))
# Skills that come with another one: nobody knows PostgreSQL without SQL.
IMPLIES = json.loads((config.ROOT / "skill_implies.json").read_text(encoding="utf-8"))

VOCABULARY = """
Python, Java, JavaScript, TypeScript, C++, C#, Go, Rust, Ruby, PHP, Swift, Kotlin, Scala, Elixir, Perl, MATLAB, Solidity,
Django, Flask, FastAPI, Spring Boot, Express.js, NestJS, Rails, Laravel, .NET, Node.js,
React, Vue, Angular, Svelte, Next.js, Nuxt.js, React Native, Flutter, HTML, CSS, Tailwind, Redux,
REST API, GraphQL, gRPC, WebSockets, Microservices, OAuth, JWT,
SQL, PostgreSQL, MySQL, MongoDB, Redis, Cassandra, DynamoDB, Elasticsearch, Neo4j, SQLite, Snowflake, BigQuery, Redshift,
AWS, GCP, Azure, EC2, S3, Kubernetes, Docker, Terraform, Ansible, Helm, Linux, Bash, Nginx,
Git, Jenkins, GitLab CI, GitHub Actions, CI/CD, Prometheus, Grafana, Datadog,
Pytest, Jest, Selenium, Cypress, Playwright, Postman,
Machine Learning, Deep Learning, TensorFlow, PyTorch, scikit-learn, NLP, Computer Vision, LangChain, HuggingFace, LLM,
Pandas, NumPy, Kafka, Airflow, Spark, Hadoop, ETL, dbt, Databricks, Tableau, PowerBI, Looker,
Data Structures, Algorithms, Agile, Scrum, Jira, Figma, Salesforce, Shopify, WordPress
"""
# Also ordinary words, so only the capitalised form counts.
CASE_SENSITIVE = {"swift", "rust", "ruby", "scala", "react", "express", "flask", "spark", "helm", "redux", "looker",
                  "angular", "flutter", "node", "next", "nuxt", "rest", "rails", "jest", "pandas", "tableau", "shopify"}
# Too ambiguous to look for in running text, although people may still type them.
NOT_IN_TEXT = {"js", "ts", "next", "express", "rest", "node"}

TOO_BROAD = {
    "ai", "api", "apis", "backend", "backend development", "backend engineering", "back end", "cloud", "cloud computing",
    "cloud infrastructure", "cloud platforms", "cloud services", "data systems", "database", "databases", "development",
    "devops engineering", "engineering", "front end", "frontend", "frontend development", "frontend engineering", "full stack",
    "full stack development", "fullstack", "infrastructure", "nosql databases", "programming", "relational databases",
    "software", "software development", "software engineering", "web development",
}


def canonical(skill):
    key = " ".join(skill.lower().split())
    return ALIASES.get(key, key)


def unique_skills(values):
    """Clean a list of skills: text only, trimmed, one entry per skill."""
    found = {}
    for value in values if isinstance(values, list) else []:
        if isinstance(value, str) and value.strip():
            found.setdefault(canonical(value), " ".join(value.split()))
    return list(found.values())


def specific_skills(values):
    """unique_skills without roles and broad areas, which a model sometimes lists and nobody can learn as a gap."""
    return [s for s in unique_skills(values) if s.lower().replace("-", " ") not in TOO_BROAD]


def score(job_skills, user_skills):
    """(score, matched, missing): the share of the job's skills you have, rounded down."""
    mine = {canonical(s) for s in user_skills}
    mine |= {implied for s in mine for implied in IMPLIES.get(s, ())}
    wanted = unique_skills(job_skills)
    matched = [s for s in wanted if canonical(s) in mine]
    missing = [s for s in wanted if canonical(s) not in mine]
    return (len(matched) * 100 // len(wanted) if wanted else 0), matched, missing


def _patterns():
    for name in (n.strip() for n in VOCABULARY.replace("\n", " ").split(",")):
        if name == "Go":
            # "Go" is also a verb: accept it only inside a list or after a linking word.
            yield name, re.compile(r"(?i:\bgolang\b)|(?:(?<=[,/(])|(?<=[,/(•] )|(?<=\bin )|(?<=\bor )|(?<=\band )|(?<=\bwith ))Go(?![\w-]| to\b| the\b| beyond\b)|(?<![\w.])Go(?=\s?[,/)])")
            continue
        spellings = [name] + [a for a, target in ALIASES.items() if target == canonical(name) and a not in NOT_IN_TEXT]
        parts = []
        for s in spellings:
            body = re.escape(s).replace(r"\ ", r"\s+")
            if s.lower() in CASE_SENSITIVE:
                parts.append(re.escape(s[0].upper() + s[1:]))
            else:
                parts.append(f"(?i:{body})")
        yield name, re.compile(r"(?<![\w.])(?:" + "|".join(parts) + r")(?![\w+#])")


PATTERNS = list(_patterns())


KNOWN = {canonical(name) for name, _ in PATTERNS}


def _letters(text):
    return re.sub(r"[^a-z0-9+#]", "", text.lower())


def is_invented(skill, text):
    """True if a model listed a known skill that the text never names. Unknown skills can't be checked, so they pass."""
    key = canonical(skill)
    spellings = [skill, key, *(a for a, target in ALIASES.items() if target == key)]
    return key in KNOWN and not any(_letters(s) in _letters(text) for s in spellings)


def find_skills(text):
    """Known skills named in the text, in the order they first appear. Needs no model."""
    hits = [(m.start(), name) for name, p in PATTERNS if (m := p.search(text))]
    return [name for _, name in sorted(hits)]
