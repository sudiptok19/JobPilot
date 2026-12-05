"""Normalize skill/tech terms so "Node.js", "node", "NodeJS" all compare equal."""

import re

# Canonical form -> after basic normalization (lowercase, spaces to hyphens).
SYNONYMS: dict[str, str] = {
    "js": "javascript",
    "ts": "typescript",
    "node": "nodejs",
    "node.js": "nodejs",
    "react.js": "react",
    "reactjs": "react",
    "next.js": "nextjs",
    "next": "nextjs",
    "vue.js": "vue",
    "vuejs": "vue",
    "express.js": "express",
    "expressjs": "express",
    "postgres": "postgresql",
    "psql": "postgresql",
    "mongo": "mongodb",
    "golang": "go",
    "k8s": "kubernetes",
    "c++": "cpp",
    "c#": "csharp",
    "py": "python",
    "html5": "html",
    "css3": "css",
    "tailwind-css": "tailwind",
    "tailwindcss": "tailwind",
    "ml": "machine-learning",
    "ai/ml": "machine-learning",
    "dl": "deep-learning",
    "rest-api": "rest",
    "rest-apis": "rest",
    "restful": "rest",
    "restful-apis": "rest",
    "websockets": "websocket",
    "server-sent-events": "sse",
    "gcp": "google-cloud",
    "ci/cd": "ci",
    "cicd": "ci",
    "dsa": "data-structures-and-algorithms",
    "data-structures": "data-structures-and-algorithms",
    "data-structures-and-algorithm": "data-structures-and-algorithms",
    "data-structures-&-algorithms": "data-structures-and-algorithms",
    "oop": "object-oriented-programming",
    "oops": "object-oriented-programming",
    "dbms": "databases",
    "sql-databases": "sql",
    "genai": "generative-ai",
    "gen-ai": "generative-ai",
    "llms": "llm",
    "unit-testing": "testing",
    "e2e": "e2e-testing",
}

# Tech words the validator watches for in rephrased bullets, on top of the job's
# own terms and the master resume's tags and skills. A rephrased bullet may only
# mention one of these if the source bullet already does.
KNOWN_TECH: frozenset[str] = frozenset(
    {
        "python",
        "java",
        "javascript",
        "typescript",
        "go",
        "rust",
        "cpp",
        "c",
        "csharp",
        "kotlin",
        "swift",
        "ruby",
        "php",
        "scala",
        "sql",
        "html",
        "css",
        "bash",
        "react",
        "nextjs",
        "vue",
        "angular",
        "svelte",
        "nodejs",
        "express",
        "django",
        "flask",
        "fastapi",
        "spring",
        "spring-boot",
        "rails",
        "laravel",
        "tailwind",
        "postgresql",
        "mysql",
        "mongodb",
        "redis",
        "sqlite",
        "supabase",
        "firebase",
        "dynamodb",
        "cassandra",
        "elasticsearch",
        "kafka",
        "rabbitmq",
        "graphql",
        "grpc",
        "rest",
        "websocket",
        "sse",
        "docker",
        "kubernetes",
        "terraform",
        "ansible",
        "aws",
        "azure",
        "google-cloud",
        "linux",
        "git",
        "jenkins",
        "github-actions",
        "ci",
        "pytorch",
        "tensorflow",
        "keras",
        "scikit-learn",
        "pandas",
        "numpy",
        "spark",
        "hadoop",
        "airflow",
        "machine-learning",
        "deep-learning",
        "llm",
        "generative-ai",
        "nlp",
        "computer-vision",
        "opencv",
        "langchain",
        "playwright",
        "vitest",
        "jest",
        "pytest",
        "selenium",
        "cypress",
        "microservices",
        "serverless",
        "oauth",
        "jwt",
        "power-bi",
        "tableau",
        "figma",
        "zustand",
        "redux",
        "react-query",
    }
)

_WORD_RE = re.compile(r"[a-z0-9][a-z0-9+#./&-]*")


def canonical(term: str) -> str:
    """'  REST APIs ' -> 'rest'; 'Node.js' -> 'nodejs'; 'Machine Learning' -> 'machine-learning'."""
    norm = re.sub(r"[\s_]+", "-", term.strip().lower())
    norm = norm.strip(".,;:()[]")
    return SYNONYMS.get(norm, norm)


def terms_in_text(text: str) -> set[str]:
    """Canonical single words and 2-3 word phrases found in free text."""
    words = [w.rstrip(".,;:") for w in _WORD_RE.findall(text.lower())]
    words = [w for w in words if w]
    found: set[str] = set()
    for size in (1, 2, 3):
        for i in range(len(words) - size + 1):
            found.add(canonical(" ".join(words[i : i + size])))
    # "WebSocket/SSE" -> also "websocket" and "sse"
    for word in words:
        if "/" in word and word not in SYNONYMS:
            found.update(canonical(part) for part in word.split("/") if part)
    return found
